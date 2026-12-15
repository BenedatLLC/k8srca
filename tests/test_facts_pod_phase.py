"""Facts from what k8stools 4.8.0 added (#74): a pod's phase, a pod nothing owns
that ran to completion, and the pods in phase Failed with their reason and message.

No scenario capture records phases yet (a capture made before 4.8.0 replays them
as None), so these run on k8stools' own results: its built-in fixture, with one
pod evicted and one finished, through its real composites.
"""

import json
from pathlib import Path

import k8stools
import pytest
from k8stools import mock_tools

from k8srca.facts import derive

EVICTED = ("The node was low on resource: memory. Threshold quantity: 100Mi, "
           "available: 88Mi. Container ad was using 512Mi, request is 256Mi.")


def pod(name, ns, ready, total, phase=None):
    row = {"name": name, "namespace": ns, "ready_containers": ready, "total_containers": total}
    return row | ({"phase": phase} if phase else {})


def about(facts, key):
    return [f for f in facts if f.key == key]


# -- get_pod_summaries: the phase -----------------------------------------------------

def test_pods_are_counted_by_phase():
    rows = [pod("a", "kube-system", 1, 1, "Running"), pod("b", "kube-system", 1, 1, "Running"),
            pod("job", "default", 0, 1, "Succeeded"), pod("c", "default", 1, 2, "Running"),
            pod("old", "default", 0, 1, "Failed")]
    facts = about(derive("get_pod_summaries", {}, rows), "pods_phase")
    assert [f.statement for f in facts] == [
        "default has 3 pods: 1 Running, 1 Succeeded, 1 Failed",
        "kube-system has 2 pods: 2 Running"]
    assert facts[0].value == {"Running": 1, "Succeeded": 1, "Failed": 1}
    assert facts[0].subject == "default/namespace"


def test_the_ready_count_is_still_stated_beside_it():
    facts = derive("get_pod_summaries", {"namespace": "default"},
                   [pod("job", "default", 0, 1, "Succeeded")])
    assert [f.statement for f in facts] == ["default has 1 pod, 0 with every container ready",
                                            "default has 1 pod: 1 Succeeded"]


def test_a_recording_before_the_phase_states_none():
    """Absent is unknown: nothing says these pods are running."""
    facts = derive("get_pod_summaries", {}, [pod("a", "default", 1, 1)])
    assert about(facts, "pods_phase") == []
    assert not any("Running" in f.statement or "running" in f.statement for f in facts)


def test_a_pod_without_a_phase_is_counted_apart():
    facts = about(derive("get_pod_summaries", {}, [pod("a", "default", 1, 1, "Running"),
                                                   pod("b", "default", 1, 1)]), "pods_phase")
    assert [f.statement for f in facts] == ["default has 2 pods: 1 Running, 1 with no phase recorded"]


# -- k8stools' own results: one pod evicted, one finished --------------------------------

@pytest.fixture(autouse=True)
def keep_mock_state(monkeypatch):
    """Whatever state the mock tools served before is served again afterwards."""
    monkeypatch.setattr(mock_tools, "_STATE", mock_tools._STATE)


@pytest.fixture
def cluster(tmp_path):
    """The built-in fixture with `ad`'s pod evicted and the bare test pod finished."""
    data = json.loads((Path(k8stools.__file__).parent / "fixtures" / "otel-demo.json").read_text())
    for p in data["pods"]:
        s = p["summary"]
        if s["name"] == "ad-647b4947cc-s5mpm":
            s.update(phase="Failed", reason="Evicted", message=EVICTED)
        if s["name"] == "test-pod-123":
            s.update(phase="Succeeded")
    path = tmp_path / "capture.json"
    path.write_text(json.dumps(data))
    mock_tools.load_mock_state(path, frozen=True)


def health():
    r = mock_tools.get_namespace_health("default")
    return r, derive("get_namespace_health", {"namespace": "default"}, r.model_dump(mode="json"))


def test_a_pod_nothing_owns_that_finished_is_not_a_ready_workload(cluster):
    r, facts = health()
    assert "Pod/test-pod-123 Succeeded" in r.healthy
    [done] = about(facts, "pods_succeeded")
    assert done.value == ["test-pod-123"]
    assert done.statement == ("1 pod in default that nothing owns ran to completion "
                              "(phase Succeeded): test-pod-123")
    [ready] = about(facts, "workloads_ready")
    assert ready.value == len(r.healthy) - 1


def test_an_evicted_pod_is_stated_with_its_reason_and_message(cluster):
    r, facts = health()
    assert r.failed_pods, "k8stools lists the evicted pod"
    [f] = about(facts, "pod_failed")
    assert f.subject == "default/Deployment/ad"
    assert f.value == {"pod": "ad-647b4947cc-s5mpm", "reason": "Evicted", "message": EVICTED}
    assert f.statement == f"ad's pod ad-647b4947cc-s5mpm is in phase Failed (Evicted): {EVICTED}"
    assert "doesn't record when it failed" in f.scope
    assert f.kb == ["pod_status_reason_evicted[P]", "eviction_message_states_reason[P]"]


def test_the_workload_report_states_it_too(cluster):
    r = mock_tools.get_workload_report("ad", "default", "Deployment")
    facts = derive("get_workload_report", {"namespace": "default", "name": "ad"},
                   r.model_dump(mode="json"))
    [f] = about(facts, "pod_failed")
    assert (f.subject, f.value["reason"]) == ("default/Deployment/ad", "Evicted")


def test_a_recording_before_4_8_states_neither():
    """The built-in fixture as k8stools ships it has no evicted or finished bare pod."""
    mock_tools.load_mock_state(frozen=True)
    _, facts = health()
    assert about(facts, "pod_failed") == [] and about(facts, "pods_succeeded") == []


# -- the lines, directly ------------------------------------------------------------

def failed(line):
    return about(derive("get_namespace_health", {"namespace": "shop"},
                        {"namespace": "shop", "failed_pods": [line]}), "pod_failed")


def test_a_failed_pod_without_a_reason_or_message():
    [f] = failed("Pod/broken: broken: Failed, pod age 5m0s")
    assert (f.subject, f.statement, f.kb) == ("shop/Pod/broken",
                                              "pod broken is in phase Failed", [])


def test_a_reason_other_than_eviction_has_no_knowledge_base_line():
    [f] = failed("Pod/deadline: deadline: Failed (DeadlineExceeded), pod age 1m0s: "
                 "Pod was active on the node longer than the specified deadline")
    assert f.value["reason"] == "DeadlineExceeded" and f.kb == []


def test_a_line_in_another_format_states_nothing():
    assert failed("something else entirely") == []
