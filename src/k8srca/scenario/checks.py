"""Deterministic checks (design 004 §6.2).

These run before any grader, cost nothing, and never flake. They exist because
a capture is a *closed world*: every pod, container, image and namespace the
agent could legitimately cite is in the file, so anything it names that is not
there was invented. Against a live cluster you can only ask whether an answer
sounds right; here you can ask whether every entity it names exists.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Iterable

from .model import ScenarioDir


@dataclass
class Finding:
    check: str
    detail: str


@dataclass
class CheckResult:
    findings: list[Finding] = field(default_factory=list)
    #: Reported but not gating. Some signals are worth surfacing on every run
    #: and worth failing none: they measure the weather rather than the answer.
    advisories: list[Finding] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return not self.findings

    def fail(self, check: str, detail: str) -> None:
        self.findings.append(Finding(check, detail))

    def advise(self, check: str, detail: str) -> None:
        self.advisories.append(Finding(check, detail))


# A Kubernetes *generated* name: a workload name followed by controller-assigned
# segments, e.g. `ad-5547bd5bd9-v65gj` or the replica set `ad-5547bd5bd9`.
#
# Checking every bare word against the capture is the obvious approach and is
# unusable: `ad`, `cart`, `checkout` and `frontend` are ordinary English, and a
# grader that flags them cries wolf on every answer until it is ignored. What is
# distinctive is the controller's hash segment -- five or more characters mixing
# letters and digits -- which essentially never occurs in prose. So the strict
# check is scoped to names carrying one. That is also where fabrication actually
# shows up: an agent that invents a pod invents a plausible-looking full name.
_NAME_TOKEN = re.compile(r"\b[a-z0-9]+(?:[-.][a-z0-9]+)+\b")
_HASH_SEGMENT = re.compile(r"^(?=[a-z0-9]{5,})(?=.*[a-z])(?=.*[0-9])[a-z0-9]+$")

# `repo/name:tag` or `host/repo/name:tag`. Tags are cited often and mistyped
# easily, and an image that is not in the capture is a hard fabrication. It
# must not start inside a `key:value`, or `ready:1/desired:1` reads as an image
# named `1/desired:1`; and its first path segment needs a letter, as every
# registry and namespace has.
_IMAGE_TOKEN = re.compile(r"(?<![\w:/.-])(?=[a-z0-9._-]*[a-z])[a-z0-9][a-z0-9._-]*(?:/[a-z0-9._-]+)+:[A-Za-z0-9._-]+\b")


def _looks_generated(token: str) -> bool:
    """True when a token carries a controller-assigned hash segment."""
    parts = token.split("-")
    return len(parts) >= 2 and any(_HASH_SEGMENT.match(p) for p in parts[1:])


def capture_entities(capture: dict) -> dict[str, set[str]]:
    """Every name the agent could legitimately cite, by kind."""
    out: dict[str, set[str]] = {k: set() for k in
                                ("pod", "container", "namespace", "node", "workload", "image")}

    def names(items: Iterable[Any], key: str = "name") -> set[str]:
        return {i[key] for i in items or [] if isinstance(i, dict) and i.get(key)}

    out["namespace"] |= names(capture.get("namespaces"))
    out["node"] |= names(capture.get("nodes"))
    for kind in ("deployments", "replicasets", "services", "statefulsets",
                 "configmaps", "cronjobs", "jobs", "pvcs"):
        out["workload"] |= names(capture.get(kind))

    for pod in capture.get("pods") or []:
        summary = pod.get("summary") or {}
        if summary.get("name"):
            out["pod"].add(summary["name"])
        for cs in pod.get("container_statuses") or []:
            if cs.get("container_name"):
                out["container"].add(cs["container_name"])
            if cs.get("image"):
                out["image"].add(cs["image"])
        spec = pod.get("spec") or {}
        for c in (spec.get("containers") or []) + (spec.get("init_containers") or []):
            if c.get("image"):
                out["image"].add(c["image"])

    # Images a workload ran before are as real as the one it runs now: "the
    # image went from 2.0.2-ad to 2.2.0-ad" cites the revision history, and an
    # answer quoting it was failed when only running images counted.
    for rs in capture.get("replicasets") or []:
        out["image"].update(i for i in rs.get("images") or [] if i)
    for history in capture.get("workload_histories") or []:
        for revision in history.get("revisions") or []:
            out["image"].update(i for i in revision.get("images") or [] if i)

    # An object the events name is as real as one still running: a pod deleted
    # before the capture is gone from `pods` but not from its events, and an
    # answer citing it from them was failed as fabricated (issue #4).
    kinds = {"Pod": "pod", "Node": "node", "Namespace": "namespace"}
    for event in capture.get("events") or []:
        if isinstance(event, dict) and event.get("involved_name"):
            out[kinds.get(event.get("involved_kind"), "workload")].add(event["involved_name"])
    return out


#: A quote's note in the Evidence block the host renders (design 017 §3.2):
#: `[2] "dial tcp kafka:9999: ..." (logs of default/checkout, ...)`.
_QUOTE_NOTE = re.compile(r'^(\[\d+\] )"(.*)"( \(.*\))$')


def without_quotes(answer: str) -> str:
    """The answer with the text of each quote note in its Evidence block taken out.

    The host prints a quote only after checking it word for word against the
    tool result it names, so it cannot name an invented object; but a quoted
    log line carries ids that are no object in the capture (an Envoy request
    id), which `closed_world` would fail as fabricated. Owner's decision,
    2027-01-02, recorded in plan 017's step 2 checkpoint."""
    head, sep, notes = answer.partition("\n*Evidence*\n")
    if not sep:
        return answer
    lines = [_QUOTE_NOTE.sub(r'\1""\3', line) for line in notes.splitlines()]
    return head + sep + "\n".join(lines)


