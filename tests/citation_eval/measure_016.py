"""Design 016, plan step 1 (#79): the marker forms and the word check on saved answers.

No model, offline. Counts, over every saved answer whose session workspace is
present:
  - how many answers the marker normalising changes, and the off-form markers
    before and after it (design 016 §3.2);
  - how many answers and sentences the word check flags (§3.3);
  - how many finding sentences ("Why" and "Ruled out") carry no marker;
and draws the three samples plan 016 fixes before the count ("Fixed before
step 1"), with a recorded seed, for labelling by hand:
  - flags: every flag if there are 60 or fewer, otherwise 60 at random;
  - passes: 40 sentences holding a listed word that the check passes;
  - case 3: 80 finding sentences, 40 with markers and 40 without.

    uv run python tests/citation_eval/measure_016.py \\
        --runs <dir> [--runs <dir> ...] --workspaces <dir> [--workspaces <dir> ...] \\
        [--e2e replies.json] --out <dir>

`--runs` is searched for scenario run files (`*.jsonl`), skipping the regrade,
rescore and checklist files made from them; `--workspaces` for `sesn_*` session
workspaces. `--e2e` is the end-to-end replies `--fetch-e2e` writes:

    uv run python tests/citation_eval/measure_016.py --fetch-e2e replies.json sesn_... sesn_...

which reads each session's events through the API (no model call) and keeps the
last message of each turn the session ended, revision turns included.
"""

from __future__ import annotations

import argparse
import json
import random
import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from k8srca.facts.log import FactLog
from k8srca.facts.model import Fact
from k8srca.facts.render import MARKER, bracket_claims, malformed_markers, normalise
from words_016 import sentences, unbacked, words_in  # beside this script

SEED = 16
FLAGS, PASSES, CASE3 = 60, 40, 40
#: Files made from a run file, which hold the same answers again.
_DERIVED = re.compile(r"regrade|rescore|checklist|details", re.IGNORECASE)
#: A finding section's heading, as the answer format writes it (010 §5.1).
_FINDING = re.compile(r"^\W*(why|ruled out)\b", re.IGNORECASE)
_HEADING = re.compile(r"^\W*\*\*[^*]+:\*\*")


@dataclass
class Answer:
    source: str
    session: str
    kind: str
    text: str
    facts: list[Fact] = field(default_factory=list)


def run_files(dirs: list[Path]) -> list[Path]:
    return sorted(p for d in dirs for p in d.rglob("*.jsonl") if not _DERIVED.search(p.name))


def workspaces(dirs: list[Path]) -> dict[str, Path]:
    return {p.name: p for d in dirs for p in d.rglob("sesn_*") if p.is_dir()
            and (p / "evidence").is_dir()}


def from_runs(files: list[Path], ws: dict[str, Path]) -> tuple[list[Answer], Counter]:
    out, skipped = [], Counter()
    for f in files:
        for line in f.read_text().splitlines():
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if not isinstance(r, dict):  # a file of other records, a list of grades
                skipped["not a run record"] += 1
                continue
            sid = r.get("session_id")
            texts = [("first", r.get("first_answer")), ("final", r.get("raw_answer"))]
            texts = [(k, t) for k, t in texts if t]
            if len(texts) == 2 and texts[0][1] == texts[1][1]:
                texts = texts[1:]
            if not sid or sid not in ws:
                skipped["no workspace"] += len(texts)
                continue
            facts = FactLog(ws[sid]).facts
            out += [Answer(f.name, sid, k, t, facts) for k, t in texts]
    return out, skipped


def from_e2e(path: Path, ws: dict[str, Path]) -> tuple[list[Answer], Counter]:
    out, skipped = [], Counter()
    for s in json.loads(path.read_text()):
        if s["session"] not in ws:
            skipped["no workspace"] += len(s["answers"])
            continue
        facts = FactLog(ws[s["session"]]).facts
        out += [Answer("e2e", s["session"], f"turn-{i}", t, facts)
                for i, t in enumerate(s["answers"], 1)]
    return out, skipped


def finding_sentences(text: str) -> list[str]:
    """The sentences under the "Why" and "Ruled out" headings."""
    out, inside = [], False
    for line in text.splitlines():
        if _HEADING.match(line) or re.match(r"^\W*next steps?\b", line.strip(), re.I):
            inside = bool(_FINDING.match(line))
        if inside:
            body = _HEADING.sub("", line).strip()
            out += [s for s in sentences(body)]
    return out


def cited_statements(sentence: str, facts: list[Fact]) -> list[str]:
    by_id = {f.id: f for f in facts}
    ids = [i.strip() for m in MARKER.finditer(sentence) for i in m.group(1).split(",")]
    return [f"[{i}] {by_id[i].statement}" + (f" ({by_id[i].scope})" if by_id[i].scope else "")
            + (" [by agent]" if by_id[i].by == "agent" else "")
            if i in by_id else f"[{i}] (no such fact)" for i in ids]


