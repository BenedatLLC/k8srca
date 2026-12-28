"""Comparison facts: derived across results, from the facts recorded so far
(design 016 §3.1).

Each fact comes from one result. A comparison needs every subject compared,
which may arrive in several results, so after each append to `facts.jsonl`
the worker states the comparisons the record supports, from the record, never
from the cluster.

The first is over each namespace's pods (`pods_ready` and `pods_phase`). A
comparison fact says what it does not cover:
- it names a leader ("most") only when a namespace list was read and one
  result listed every namespace's pods; complete is relative to that list,
  whose read time it names;
- when the counts come from separate calls, it gives every count and names no
  leader, since separate calls read the cluster at separate moments;
- otherwise it gives the counts it has and names what it has not read.
A tie for the most is stated as a tie, and the value records whether the
leader is unique, so the word check can tell a tie from a lead (§3.3).

Where the record holds two reads of one namespace, the newest is used.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .model import Fact

KEY = "pods_by_namespace"
SUBJECT = "cluster/namespaces"
TOOL = "comparison of k8s_get_pod_summaries results"


@dataclass
class _Read:
    n: int
    at: str | None
    every: bool  # listed every namespace's pods (no namespace argument)
    pods: dict[str, int] = field(default_factory=dict)
    running: dict[str, int] = field(default_factory=dict)
    #: The result recorded phases, so a namespace absent from it has 0 Running.
    phased: bool = False


def reads(f: Fact) -> list[dict]:
    """Every read of `f`: the one that first stated it, then each re-read."""
    first = {k: f.source.get(k) for k in ("n", "at", "args")}
    return [first, *f.source.get("seen", [])]


def _every(read: dict, f: Fact) -> bool:
    args = read.get("args")
    if args is not None:
        return not args.get("namespace")
    # Recorded before reads kept their arguments: the scope says which.
    return "every namespace" in (f.scope or "")


def _clock(at: str | None, n: int | None) -> str:
    return at[11:19] if at and len(at) >= 19 else f"result {n}"


def _ns(f: Fact) -> str:
    return f.subject.split("/", 1)[0]


def _newest(facts: list[Fact]) -> Fact | None:
    def last_n(f: Fact) -> int:
        return max((r.get("n") or 0) for r in reads(f))
    return max(facts, key=last_n) if facts else None


def _join(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def pods_by_namespace(facts: list[Fact]) -> Fact | None:
    """The comparison of each namespace's pods the record supports, or None
    when it holds pods for fewer than two namespaces and no namespace list."""
    code = [f for f in facts if f.by == "code"]
    pods = [f for f in code if f.key in ("pods_ready", "pods_phase")
            and f.subject.endswith("/namespace")]
    if not any(f.key == "pods_ready" for f in pods):
        return None
    listing = _newest([f for f in code if f.key == "namespaces"])
    listed = list(listing.value) if listing else None

    results: dict[int, _Read] = {}
    for f in pods:
        for r in reads(f):
            if r.get("n") is None:
                continue
            res = results.setdefault(r["n"], _Read(r["n"], r.get("at"), _every(r, f)))
            if f.key == "pods_ready":
                res.pods[_ns(f)] = (f.value or {}).get("pods", 0)
            else:
                res.running[_ns(f)] = (f.value or {}).get("Running", 0)
                res.phased = True

    seen = sorted({ns for res in results.values() for ns in res.pods})
    universe = list(listed or []) + [ns for ns in seen if ns not in (listed or [])]
    if listed is None and len(seen) < 2:
        return None

    def covers(res: _Read, ns: str) -> bool:
        # A result over every namespace lists only the pods that exist: a
        # namespace on the list and absent from it has none.
        return ns in res.pods or (res.every and listed is not None and ns in listed)

    chosen: dict[str, _Read] = {}
    for ns in universe:
        cands = [res for res in results.values() if covers(res, ns)]
        if cands:
            chosen[ns] = max(cands, key=lambda res: res.n)
    if not chosen:
        return None

    counts: dict[str, dict] = {}
    for ns, res in chosen.items():
        p = res.pods.get(ns, 0)
        run = res.running.get(ns, 0 if (res.phased or p == 0) else None)
        counts[ns] = {"pods": p, "running": run, "result": res.n, "at": res.at}
    missing = [ns for ns in (listed or []) if ns not in chosen]
    used = sorted({res.n for res in chosen.values()})
    one = len(used) == 1 and results[used[0]].every
    complete = listed is not None and not missing
    running_counted = all(c["running"] is not None for c in counts.values())

    order = sorted(counts, key=lambda ns: (-counts[ns]["pods"], ns))

    def count(ns: str) -> str:
        c = counts[ns]
        if c["pods"] == 0:
            return f"{ns} no pods"
        run = f" ({c['running']} Running)" if c["running"] is not None else ""
        return f"{ns} {c['pods']} pod{'' if c['pods'] == 1 else 's'}{run}"

    leader: list[str] = []
    running_leader: list[str] = []
    if listed is not None:
        last = max(reads(listing), key=lambda r: r.get("n") or 0)
        when = _clock(last.get("at"), last.get("n"))
        head = f"Of the {len(listed)} namespaces the cluster listed at {when}"
    else:
        head = "No namespace list was read, so other namespaces may exist"
    if complete and one:
        res = results[used[0]]
        top = counts[order[0]]["pods"]
        leader = [ns for ns in order if counts[ns]["pods"] == top]
        lead = (f"{leader[0]} has the most pods ({top})" if len(leader) == 1
                else f"{_join(leader)} have the most pods ({top} each)")
        if running_counted:
            rtop = max(c["running"] for c in counts.values())
            running_leader = [ns for ns in order if counts[ns]["running"] == rtop]
            if sorted(running_leader) == sorted(leader):
                lead += f" and the most Running ({rtop}{' each' if len(leader) > 1 else ''})"
            else:
                verb, each = ("has", "") if len(running_leader) == 1 else ("have", " each")
                lead += f"; {_join(running_leader)} {verb} the most Running ({rtop}{each})"
        statement = (f"{head}, all {len(listed)} read in one call at {_clock(res.at, res.n)}: "
                     f"{lead}; " + ", ".join(count(ns) for ns in order))
    elif complete:
        times = [_clock(results[n].at, n) for n in used]
        statement = (f"{head}, all {len(listed)} read, in {len(used)} separate calls between "
                     f"{min(times)} and {max(times)}: " + ", ".join(count(ns) for ns in order))
    else:
        if listed is not None:
            read = f"{head}, {len(chosen)} read: "
        else:
            read = f"{head}. Read: "
        statement = read + ", ".join(count(ns) for ns in order)
        if missing:
            statement += f". Not read: {', '.join(missing)}"

    # The key is written out, not KEY, so the classification test can read it.
    return Fact(SUBJECT, "pods_by_namespace", {
        "namespaces": counts, "listed": listed, "complete": complete, "one_result": one,
        "leader": leader, "leader_unique": len(leader) == 1, "running_leader": running_leader,
        "running_counted": running_counted, "missing": missing,
    }, statement,
        scope="the pods recorded so far, the newest read of each namespace",
        source={"tool": TOOL, "facts": sorted({f.id for f in pods if f.id} |
                                               ({listing.id} if listing and listing.id else set()))})
