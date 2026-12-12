"""`kb_query.py open` prints the leader `ranking` chose for the symptom (#18).

A claim can sit in two groups: a candidate of the symptom, and a sub-cause of
another candidate. `open` used to pick its "most likely" line from every
group's winners at once, so a claim that won only the second group was printed
as the leader. On the `jvm-oom-on-startup` capture that put "application
crash, weak" over `oom-kill`, the true cause, which `ranking` had chosen at
moderate. These tests fail if that pick returns.
"""

from __future__ import annotations

import io
import json
import sys
import types
from contextlib import redirect_stdout
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills" / "k8s-rca"
sys.path.insert(0, str(SKILL))
import kb_query as Q  # noqa: E402

from k8srca.facts.derive import derive  # noqa: E402
from k8srca.facts.log import FactLog  # noqa: E402

SCENARIOS = ROOT / "tests" / "scenarios"


def open_on_capture(tmp_path: Path, scenario: str, symptom: str, workload: str) -> str:
    """`open`'s output on the facts the facts layer derives from a scenario's
    recorded results: no model, no cluster."""
    log = FactLog(tmp_path)
    for p in sorted((SCENARIOS / scenario / "results").glob("*.json")):
        e = json.loads(p.read_text())
        if e.get("is_error"):
            continue
        r = e.get("structured") or json.loads(e["text"][0])
        log.add(derive(e["tool"].split("_", 1)[1], e["arguments"], r),
                {"tool": e["tool"], "n": e["n"]})
    evidence, Q.EVIDENCE = Q.EVIDENCE, tmp_path / "evidence"  # not a real record: writes nothing
    try:
        buf = io.StringIO()
        with redirect_stdout(buf):
            Q.cmd_open(Q.load(), types.SimpleNamespace(
                symptom=symptom, workload=workload, facts=None, facts_log=str(log.path)))
    finally:
        Q.EVIDENCE = evidence
    return buf.getvalue()


def most_likely(out: str) -> str:
    return next(line for line in out.splitlines() if line.startswith("most likely:"))


# -- on the recorded captures ------------------------------------------------------

def test_the_jvm_oom_capture_prints_oom_kill(tmp_path):
    out = open_on_capture(tmp_path, "jvm-oom-on-startup", "pod-restarting", "ad")
    line = most_likely(out)
    assert line.startswith("most likely: ") and "[oom-kill], moderate" in line
    assert "within it, " in line and "[memory-limit-too-low]" in line
    # The claim that won only another group's sub-causes is not the leader.
    assert "application-crash" not in line
    # And the leader is not also listed as undecided below it.
    assert "  OOM [oom-kill]" not in out.split("not decided", 1)[-1]


def test_a_tie_among_the_symptoms_candidates_prints_no_leader(tmp_path):
    out = open_on_capture(tmp_path, "itbench-105-invalid-command", "pod-restarting",
                          "product-catalog")
    assert most_likely(out) == "most likely: no leading cause"
    assert "pod-restarting's candidates: no leading cause -- " in out


# -- the rule, on a synthetic tree -------------------------------------------------

def test_ranking_keys_each_leader_by_the_group_it_won():
    K = Q.load()["knowledge"]
    st = {"a": Q.Standing("moderate", 2), "b": Q.Standing("weak", 1),
          "x": Q.Standing("weak", 1), "y": Q.Standing("open", 0)}
    # `b` is a candidate of the symptom and also a sub-cause of `a`, where it wins.
    groups = {"s's candidates": ["b", "a"], "a's sub-causes": ["b", "y"]}
    _, leads = Q.ranking(K, groups, st, {"k8stools"})
    assert leads == {"s's candidates": "a", "a's sub-causes": "b"}
    assert Q.leading_chain(leads, "s's candidates") == ["a", "b"]


def test_the_chain_follows_each_leaders_own_sub_causes():
    leads = {"s's candidates": "a", "a's sub-causes": "c", "c's sub-causes": "d",
             "b's sub-causes": "e"}  # b's group is not under the leader
    assert Q.leading_chain(leads, "s's candidates") == ["a", "c", "d"]


@pytest.mark.parametrize("leads", [{}, {"b's sub-causes": "e"}])
def test_no_leader_among_the_candidates_is_an_empty_chain(leads):
    assert Q.leading_chain(leads, "s's candidates") == []


def test_a_cycle_in_the_sub_causes_ends_the_chain():
    leads = {"s's candidates": "a", "a's sub-causes": "b", "b's sub-causes": "a"}
    assert Q.leading_chain(leads, "s's candidates") == ["a", "b"]
