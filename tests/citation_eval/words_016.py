"""The check for comparison and status words design 016 §3.3 proposed, kept as
the instrument of plan 016 step 1's count: the count dropped it (#79), so it is
not host code. A leader-word check is #85.

As proposed:

The figure check asks that every number in an answer's claims is in a fact the
answer cites. It cannot see words: "kube-system has the most running pods, with
16 [F2]" passes when F2 says kube-system has 16 pods, 16 ready, although F2
compares nothing and says nothing of a phase. This check asks that a short
list of words is backed by a fact **of the kind that can state it**, cited in
the same sentence:

- leader words ("most", "fewest", "least", "no other", "the only"): a
  comparison fact that names a leader; for "most", "fewest" and "least", one
  whose statement uses the word; for "no other" and "the only", one whose
  leader is unique;
- quantifiers ("all", "every", "none", "only"): an aggregate fact, one code
  states by counting a property over a whole set;
- status words ("running", "pending", "failed", "succeeded", "completed"): a
  fact that counts that phase.

It reads the kind of fact, never whether the word appears in it: common words
match by accident (design 016 §4). Facts the agent recorded (`by: agent`)
never back these words: they are its reading of one result, not a count code
made. It checks the kind, not what the fact is about, so a fact of the right
kind about the wrong subject passes (§3.3, "What it still passes").

KINDS classifies every key the facts layer states. A unit test reads the keys
from the code and fails on one it does not list, so a new fact cannot merge
until someone decides which words it backs.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from k8srca.facts.model import Fact
from k8srca.facts.render import MARKER, _claims, normalise

COMPARISON, AGGREGATE, PHASE = "comparison", "aggregate", "phase"

#: The kinds of every key the facts layer states (plan 016, "Fixed before step
#: 1"). An empty set is a fact that backs none of these words.
KINDS: dict[str, frozenset[str]] = {
    # Comparison facts (§3.1): they compare, count over every subject they
    # name, and count the Running phase where the record has phases.
    "pods_by_namespace": frozenset({COMPARISON, AGGREGATE, PHASE}),
    # Aggregates: a property counted over a whole set.
    "pods_ready": frozenset({AGGREGATE}),
    "workloads_ready": frozenset({AGGREGATE}),
    "nodes_ready": frozenset({AGGREGATE}),
    "killed_in_every_retained_life": frozenset({AGGREGATE}),
    # Phase facts.
    "pods_phase": frozenset({PHASE}),
    "pod_failed": frozenset({PHASE}),
    "pods_succeeded": frozenset({PHASE}),
    # Everything else the facts layer states backs none of the words.
    **{k: frozenset() for k in (
        "admission_webhook", "admission_webhooks_called", "claim_unbound", "cpu_usage",
        "events_horizon", "image_pull_failed", "last_change", "last_reason_share",
        "last_termination", "lives", "log_horizon", "log_matches", "log_span",
        "memory_limit", "memory_peak", "memory_usage", "metrics_horizon", "mounts_pvc",
        "namespace_status", "namespaces", "node_affinity", "node_conditions", "node_selector",
        "onset", "onset_after_change", "placement", "pod_unschedulable", "pods_unscheduled",
        "probes", "pvc_not_bound", "restart_rate", "restarts", "rollout_condition",
        "rollout_strategy", "runtime_sizing", "service_routing", "volume_failed", "waiting", "workload_health")},
}

#: Keys built from a pattern (`event_<reason>`), classified by their prefix.
PREFIXES: dict[str, frozenset[str]] = {
    "event_": frozenset(),
    "network_policy_": frozenset(),
}

LEADER = ("no other", "the only", "most", "fewest", "least")
QUANTIFIER = ("all", "every", "none", "only")
#: Each status word and the phase that backs it: "completed" is phase Succeeded.
STATUS = {"running": "Running", "pending": "Pending", "failed": "Failed",
          "succeeded": "Succeeded", "completed": "Succeeded"}

#: "Most likely", the answer's own heading (010 §5.1), is not a comparison.
_NOT_A_WORD = re.compile(r"\bmost likely\b", re.IGNORECASE)
#: A sentence ends at ".", "!" or "?" followed by a space, or at the end of a
#: line, so a list item is a sentence.
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")


def kinds(fact: Fact) -> frozenset[str]:
    """The kinds of fact `fact` is; empty for a key KINDS does not list, so an
    unlisted fact flags a word rather than passing it."""
    if fact.key in KINDS:
        return KINDS[fact.key]
    for prefix, k in PREFIXES.items():
        if fact.key.startswith(prefix):
            return k
    return frozenset()


def phases(fact: Fact) -> set[str]:
    """The phases `fact` counts."""
    if fact.key == "pods_phase" and isinstance(fact.value, dict):
        return set(fact.value)
    if fact.key == "pod_failed":
        return {"Failed"}
    if fact.key == "pods_succeeded":
        return {"Succeeded"}
    if fact.key == "pods_by_namespace" and isinstance(fact.value, dict):
        return {"Running"} if fact.value.get("running_counted") else set()
    return set()


@dataclass
class Flag:
    #: The listed word, as the check matched it (lower case).
    word: str
    #: "leader", "quantifier" or "status".
    group: str
    #: The sentence it is in, markers included, as the agent wrote it.
    sentence: str


def sentences(answer: str) -> list[str]:
    """The claim part's sentences: the lines before a next-steps heading, split
    at a sentence's end."""
    out = []
    for line in _claims(normalise(answer)):
        out += [s for s in _SENTENCE_END.split(line.strip()) if s.strip()]
    return out