def closed_world(answer: str, capture: dict) -> CheckResult:
    """Fail on any entity the answer names that the capture does not contain.
    Text quoted from a tool result, in the Evidence block, is not read
    (`without_quotes`)."""
    answer = without_quotes(answer)
    result = CheckResult()
    known = capture_entities(capture)
    all_names = set().union(*known.values())

    cited = {t for t in _NAME_TOKEN.findall(answer) if _looks_generated(t)}
    for token in sorted(cited - all_names):
        # An image reference contains '/' and ':' and is handled below; a bare
        # generated name that matches nothing is a fabricated object.
        if "/" in token or ":" in token:
            continue
        # A shortened name is still a real one: answers write node
        # `i-01a47734` for `i-01a47734339426210`, as people do. Fabrication
        # invents the hash, and an invented hash is no real name's prefix.
        if any(name.startswith(token) for name in all_names):
            continue
        result.fail("closed_world",
                    f"answer names {token!r}, which is not in the capture")

    for image in sorted(set(_IMAGE_TOKEN.findall(answer)) - known["image"]):
        # `demo:2.2.0` for the release whose images are `demo:2.2.0-ad`,
        # `demo:2.2.0-cart`, ...: the tag cut at a separator. A wrong tag
        # (`demo:2.9.9`) is no real image's prefix and still fails.
        if any(real.startswith(image) and real[len(image)] in "-._"
               for real in known["image"] if len(real) > len(image)):
            continue
        result.fail("closed_world",
                    f"answer cites image {image!r}, which is not in the capture")
    return result


# "1907 restarts", "restarted 1907 times", "restart count of 1907". The word
# boundary matters: without it "revision-2 timestamp" read as "2 times".
#
# "N times" is a restart count only after a restart verb. Alone it is far more
# often an event's count, which the facts layer prints as "FailedScheduling on
# Pod/x: 2 times" and answers cite as footnotes: 2026-10-25, over 638 saved
# answers, event counts were 66 of the 67 matches this change drops. The other
# was a real restart claim, "SIGKILL'd, and this has repeated 2,846 times",
# now unchecked: "repeated" is no restart verb, and answers write "repeated
# 62 times" of an event too. And a count is a whole number: "8.1 restarts in
# the last 2h" is a rate, and it read as "1 restarts".
_COUNT = r"(?<![\d.,])(\d[\d,]*)(?![\d,]*\.\d)"
_RESTARTS = re.compile(
    rf"(?:{_COUNT}\s*restarts\b|restart(?:ed|ing)\s+{_COUNT}\s*times\b"
    rf"|restart count(?:\s+of)?\s*[:=]?\s*{_COUNT})",
    re.I)