def measure(answers: list[Answer]) -> tuple[dict, dict]:
    c = Counter()
    flags, passes, marked, unmarked = [], [], [], []
    for a in answers:
        c["answers"] += 1
        c["answers with facts"] += bool(a.facts)
        before, after = malformed_markers(a.text), malformed_markers(normalise(a.text))
        c["answers with off-form markers, before"] += bool(before)
        c["answers with off-form markers, after"] += bool(after)
        c["off-form markers, before"] += len(before)
        c["off-form markers, after"] += len(after)
        c["answers the normalising changes"] += normalise(a.text) != a.text
        c["answers with a claim in brackets"] += bool(bracket_claims(normalise(a.text)))
        for s in finding_sentences(normalise(a.text)):
            c["finding sentences"] += 1
            has = bool(MARKER.search(s))
            c["finding sentences with no marker"] += not has
            (marked if has else unmarked).append(
                {"answer": f"{a.session}/{a.kind}", "sentence": s,
                 "cited": cited_statements(s, a.facts)})
        if not a.facts:
            continue
        found = unbacked(a.text, a.facts)
        c["answers the word check flags"] += bool(found)
        c["word flags"] += len(found)
        for f in found:
            c[f"word flags, {f.group}"] += 1
            c[f"word flags: {f.word}"] += 1
            flags.append({"answer": f"{a.session}/{a.kind}", "word": f.word, "group": f.group,
                          "sentence": f.sentence, "cited": cited_statements(f.sentence, a.facts)})
        bad = {f.sentence for f in found}
        for s in sentences(a.text):
            if s not in bad and words_in(s):
                passes.append({"answer": f"{a.session}/{a.kind}",
                               "words": [w for w, _ in words_in(s)], "sentence": s,
                               "cited": cited_statements(s, a.facts)})
    c["sentences the word check flags"] = len({(x["answer"], x["sentence"]) for x in flags})
    rng = random.Random(SEED)
    samples = {
        "seed": SEED,
        "flags": flags if len(flags) <= FLAGS else rng.sample(flags, FLAGS),
        "passes": rng.sample(passes, min(PASSES, len(passes))),
        "case3_marked": rng.sample(marked, min(CASE3, len(marked))),
        "case3_unmarked": rng.sample(unmarked, min(CASE3, len(unmarked))),
        "population": {"flags": len(flags), "passes": len(passes),
                       "finding sentences with markers": len(marked),
                       "finding sentences with no marker": len(unmarked)},
    }
    return dict(c), samples


def markdown(samples: dict) -> str:
    out = [f"# Plan 016 step 1 samples (seed {samples['seed']})", ""]
    for name, rows in (("Flags", samples["flags"]), ("Passes", samples["passes"]),
                       ("Case 3, with markers", samples["case3_marked"]),
                       ("Case 3, no marker", samples["case3_unmarked"])):
        out += [f"## {name} ({len(rows)})", ""]
        for i, r in enumerate(rows, 1):
            w = f" **{r['word']}** ({r['group']})" if "word" in r else (
                f" words: {', '.join(r['words'])}" if "words" in r else "")
            out += [f"{i}. `{r['answer']}`{w}", f"   > {r['sentence']}"]
            out += [f"   - {s}" for s in r["cited"]] or ["   - (cites nothing)"]
            out.append("")
    return "\n".join(out)


def fetch_e2e(out: Path, sessions: list[str]) -> None:
    import anthropic

    from k8srca.session import _text
    from k8srca.settings import load_dotenv

    load_dotenv()
    client = anthropic.Anthropic()
    rows = []
    for sid in sessions:
        answers, last = [], None
        for e in client.beta.sessions.events.list(session_id=sid):
            t = getattr(e, "type", "")
            if getattr(e, "session_thread_id", None):
                continue  # a delegated thread's own messages
            if t == "agent.message" and (text := _text(e)):
                last = text
            elif t == "session.status_idle":
                reason = getattr(getattr(e, "stop_reason", None), "type", None)
                if reason != "requires_action" and last:
                    answers.append(last)
                    last = None
        rows.append({"session": sid, "answers": answers})
    out.write_text(json.dumps(rows, indent=1))
    print(f"{sum(len(r['answers']) for r in rows)} replies from {len(rows)} sessions -> {out}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=Path, action="append", default=[])
    ap.add_argument("--workspaces", type=Path, action="append", default=[])
    ap.add_argument("--e2e", type=Path)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--fetch-e2e", nargs="+", metavar=("FILE", "SESSION"))
    a = ap.parse_args()
    if a.fetch_e2e:
        fetch_e2e(Path(a.fetch_e2e[0]), a.fetch_e2e[1:])
        return 0
    ws = workspaces(a.workspaces)
    files = run_files(a.runs)
    scen, skipped = from_runs(files, ws)
    e2e, skipped_e2e = from_e2e(a.e2e, ws) if a.e2e else ([], Counter())
    # A scenario run's session is in its run file: count its answers there only.
    in_runs = {x.session for x in scen}
    e2e = [x for x in e2e if x.session not in in_runs]
    report = {"run files": len(files), "workspaces": len(ws),
              "skipped": dict(skipped + skipped_e2e)}
    for name, answers in (("scenario", scen), ("e2e", e2e)):
        report[name], _ = measure(answers)
        report[f"{name} sessions"] = len({x.session for x in answers})
    # The samples are drawn once, over both sets of answers, as the plan fixes.
    report["all"], samples = measure(scen + e2e)
    if a.out:
        a.out.mkdir(parents=True, exist_ok=True)
        (a.out / "samples.json").write_text(json.dumps(samples, indent=1))
        (a.out / "samples.md").write_text(markdown(samples))
    print(json.dumps(report, indent=1))
    if a.out:
        (a.out / "report.json").write_text(json.dumps(report, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
