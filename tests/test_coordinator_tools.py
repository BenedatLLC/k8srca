"""The coordinator's prompt and its tools agree (#50).

The prompt told the coordinator to do single lookups itself (pod summaries,
container statuses) that none of its tools could make, and it held no listing
of namespaces at all. Asked which namespaces exist, it started the
investigator to make one call. These tests hold the prompt to the tools the
coordinator is actually given in k8srca.yaml, in both directions.
"""

from __future__ import annotations

import re

import k8stools.k8s_tools as k8s

from k8srca.config import load

COORDINATOR = "rca-coordinator"


def _coordinator():
    cfg = load()
    agent = cfg.agents[COORDINATOR]
    group = cfg.server("k8stools").group(agent.mcp_tools["k8stools"])
    return set(group), agent.system_prompt.read_text()


def _named(text: str) -> set[str]:
    """The k8stools tools a text names."""
    return {f.__name__ for f in k8s.TOOLS
            if re.search(rf"\b{f.__name__}\b", text)}


def test_the_prompt_names_only_tools_the_coordinator_holds():
    held, prompt = _coordinator()
    assert _named(prompt) <= held, (
        f"{COORDINATOR}'s prompt names {sorted(_named(prompt) - held)}, which its "
        "tool group in k8srca.yaml does not give it")


def test_the_prompt_names_every_tool_the_coordinator_holds():
    held, prompt = _coordinator()
    assert held <= _named(prompt), (
        f"{COORDINATOR} holds {sorted(held - _named(prompt))}, which its prompt "
        "never names, so it cannot know to use them itself")


def test_the_coordinator_can_list_namespaces_itself():
    held, _ = _coordinator()
    assert "get_namespaces" in held


def test_a_cluster_wide_pod_listing_stays_with_the_investigator():
    """001 §3.3 divides the work by volume: a sweep is the investigator's."""
    held, _ = _coordinator()
    assert "get_pod_summaries" not in held