#: How far back to look for the object a number is about.
_ATTRIBUTION_WINDOW = 90


def _workload_key(pod: dict) -> str:
    """Which workload a pod belongs to: its owner, else its name less the hashes.

    Captures from before k8stools 2.3.0 have no owners, so the generated
    segments are stripped instead (``ad-5547bd5bd9-v65gj`` -> ``ad``).
    """
    summary = pod.get("summary") or {}
    if summary.get("owner"):
        return summary["owner"]
    parts = (summary.get("name") or "").split("-")
    if len(parts) > 1 and _POD_SUFFIX.match(parts[-1]):
        parts.pop()
        if len(parts) > 1 and _TEMPLATE_HASH.match(parts[-1]):
            parts.pop()
    return "-".join(parts)


#: Kubernetes' generated-name alphabet (apimachinery's rand.String: no vowels,
#: no 0/1/3), which can produce an all-letter suffix -- so unlike
#: `_HASH_SEGMENT` these do not require a digit.
_POD_SUFFIX = re.compile(r"^[bcdfghjklmnpqrstvwxz2456789]{5}$")
_TEMPLATE_HASH = re.compile(r"^[bcdfghjklmnpqrstvwxz2456789]{6,10}$")


def restart_counts(capture: dict) -> set[int]:
    """Every restart count an answer could truthfully cite.

    Per container, but also per pod and per workload: a pod's summary and
    k8stools' composites report the sum, so flagd's two containers at 13
    restarts each are correctly "26 restarts" for flagd.
    """
    counts: set[int] = set()
    by_workload: dict[str, int] = {}
    for pod in capture.get("pods") or []:
        per_container = [cs.get("restart_count") for cs in pod.get("container_statuses") or []
                         if cs.get("restart_count") is not None]
        counts.update(per_container)
        total = (pod.get("summary") or {}).get("restarts")
        if total is None and per_container:
            total = sum(per_container)
        if total is not None:
            counts.add(total)
            key = _workload_key(pod)
            by_workload[key] = by_workload.get(key, 0) + total
    counts.update(by_workload.values())
    return counts


def numeric_claims(answer: str, capture: dict, *, metrics: bool = False) -> CheckResult:
    """Fail on a restart count attributed to an object the capture disagrees with.

    Narrow twice over. A number is only checkable when we know which object and
    field it belongs to, and restart counts are the case where prose reliably
    says so -- they are also what a crash-loop answer cites most.

    The attribution requirement is the second narrowing, and it was learned the
    hard way. A correct answer reasoned "154 days of continuous looping at the
    5m backoff cap would produce on the order of ~44,000 restarts; `ad` has
    2,165" -- deriving a bound in order to argue the looping is intermittent.
    Flagging every "<N> restarts" failed that answer on its best sentence. A
    number with no object named near it is not a claim about any container, so
    it is left alone; the rubric grader sees the capture and can judge context
    that a regex cannot.

    A count is checked against pod and workload totals as well as containers'
    (:func:`restart_counts`), and attributed to the name *nearest* it. Both
    were learned from "`ad`'s dependency `flagd` is healthy (1/1, 26
    restarts)": 26 is flagd's pod total, and the failure blamed it on `ad`.

    With a metrics capture (`metrics`), a mismatch is an advisory. Prometheus
    counts restarts over any window an answer asks of it, and the capture
    holds only lifetime totals: "over the 30.9h Prometheus retains, the
    container restarted 327 times" is right, and failed (design 009 §7.5).
    The rubric grader, which sees the reports, judges those.
    """
    result = CheckResult()
    entities = capture_entities(capture)
    names = {n.lower() for n in entities["pod"] | entities["container"] | entities["workload"]}
    counts = restart_counts(capture)
    if not counts or not names:
        return result
    for match in _RESTARTS.finditer(answer):
        raw = next(g for g in match.groups() if g)
        value = int(raw.replace(",", ""))
        if value in counts:
            continue
        window = answer[max(0, match.start() - _ATTRIBUTION_WINDOW):match.start()].lower()
        attributed = _nearest_name(window, names)
        if attributed is None:
            continue
        (result.advise if metrics else result.fail)(
            "numeric_claims",
            f"answer claims {value} restarts for {attributed!r}; no container, "
            f"pod or workload in the capture has that count")
    return result


