"""Citations a reply cannot support (#57).

When a session's facts log held facts but none bore on the question (an
inventory question after an investigation), the checks asked the reply to cite
anyway, and the agent did, in one of two forms: a real marker naming an
unrelated fact, or a bracket in a form no check reads, `[F1: the
investigator's namespace listing]`, which was posted as written. Both look
like grounded answers to a reader.

Part 1: a bracket that starts like a marker but is not one is flagged, so the
revision turn asks for it rewritten, and rendering leaves it as written. An
earlier version dropped it, and #57's offline comparison showed that deleting
the agent's own claims and citations it meant (`[F21 shows its last restart was
12 days ago]`, `[F5-F14]`). Part 2 (option (a) on the issue): the inventory tools derive facts,
so an inventory answer has something true to cite.

Design 016 §3.2 then changed part 1 in two ways: lists and short ranges are
read as the citations they name, and a claim in brackets that survives the
revision is posted with a line saying no check compared it with its facts.
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from types import SimpleNamespace

import k8stools.k8s_tools as k8s
import pytest

from k8srca.facts import Fact, FactLog
from k8srca.facts.derive import derive
from k8srca.facts.render import NOT_CHECKED, malformed_markers, normalise, render, render_workspace
from k8srca.review import answer_problems

#: What the agent posted in the runs #57 cites (sessions in the issue's table).
OFF_FORM = [
    "default, kube-node-lease, kube-public, kube-system, and kubernetes-dashboard "
    "[F1: k8s-investigator's namespace listing].",
    "kube-system and default are confirmed to exist "
    "[F12 for kube-system; default confirmed readable with workload data].",
]

UNRELATED = Fact("default/Pod/fraud-detection-74c96487b7-w5qr8", "event", 13149,
                 "Pulled on Pod/fraud-detection-74c96487b7-w5qr8: 13149 times",
                 scope="events as read")


def workspace(tmp_path: Path, facts: list[Fact] = ()) -> Path:
    (tmp_path / "evidence").mkdir(parents=True, exist_ok=True)
    (tmp_path / "evidence" / "facts.jsonl").write_text("")
    if facts:
        FactLog(tmp_path).add(list(facts), {"tool": "k8s_get_events", "n": 1})
    return tmp_path


def ns_rows(*names: str, status: str = "Active") -> list[dict]:
    return [k8s.NamespaceSummary(name=n, status=status, age=dt.timedelta(days=3))
            .model_dump(mode="json") for n in names]


def pod(name: str, ns: str, ready: int, total: int) -> dict:
    return k8s.PodSummary(name=name, namespace=ns, total_containers=total,
                          ready_containers=ready, restarts=0, last_restart=None,
                          age=dt.timedelta(days=1)).model_dump(mode="json")


# -- part 1: what looks like a marker -----------------------------------------------

#: Off-form brackets from saved scenario answers (#57's offline comparison):
#: citations meant as real ones, which design 016 §3.2 reads ...
LISTS = ["[F5-F14]", "[F28\u2013F34]", "[F7\u2011F12]", "[F17/F23]", "[F1,F7-F9]"]
#: ... and claims written inside the brackets, which it never rewrites.
FROM_SCENARIOS = [
    "[F14, F15, events]", "[F6 \u2014 exit reason is \"Error\", not OOM]",
    "[F21 shows its last restart was 12 days ago]", "[F7-style facts for both]",
]


@pytest.mark.parametrize("answer", OFF_FORM)
def test_an_off_form_marker_is_posted_as_written_and_marked_not_checked(tmp_path, answer):
    ws = workspace(tmp_path, [UNRELATED])
    assert render_workspace(answer, ws) == f"{answer}\n\n{NOT_CHECKED}"


@pytest.mark.parametrize("bracket", LISTS)
def test_the_scenario_lists_and_ranges_are_read_as_citations(tmp_path, bracket):
    ws = workspace(tmp_path, [UNRELATED])
    answer = f"Pulled 13149 times [F1], and more {bracket}."
    assert malformed_markers(normalise(answer)) == []
    assert not [p for p in answer_problems(answer, ws) if "look like fact markers" in p]


@pytest.mark.parametrize("bracket", FROM_SCENARIOS)
def test_the_scenario_forms_are_flagged_and_kept_word_for_word(tmp_path, bracket):
    ws = workspace(tmp_path, [UNRELATED])
    answer = f"Pulled 13149 times [F1], and more {bracket}."
    assert malformed_markers(answer) == [bracket]
    [flag] = [p for p in answer_problems(answer, ws) if "look like fact markers" in p]
    assert bracket in flag
    r = render(answer, FactLog(ws).facts)
    assert r.prose == f"Pulled 13149 times [1], and more {bracket}."
    # Nothing inside it is lost from the length check either.
    without = render("Pulled 13149 times [F1], and more.", FactLog(ws).facts)
    assert r.words == without.words + len(bracket.split())


@pytest.mark.parametrize("answer", OFF_FORM)
@pytest.mark.parametrize("with_facts", [True, False])
def test_an_off_form_marker_is_flagged_whatever_the_record_holds(tmp_path, answer, with_facts):
    ws = workspace(tmp_path, [UNRELATED] if with_facts else [])
    problems = answer_problems(answer, ws)
    [flag] = [p for p in problems if "look like fact markers" in p]
    assert malformed_markers(answer)[0] in flag


def test_a_well_formed_marker_renders_as_before(tmp_path):
    ws = workspace(tmp_path, [UNRELATED])
    r = render("Pulled 13149 times [F1]. Again [F1, F1].", FactLog(ws).facts)
    assert r.malformed == [] and r.unresolved == []
    assert r.prose == "Pulled 13149 times [1]. Again [1][1]."


@pytest.mark.parametrize("text", ["[FATAL] crash", "[F] note", "[F12x] id", "a [b] c"])
def test_brackets_that_are_not_marker_like_are_left_alone(text):
    assert malformed_markers(text) == []
    assert render(text, []).prose == text


def test_a_trailing_space_inside_the_brackets_is_off_form():
    assert malformed_markers("x [F1 ]") == ["[F1 ]"]


def test_a_figure_inside_an_off_form_marker_is_still_checked(tmp_path):
    """It is a claim the reader sees, so it needs a fact like any other."""
    ws = workspace(tmp_path, [UNRELATED])
    problems = answer_problems("Pulled 13149 times [F1] [F1: also 4242 elsewhere].", ws)
    assert any("4242" in p for p in problems if p.startswith("These figures"))


# -- part 2: the inventory tools state facts --------------------------------------

def test_get_namespaces_states_the_list():
    [f] = derive("get_namespaces", {}, {"result": ns_rows("default", "kube-system")})
    assert f.subject == "cluster/namespaces" and f.value == ["default", "kube-system"]
    assert f.statement == "the cluster has 2 namespaces: default, kube-system"


def test_a_namespace_that_is_not_active_is_its_own_fact():
    facts = derive("get_namespaces", {}, ns_rows("default") + ns_rows("old", status="Terminating"))
    assert [f.statement for f in facts][1:] == ["namespace old is Terminating"]


def test_get_pod_summaries_states_counts_per_namespace_without_saying_running():
    rows = [pod("a", "kube-system", 1, 1), pod("b", "kube-system", 1, 1),
            pod("c", "default", 1, 2), pod("job", "default", 0, 1)]
    facts = derive("get_pod_summaries", {}, rows)
    assert [f.statement for f in facts] == [
        "default has 2 pods, 0 with every container ready",
        "kube-system has 2 pods, 2 with every container ready"]
    # The result gives no phase: a completed Job's pod is not called running.
    assert not any("running" in f.statement for f in facts)
    assert facts[0].scope == "the pods of every namespace, as read"


def test_one_namespace_is_scoped_to_it():
    [f] = derive("get_pod_summaries", {"namespace": "default"}, [pod("a", "default", 1, 1)])
    assert f.statement == "default has 1 pod, 1 with every container ready"
    assert f.scope == "the pods of default, as read"


@pytest.mark.parametrize("tool", ["get_namespaces", "get_pod_summaries"])
def test_an_empty_result_states_nothing(tool):
    assert derive(tool, {}, {"result": []}) == []


# -- the case #57 describes, end to end -------------------------------------------

def test_an_inventory_follow_up_after_an_investigation_can_cite_what_it_says(tmp_path):
    """The record holds an unrelated fact from the investigation; the follow-up
    lists namespaces. It now has the namespace list to cite, and citing it
    passes the checks; before, its only options were UNRELATED or no marker."""
    ws = workspace(tmp_path, [UNRELATED])
    result = SimpleNamespace(structured_content={"result": ns_rows("default", "kube-system")})
    [listed] = FactLog(ws).observe("k8s_get_namespaces", "get_namespaces", {}, result)
    answer = f"The namespaces are default and kube-system [{listed.id}]."
    assert answer_problems(answer, ws) == []
    posted = render_workspace(answer, ws)
    assert "the cluster has 2 namespaces: default, kube-system" in posted


def test_the_recorded_inventory_results_state_their_facts():
    """On nothing-is-wrong's replay (its capture holds default's pods only)."""
    import json

    d = Path(__file__).parent / "scenarios" / "nothing-is-wrong" / "results"
    out = []
    for tool in ("k8s_get_namespaces", "k8s_get_pod_summaries"):
        [path] = d.glob(f"*-{tool}.json")
        e = json.loads(path.read_text())
        r = e.get("structured") or json.loads(e["text"][0])
        out += [f.statement for f in derive(e["tool"].split("_", 1)[1], e["arguments"], r)]
    assert out == [
        "the cluster has 5 namespaces: default, kube-node-lease, kube-public, kube-system, "
        "kubernetes-dashboard",
        "default has 27 pods, 25 with every container ready"]
