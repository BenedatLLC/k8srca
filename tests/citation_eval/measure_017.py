"""Plan 017 step 1: the built code over the run archive (design 017 §1's count, rerun).

For every figure the old figures check flagged and the final answer dropped,
in a run whose workspace is archived: would the built code have given it a
source? The same question 87-count.py (the simulation, in the run archive)
asked, answered by k8srca.facts rather than by the simulation's own rules:

- the lookup names a fact, or offers a result line to quote (017 §3.4);
- else rule 1: the whole time it is a piece of is in a fact or result;
- else rule 2: the same value, in another format, is in a fact or result;
- else rule 3: it is worked out in its sentence from figures a fact or result
  states.

Prints the counts, overall and for the 2026-12-29 baseline. Reads only the
archive; no model calls.

    uv run python tests/citation_eval/measure_017.py [--root /mnt/cluster-data/k8srca-runs]
"""

from __future__ import annotations

import argparse
import collections
import glob
import json
import os
import re

from k8srca.facts import figures as fig
from k8srca.facts.lookup import locate
from k8srca.facts.model import Fact
from k8srca.facts.results import load

FIG = re.compile(r"These figures are in no fact it cites: (.*?)\. Cite")
BASEFILE = "20261230T022507Z-2097272.jsonl"


def bound(tok: str, text: str) -> bool:
    return re.search(r"(?<![\w.])" + re.escape(tok) + r"(?![\w])", text) is not None


def facts_of(ws: str) -> list[Fact]:
    p = os.path.join(ws, "evidence", "facts.jsonl")
    out = []
    if os.path.exists(p):
        for line in open(p, errors="replace"):
            try:
                out.append(Fact.from_dict(json.loads(line)))
            except (ValueError, TypeError):
                continue
    return out


def figure_for(t: str, answer: str) -> fig.Figure | None:
    """The built check's figure that the old check's token belongs to."""
    for line in answer.splitlines():
        found = fig.figures(line)
        exact = next((f for f in found if f.token == t), None)
        if exact:
            return exact
        for f in found:
            if f.kind == "time" and re.search(r"(?<!\d)" + re.escape(t) + r"(?!\d)", f.token):
                return f
        for f in found:
            if f.kind == "number" and (f.number == t.replace(",", "")
                                       or re.match(re.escape(t) + r"(?![\d,.])", f.token)):
                return f
    return None


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default="/mnt/cluster-data/k8srca-runs")
    a = ap.parse_args()
    ws_of = {}
    for d in glob.glob(f"{a.root}/*/workspaces/sesn_*"):
        ws_of.setdefault(os.path.basename(d), d)
    recs, src = {}, {}
    for p in sorted(glob.glob(f"{a.root}/*/runs/*.jsonl")):
        b = os.path.basename(p)
        if "checklist" in b or b.startswith(("retro", "87-")):
            continue
        for line in open(p):
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if isinstance(r, dict) and r.get("session_id") and r.get("scenario_id"):
                recs[r["session_id"]] = r
                src[r["session_id"]] = b
    how, base = collections.Counter(), collections.Counter()
    stats = collections.Counter()
    for sid, r in recs.items():
        toks = []
        for s in (r.get("review") or {}).get("answer") or []:
            if m := FIG.search(s):
                toks += [t.strip() for t in m.group(1).split(", ") if t.strip()]
        if not toks:
            continue
        final, first = r.get("answer") or "", r.get("first_answer") or ""
        ws = ws_of.get(sid)
        facts = results = said = None
        for t in dict.fromkeys(toks):
            stats["flagged"] += 1
            if bound(t, final):
                stats["kept"] += 1
                continue
            stats["dropped"] += 1
            if ws is None:
                stats["no workspace"] += 1
                continue
            if facts is None:
                facts, results = facts_of(ws), load(ws)
                texts = [f"{f.statement} {f.scope}" for f in facts]
                texts += [line for res in results.values() for line in res.lines()]
                said = fig.Said.of(texts)
            f = figure_for(t, first)
            kind = "today's finding"
            if f is None:
                kind = "not read as a figure"
            elif (found := locate(f, facts, results)) is not None:
                kind = "names a fact" if found.kind == "fact" else "offers a quote"
            elif f.kind == "time" and fig.by_value(f, said):
                kind = "time read whole"
            elif fig.by_value(f, said):
                kind = "same value, other format"
            else:
                inputs = [g for g in fig.inputs_of(f.sentence) if g.token != f.token
                          and (fig.by_value(g, said) or locate(g, facts, results))]
                if fig.worked_out(f, inputs):
                    kind = "worked out from its sentence"
            how[kind] += 1
            if src.get(sid) == BASEFILE:
                base[kind] += 1
    checkable = stats["dropped"] - stats["no workspace"]
    named = checkable - how["today's finding"] - how["not read as a figure"]
    print(json.dumps({"records": len(recs), "stats": stats, "checkable": checkable,
                      "how": how, "with a source": named,
                      "share": round(named / checkable, 3) if checkable else None,
                      "baseline": base,
                      "baseline with a source": sum(base.values()) - base["today's finding"]
                      - base["not read as a figure"],
                      "baseline checkable": sum(base.values())}, indent=1))


if __name__ == "__main__":
    main()
