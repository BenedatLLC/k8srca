"""Comparison facts, derived across results (design 016 §3.1)."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from k8srca.facts import FactLog
from k8srca.facts.log import READS
from k8srca.facts.words import unbacked

SCENARIOS = Path(__file__).parent / "scenarios"
LISTED = ["default", "kube-node-lease", "kube-public", "kube-system", "local-path-storage",
          "openebs", "sregym"]


def ns_rows(*names):
    return [{"name": n, "status": "Active"} for n in names]


def pods(ns, n, phase="Running"):
    return [{"name": f"{ns}-{i}", "namespace": ns, "total_containers": 1,
             "ready_containers": 1, "phase": phase} for i in range(n)]


class Session:
    """A session's facts log, fed results as the worker feeds them."""

    def __init__(self, tmp_path: Path):
        self.log, self.n = FactLog(tmp_path), 0

    def call(self, tool, args, rows, at=None):
        self.n += 1
        at = at or f"2026-12-12T00:01:{self.n:02d}+00:00"
        return self.log.observe(f"k8s_{tool}", tool, args,
                                SimpleNamespace(structured_content={"result": rows}), self.n, at)

    def comparison(self):
        found = [f for f in self.log.facts if f.key == "pods_by_namespace"]
        return found[-1] if found else None


# Example 1's cluster (design 016 §3.5): 16, 9, 1 and 1 pods; three namespaces empty.
CLUSTER = {"kube-system": 16, "openebs": 9, "local-path-storage": 1, "sregym": 1}


def all_pods(cluster=CLUSTER, phase="Running"):
    return [p for ns, n in cluster.items() for p in pods(ns, n, phase)]


def test_one_call_over_every_namespace_names_the_leader(tmp_path):
    s = Session(tmp_path)
    s.call("get_namespaces", {}, ns_rows(*LISTED))
    out = s.call("get_pod_summaries", {}, all_pods())
    c = s.comparison()
    assert c in out  # the agent sees it with the result
    assert c.value["complete"] and c.value["one_result"]
    assert c.value["leader"] == ["kube-system"] and c.value["leader_unique"]
    assert c.statement.startswith("Of the 7 namespaces the cluster listed at 00:01:01, all 7 read "
                                  "in one call at 00:01:02: kube-system has the most pods (16) "
                                  "and the most Running (16)")
    # The three empty namespaces are absent from the result, and count as none.
    assert c.value["namespaces"]["default"]["pods"] == 0
    assert "default no pods" in c.statement


def test_the_comparison_backs_example_1s_answer(tmp_path):
    s = Session(tmp_path)
    s.call("get_namespaces", {}, ns_rows(*LISTED))
    s.call("get_pod_summaries", {}, all_pods())
    c = s.comparison()
    answer = f"**kube-system** has the most running pods, with **16** [{c.id}]."
    assert unbacked(answer, s.log.facts) == []


def test_separate_calls_give_every_count_and_no_leader(tmp_path):
    s = Session(tmp_path)
    s.call("get_namespaces", {}, ns_rows(*LISTED))
    for ns in LISTED:
        s.call("get_pod_summaries", {"namespace": ns}, pods(ns, CLUSTER.get(ns, 0)))
    c = s.comparison()
    assert c.value["complete"] and not c.value["one_result"]
    assert c.value["leader"] == []
    assert "all 7 read, in 7 separate calls between 00:01:02 and 00:01:08" in c.statement
    assert "most" not in c.statement
    # An empty namespace read on its own states that it has none.
    assert any(f.statement == "default has no pods" for f in s.log.facts)


def test_a_partial_comparison_names_what_it_has_not_read(tmp_path):
    s = Session(tmp_path)
    s.call("get_namespaces", {}, ns_rows(*LISTED))
    s.call("get_pod_summaries", {"namespace": "kube-system"}, pods("kube-system", 16))
    s.call("get_pod_summaries", {"namespace": "openebs"}, pods("openebs", 9))
    c = s.comparison()
    assert not c.value["complete"] and c.value["leader"] == []
    assert c.statement.startswith("Of the 7 namespaces the cluster listed at 00:01:01, 2 read: "
                                  "kube-system 16 pods (16 Running), openebs 9 pods (9 Running)")
    assert c.statement.endswith("Not read: default, kube-node-lease, kube-public, "
                                "local-path-storage, sregym")


def test_with_no_namespace_list_it_says_so(tmp_path):
    s = Session(tmp_path)
    s.call("get_pod_summaries", {}, all_pods())
    c = s.comparison()
    assert c.statement.startswith("No namespace list was read, so other namespaces may exist")
    assert c.value["leader"] == []


def test_one_namespace_and_no_list_states_no_comparison(tmp_path):
    """A diagnosis that lists one namespace's pods gets no comparison fact."""
    s = Session(tmp_path)
    s.call("get_pod_summaries", {"namespace": "default"}, pods("default", 3))
    assert s.comparison() is None