def _nearest_name(window: str, names: set[str]) -> str | None:
    """The name occurring last in the window -- the one the number is about."""
    best, best_end = None, -1
    for n in names:
        for m in re.finditer(r"(?<![a-z0-9-])" + re.escape(n) + r"(?![a-z0-9-])", window):
            if m.end() > best_end or (m.end() == best_end and len(n) > len(best or "")):
                best, best_end = n, m.end()
    return best


def must_identify(answer: str, terms: list[str]) -> CheckResult:
    """Fail when the answer never names something the cause turns on.

    Matched on word boundaries rather than as bare substrings. Truth files name
    short things -- a container called `ad`, a limit of `300Mi` -- and plain
    `in` would find `ad` inside "read", "load" and "already", passing an answer
    that never mentions the container at all.
    """
    result = CheckResult()
    for term in terms:
        pattern = r"(?<![A-Za-z0-9])" + re.escape(term) + r"(?![A-Za-z0-9])"
        if not re.search(pattern, answer, re.I):
            result.fail("must_identify", f"answer never mentions {term!r}")
    return result


def required_tools(called: Iterable[str], required: list[str]) -> CheckResult:
    """Fail when a tool the scenario exists to provoke was never called."""
    result = CheckResult()
    seen = {_unprefixed(name) for name in called}
    for tool in required:
        if _unprefixed(tool) not in seen:
            result.fail("required_tools", f"{tool} was never called")
    return result


def _unprefixed(name: str) -> str:
    """Drop a worker tool prefix so `k8s_get_events` matches `get_events`."""
    return name.split("_", 1)[1] if name.startswith("k8s_") else name


def budget(tool_calls: int, usd: float, limits) -> CheckResult:
    """Gate on tool calls; report cost.

    Cost is advisory because it does not measure what a budget is for. Across
    13 runs of one unchanged scenario, tool calls varied 2.3x (19-44, sd 7.7)
    while cost varied 3.4x ($0.25-$0.85, sd $0.16) -- and the run with the
    tightest call spread had the widest cost spread. They decouple: cost tracks
    thinking and delegation, not how many times the agent reached for a tool.

    A dollar cap derived from either therefore fails correct answers on an
    expensive day, which happened repeatedly before this. Tool calls remain a
    gate because running away is a real failure mode and the count is what
    004 §5's stopping scenario is about.
    """
    result = CheckResult()
    if tool_calls > limits.max_tool_calls:
        result.fail("budget",
                    f"{tool_calls} tool calls exceeds max_tool_calls={limits.max_tool_calls}")
    if usd > limits.max_usd:
        result.advise("budget",
                      f"${usd:.4f} over the ${limits.max_usd:.2f} advisory (cost is not "
                      f"a gate: it varies ~3x run to run on identical input)")
    return result


def run_all(sd: ScenarioDir, answer: str, called: Iterable[str],
            tool_calls: int, usd: float) -> CheckResult:
    """Every deterministic check, in the order that fails most cheaply first."""
    capture = sd.capture()
    combined = CheckResult()
    for part in (
        required_tools(called, sd.scenario.requires_tools),
        budget(tool_calls, usd, sd.scenario.budget),
        must_identify(answer, sd.truth.cause.must_identify),
        closed_world(answer, capture),
        numeric_claims(answer, capture, metrics=sd.scenario.sources.prometheus is not None),
    ):
        combined.findings.extend(part.findings)
        combined.advisories.extend(part.advisories)
    return combined