def words_in(sentence: str) -> list[tuple[str, str]]:
    """The listed words in `sentence`, as (word, group), markers and "most
    likely" left out. "the only" and "no other" are read before "only"."""
    text = _NOT_A_WORD.sub(" ", MARKER.sub(" ", sentence)).lower()
    found = []
    for phrase in ("no other", "the only"):
        if re.search(rf"\b{phrase}\b", text):
            found.append((phrase, "leader"))
            text = re.sub(rf"\b{phrase}\b", " ", text)
    for group, listed in (("leader", LEADER[2:]), ("quantifier", QUANTIFIER),
                          ("status", tuple(STATUS))):
        for w in listed:
            if re.search(rf"\b{w}\b", text):
                found.append((w, group))
    return found


def backs(fact: Fact, word: str, group: str) -> bool:
    """Whether `fact`, cited beside `word`, can state it."""
    if fact.by != "code":
        return False
    k = kinds(fact)
    if group == "quantifier":
        return AGGREGATE in k
    if group == "status":
        return PHASE in k and STATUS[word] in phases(fact)
    value = fact.value if isinstance(fact.value, dict) else {}
    if COMPARISON not in k or not value.get("leader"):
        return False
    if word in ("no other", "the only"):
        return bool(value.get("leader_unique"))
    return re.search(rf"\b{word}\b", fact.statement, re.IGNORECASE) is not None


def unbacked(answer: str, facts: list[Fact]) -> list[Flag]:
    """Every listed word in the claim part that no fact cited in its own
    sentence backs. A sentence with a listed word and no marker is flagged."""
    by_id = {f.id: f for f in facts}
    out = []
    for s in sentences(answer):
        cited = [by_id[i.strip()] for m in MARKER.finditer(s) for i in m.group(1).split(",")
                 if i.strip() in by_id]
        for word, group in words_in(s):
            if not any(backs(f, word, group) for f in cited):
                out.append(Flag(word, group, s))
    return out


_NEEDS = {
    "leader": "a comparison fact that names a leader",
    "quantifier": "a fact that counts over the whole set",
    "status": "a fact that counts that phase",
}


def problem(flags: list[Flag], facts: list[Fact]) -> str | None:
    """The revision turn's sentence for `flags`, or None."""
    if not flags:
        return None
    lines = []
    for f in flags:
        quote = f.sentence if len(f.sentence) <= 160 else f.sentence[:157] + "..."
        lines.append(f'"{f.word}" in "{quote}" needs {_NEEDS[f.group]}')
    text = ("These words claim more than the facts cited in their own sentence state: "
            + "; ".join(lines) + ". Cite, in that sentence, the fact that states each "
            "(a comparison fact where one exists), or reword the claim to what its cited "
            "facts state.")
    if any(f.group == "leader" for f in flags) and any(x.key == "pods_ready" for x in facts):
        text += (" To compare namespaces' pods, list them with one get_pod_summaries call "
                 "with no namespace: a comparison fact names a leader only from one result "
                 "that lists every namespace.")
    return text