def test_complete_is_relative_to_the_list_it_names(tmp_path):
    """A namespace created empty after the list was read is in neither result:
    no read could know of it, and the comparison claims nothing about it."""
    s = Session(tmp_path)
    s.call("get_namespaces", {}, ns_rows("a", "b"))
    s.call("get_pod_summaries", {}, pods("a", 2) + pods("b", 1))  # "c" exists, empty, unseen
    c = s.comparison()
    assert c.value["complete"] and c.value["leader"] == ["a"]
    assert c.statement.startswith("Of the 2 namespaces the cluster listed at 00:01:01")
    assert "c" not in c.value["namespaces"]


def test_a_namespace_in_the_result_but_not_on_the_list_is_counted(tmp_path):
    s = Session(tmp_path)
    s.call("get_namespaces", {}, ns_rows("a"))
    s.call("get_pod_summaries", {}, pods("a", 1) + pods("new", 4))
    c = s.comparison()
    assert c.value["namespaces"]["new"]["pods"] == 4 and c.value["leader"] == ["new"]


def test_a_tie_is_stated_as_a_tie(tmp_path):
    s = Session(tmp_path)
    s.call("get_namespaces", {}, ns_rows("kube-system", "openebs", "default"))
    s.call("get_pod_summaries", {}, pods("kube-system", 9) + pods("openebs", 9))
    c = s.comparison()
    assert c.value["leader"] == ["kube-system", "openebs"] and not c.value["leader_unique"]
    assert "kube-system and openebs have the most pods (9 each)" in c.statement
    assert "the only" not in c.statement
    # A tie backs "most", never "the only".
    assert unbacked(f"kube-system has the most pods [{c.id}].", s.log.facts) == []
    assert [f.word for f in unbacked(f"kube-system is the only namespace with 9 pods [{c.id}].",
                                     s.log.facts)] == ["the only"]


def test_a_recording_with_no_phase_states_no_running_count(tmp_path):
    s = Session(tmp_path)
    s.call("get_namespaces", {}, ns_rows("a", "b"))
    s.call("get_pod_summaries", {}, pods("a", 2, phase=None) + pods("b", 1, phase=None))
    c = s.comparison()
    assert not c.value["running_counted"] and "Running" not in c.statement
    assert c.value["leader"] == ["a"]
    assert [f.word for f in unbacked(f"a has the most running pods [{c.id}].", s.log.facts)] == [
        "running"]


def test_a_re_read_keeps_its_id_and_records_its_time(tmp_path):
    s = Session(tmp_path)
    [first] = [f for f in s.call("get_pod_summaries", {"namespace": "a"}, pods("a", 2))
               if f.key == "pods_ready"]
    s.call("get_events", {"namespace": "a"}, [])
    [again] = [f for f in s.call("get_pod_summaries", {"namespace": "a"}, pods("a", 2))
               if f.key == "pods_ready"]
    assert again.id == first.id
    assert again.source["seen"] == [{"n": 3, "at": "2026-12-12T00:01:03+00:00",
                                     "args": {"namespace": "a"}}]
    # The later read is kept beside the log, and read back with it.
    assert (tmp_path / "evidence" / READS).exists()
    [back] = [f for f in FactLog(tmp_path).facts if f.id == first.id]
    assert back.source["seen"][0]["n"] == 3


def test_the_newest_read_of_a_namespace_is_used_and_a_mix_names_no_leader(tmp_path):
    s = Session(tmp_path)
    s.call("get_namespaces", {}, ns_rows(*LISTED))
    s.call("get_pod_summaries", {}, all_pods())
    s.call("get_pod_summaries", {"namespace": "openebs"}, pods("openebs", 20))
    c = s.comparison()
    assert c.value["namespaces"]["openebs"]["pods"] == 20
    assert c.value["namespaces"]["kube-system"]["pods"] == 16
    assert not c.value["one_result"] and c.value["leader"] == []
    # The earlier comparison stays in the record, with its own id.
    assert len([f for f in s.log.facts if f.key == "pods_by_namespace"]) == 2


def test_a_re_read_after_a_mixed_one_makes_it_one_result_again(tmp_path):
    s = Session(tmp_path)
    s.call("get_namespaces", {}, ns_rows(*LISTED))
    s.call("get_pod_summaries", {}, all_pods())
    s.call("get_pod_summaries", {"namespace": "openebs"}, pods("openebs", 9))
    s.call("get_pod_summaries", {}, all_pods())
    c = s.comparison()
    assert c.value["one_result"] and c.value["leader"] == ["kube-system"]


def recorded(scenario: str, name: str) -> dict:
    return json.loads((SCENARIOS / scenario / "results" / name).read_text())


def test_on_a_recorded_scenario_with_no_phase(tmp_path):
    """nothing-is-wrong lists the namespaces, then every namespace's pods in one
    call, recorded before k8stools 4.8.0, so with no phase."""
    log = FactLog(tmp_path)
    for name in ("0019-k8s_get_namespaces.json", "0020-k8s_get_pod_summaries.json"):
        r = recorded("nothing-is-wrong", name)
        log.observe(r["tool"], r["tool"].removeprefix("k8s_"), r["arguments"],
                    SimpleNamespace(structured_content=r["structured"]), r["n"], r["at"])
    [c] = [f for f in log.facts if f.key == "pods_by_namespace"]
    assert c.value["complete"] and c.value["one_result"]
    assert c.value["leader"] == ["default"] and c.value["namespaces"]["default"]["pods"] == 27
    assert not c.value["running_counted"]
