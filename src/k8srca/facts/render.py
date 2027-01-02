"""The answer as a reader sees it (design 010 §5.2).

The agent writes plain sentences with markers that name facts, `[F7]`. Before
the answer goes out, the host numbers the markers in order of first use and
appends an Evidence block that prints each cited fact's statement and where it
came from. The model never writes the Evidence block, and readers never see an
id.

The checks of §5.2 run on the same parse: every marker resolves, the prose is
within the length limit, and every number in the prose is in a fact it cites.

Design 017 adds two markers. A quote, `[R12: "dial tcp kafka:9999: ..."]`,
names a tool result and quotes it; the host checks the quote word for word
against the saved result and prints it as a note. A working, `[= F6 - F14]`,
shows the arithmetic behind the figure before it; the host evaluates it from
the facts and quotes it names. Each note ends with where its evidence came
from in words a reader can check (`sources.describe`), not the agent's own
numbering.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from . import figures as fig
from .model import Fact
from .results import Result, squash
from .sources import describe

#: `[F7]`, and `[F7, F9]` or `[F7][F9]` for several.
MARKER = re.compile(r"\[(F\d+(?:\s*,\s*F\d+)*)\]")

#: A bracket that starts like a marker but is not one: `[F1: the investigator's
#: listing]`, `[F12 for kube-system; ...]`, a range `[F5-F14]`. It looks cited to
#: a reader, but no check read it (#57). The checks flag it, so the revision turn
#: asks for it rewritten. Rendering leaves it as written: it can hold the agent's
#: own claims ("[F21 shows its last restart was 12 days ago]") or citations meant
#: as real ones (`[F17/F23]`), and dropping it deleted both.
NEAR_MARKER = re.compile(r"\[F\d+(?![\d\w])[^\[\]\n]*\]")

#: A list or range of markers the agent writes for several facts (design 016
#: §3.2): `[F17/F23]`, `[F5-F14]`, `[F28–F34]`, `[F1,F7-F9]`. Only ids,
#: separators and range dashes: a bracket with any other word in it is a claim,
#: not a citation, and is never rewritten.
_DASH = "-\u2010\u2011\u2012\u2013"  # a hyphen, a non-breaking one, a figure or an en dash
_ITEM = rf"F\d+(?:\s*[{_DASH}]\s*F?\d+)?"
ID_LIST = re.compile(rf"\[\s*({_ITEM}(?:\s*[,/]\s*{_ITEM})*)\s*\]")

#: A quote from a tool result (017 §3.1): `[R12: "..."]`. It ends at the first
#: `"]`; a `"` before that is part of the quote, with no escaping.
QUOTE = re.compile(r'\[R(\d+):\s*"([^\n]*?)"\]')
#: A bracket that starts like a quote marker but is not one: `[R12]`, a result
#: cited with no quote, or `[R12: dial tcp ...]` without quote marks.
NEAR_QUOTE = re.compile(r"\[R\d+(?![\d\w])[^\[\]\n]*\]")
#: A working (017 §3.5, choice e): `[= F6 - F14]`, evaluated by the host.
WORKING = re.compile(r"\[=\s*([^\[\]\n]+?)\s*\]")
#: Quote length, after whitespace is made single (plan 017, "Fixed before step 1").
QUOTE_MIN, QUOTE_MAX = 4, 200

#: The most ids a range may name and still be read as a citation (design 016
#: §3.2; plan 016, "Fixed before step 1"): the longest range read as a real
#: citation in #57's pass of the saved answers, `[F5-F14]`. A longer one, such
#: as `[F23-F74]`, names facts the agent did not all mean, and would print a
#: note for each; it stays off-form and is flagged.
RANGE_LIMIT = 10

#: The line under the notes when a claim written inside brackets survives the
#: revision turn (design 016 §3.2). No note is printed for the facts it names:
#: the revised reply is not checked again, so a note beside it would present it
#: as cited when nothing has compared it with them.
NOT_CHECKED = ("*Not checked:* a claim above is written inside brackets, and no check has "
               "compared it with the facts it names.")

#: The answer's prose limit, Evidence block excluded (010 §5.1).
MAX_WORDS = 300

#: Numbers worth checking: digits, with a decimal part or a unit glued on
#: (`300Mi`, `9m49s`, `97%`, `3d20h`). A bare one-digit number is left out, as
#: are list numbering and headings: "two to four facts" is prose, not a claim.
#: Thousands separators belong to the number: "10,000" is one figure, not 10
#: and 000 (issue #13).
_NUMBER = re.compile(r"(?<![\w.\-/])(\d{1,3}(?:,\d{3})+(?!\d)(?:\.\d+)?|\d+(?:\.\d+)?)([A-Za-z%]*)")
#: A comma between a digit and a group of three: dropped on both sides, so
#: "10,000" in the prose matches "10000" in a fact, and the reverse.
_SEPARATOR = re.compile(r"(?<=\d),(?=\d{3}(?!\d))")


def _ids(item: str) -> list[str] | None:
    """The ids one list item names: `F7`, or a range `F5-F14` up to RANGE_LIMIT
    ids; None for a range that is backwards or too long."""
    m = re.fullmatch(rf"F(\d+)(?:\s*[{_DASH}]\s*F?(\d+))?", item.strip())
    if m is None:
        return None
    if m.group(2) is None:
        return [f"F{m.group(1)}"]
    lo, hi = int(m.group(1)), int(m.group(2))
    if hi <= lo or hi - lo + 1 > RANGE_LIMIT:
        return None
    return [f"F{n}" for n in range(lo, hi + 1)]


def normalise(answer: str) -> str:
    """Lists and short ranges of markers rewritten in the marker form, so the
    checks and rendering read what the agent meant (design 016 §3.2):
    `[F17/F23]` becomes `[F17, F23]`, `[F5-F7]` becomes `[F5, F6, F7]`. A range
    past RANGE_LIMIT, and a bracket with words in it, are left as written."""

    def one(m: re.Match) -> str:
        if MARKER.fullmatch(m.group(0)):
            return m.group(0)  # already in the marker form: left exactly as written
        ids: list[str] = []
        for item in re.split(r"\s*[,/]\s*", m.group(1).strip()):
            named = _ids(item)
            if named is None:
                return m.group(0)
            ids += [i for i in named if i not in ids]
        return f"[{', '.join(ids)}]"

    return ID_LIST.sub(one, answer)


def bracket_claims(answer: str) -> list[str]:
    """The brackets that start like a marker and hold words besides ids: a claim
    written inside them (`[F21 shows its last restart was 12 days ago]`). A list
    or range that `normalise` could not read is not one."""
    return [b for b in malformed_markers(answer) if not ID_LIST.fullmatch(b)]


def malformed_markers(answer: str) -> list[str]:
    """The brackets in `answer` that start like a marker but are not one."""
    out: list[str] = []
    for m in NEAR_MARKER.finditer(answer):
        if not MARKER.fullmatch(m.group(0)) and m.group(0) not in out:
            out.append(m.group(0))
    return out


@dataclass
class Quote:
    """One quote marker, as checked."""
    marker: str
    n: int
    text: str
    #: Why it does not count, or None when it is in its result.
    problem: str | None = None


@dataclass
class Working:
    """One working marker and the figure before it, as evaluated."""
    marker: str
    expr: str
    #: The figure it works out: the last one before it in its sentence.
    figure: str | None = None
    values: list[float] = field(default_factory=list)
    #: "matches", "differs", or why it could not be evaluated.
    status: str = ""

    @property
    def evaluated(self) -> bool:
        return self.status in ("matches", "differs")


@dataclass
class Rendered:
    #: What is posted: numbered notes in the prose, the Evidence block below.
    text: str
    #: The prose with numbered notes, without the Evidence block.
    prose: str
    #: The facts cited, in note order.
    cited: list[Fact] = field(default_factory=list)
    #: Markers naming no fact in the log.
    unresolved: list[str] = field(default_factory=list)
    #: Brackets that start like a marker but are not in its form (NEAR_MARKER,
    #: NEAR_QUOTE).
    malformed: list[str] = field(default_factory=list)
    #: Every quote marker, checked; only those with no problem get a note.
    quotes: list[Quote] = field(default_factory=list)
    #: Every working marker, evaluated.
    workings: list[Working] = field(default_factory=list)

    @property
    def words(self) -> int:
        """The prose's words, the notes' numbers left out."""
        return len(re.sub(r"\[\d+\]", "", strip_markers(self.prose)).split())

    @property
    def good_quotes(self) -> list[Quote]:
        return [q for q in self.quotes if q.problem is None]


def strip_markers(text: str) -> str:
    """The prose without fact, quote or working markers: quotes do not count
    toward the length, as markers do not (017 §3.1)."""
    return WORKING.sub("", QUOTE.sub("", MARKER.sub("", text)))


def _result_words(r: Result | None, n: int | None) -> str | None:
    return describe(r.tool, r.arguments, r.at) if r is not None else None


def _source(f: Fact, results: dict[int, Result] | None = None) -> str:
    """Where a fact came from, in words a reader can check (017 §3.2)."""
    results = results or {}
    n = f.source.get("n")
    r = results.get(n) if isinstance(n, int) else None
    if f.by == "agent":
        words = _result_words(r, n)
        return "the agent's reading of " + (words or "a tool result")
    tool = f.source.get("tool") or (r.tool if r else None)
    if not tool:
        return "tool result"
    args = f.source.get("args")
    if args is None and r is not None:
        args = r.arguments
    if args is None:
        return re.sub(r"^k8s_", "", tool)
    return describe(tool, args, f.source.get("at") or (r.at if r else None))


def _readable(quote: str, r: Result) -> str:
    """A quote as a reader should see it: one the agent took from JSON text with
    its escapes (`\\"POST ...\\"`) is printed without them, when the result holds
    that form too (a JSON result's string values)."""
    if "\\" not in quote:
        return quote
    try:
        plain = json.loads(f'"{quote}"')
    except ValueError:
        return quote
    return plain if isinstance(plain, str) and r.contains(plain) else quote


def check_quote(n: int, text: str, results: dict[int, Result]) -> str | None:
    """Why a quote does not count, or None when it is in the result it names."""
    q = squash(text)
    if n not in results:
        return f"names no result {n}"
    if len(q) < QUOTE_MIN:
        return f"is {len(q)} characters; a quote is {QUOTE_MIN} to {QUOTE_MAX}"
    if len(q) > QUOTE_MAX:
        return f"is {len(q)} characters; a quote is {QUOTE_MIN} to {QUOTE_MAX}"
    if not results[n].contains(q):
        return f"is not in result {n} as written"
    return None


def malformed_quotes(answer: str) -> list[str]:
    """Brackets that start like a quote marker but are not one."""
    rest = QUOTE.sub("", answer)
    out: list[str] = []
    for m in NEAR_QUOTE.finditer(rest):
        if m.group(0) not in out:
            out.append(m.group(0))
    return out


def _quoted_by_result(quotes: list[Quote]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for q in quotes:
        if q.problem is None:
            out.setdefault(f"R{q.n}", []).append(q.text)
    return out


def _workings(answer: str, facts: list[Fact], quotes: list[Quote]) -> list[Working]:
    """Every working marker, evaluated against the facts and quotes it names."""
    by_id = {f.id: f for f in facts}
    quoted = _quoted_by_result(quotes)
    out = []
    for line in answer.splitlines():
        for m in WORKING.finditer(line):
            w = Working(m.group(0), m.group(1))
            before = strip_markers(line[:m.start()])
            sent = fig.sentences(before)[-1][1] if before.strip() else ""
            found = fig.figures(sent)
            target = found[-1] if found else None
            w.figure = target.token if target else None
            try:
                tokens = fig.parse_working(w.expr)
                operands = {}
                for kind, t in tokens:
                    if kind != "id":
                        continue
                    if t.startswith("F"):
                        if t not in by_id:
                            raise fig.WorkingError(f"{t} names no fact")
                        f = by_id[t]
                        operands[t] = fig.operand_values(f"{f.statement} {f.scope}")
                    else:
                        if t not in quoted:
                            raise fig.WorkingError(f"{t} is not quoted in the answer")
                        operands[t] = fig.operand_values(" ".join(quoted[t]))
                if target is None:
                    raise fig.WorkingError("no figure before it in its sentence")
                w.values = fig.evaluate(tokens, operands)
                if not w.values:
                    raise fig.WorkingError("it gives no value")
                w.status = "matches" if fig.matches_working(target, w.values) else "differs"
            except fig.WorkingError as exc:
                w.status = str(exc)
            out.append(w)
    return out


def render(answer: str, facts: list[Fact], results: dict[int, Result] | None = None) -> Rendered:
    """Number the markers in `answer` against `facts` and `results`, and append
    the notes.

    Lists and short ranges are read first (`normalise`). A malformed marker is
    reported in `malformed` and left in the text as written (NEAR_MARKER says
    why); when one holds a claim, a line under the notes says it was not checked
    (NOT_CHECKED). A quote that is not in its result, and a working the host
    cannot evaluate, are dropped, as a marker naming no fact is: posted, they
    would look checked."""
    results = results or {}
    answer = normalise(answer)
    malformed = malformed_markers(answer) + malformed_quotes(answer)
    unchecked = f"\n\n{NOT_CHECKED}" if bracket_claims(answer) else ""
    by_id = {f.id: f for f in facts}
    quotes = [Quote(m.group(0), int(m.group(1)), squash(m.group(2)),
                    check_quote(int(m.group(1)), m.group(2), results))
              for m in QUOTE.finditer(answer)]
    workings = _workings(answer, facts, quotes)
    ok_working = {w.marker for w in workings if w.status == "matches"}
    #: Note keys in order of first use: a fact id, ("R", n, quote) or ("=", marker).
    order: list = []
    unresolved: list[str] = []

    def note(key) -> str:
        if key not in order:
            order.append(key)
        return f"[{order.index(key) + 1}]"

    def number(m: re.Match) -> str:
        space, body = m.group(1), m.group(2)
        notes = []
        if body.startswith("[F"):
            for fid in (x.strip() for x in body[1:-1].split(",")):
                if fid not in by_id:
                    if fid not in unresolved:
                        unresolved.append(fid)
                    continue
                notes.append(note(fid))
        elif body.startswith("[R"):
            q = QUOTE.fullmatch(body)
            n, text = int(q.group(1)), squash(q.group(2))
            if check_quote(n, q.group(2), results) is None:
                notes.append(note(("R", n, text)))
        elif body in ok_working:
            for t in re.findall(r"F\d+", body):
                if t in by_id:
                    note(t)
            notes.append(note(("=", body)))
        # A marker that names nothing goes with the space before it: "27 [F1]."
        # is posted "27.", not "27 .".
        return space + "".join(notes) if notes else ""

    pattern = rf"([ \t]*)({MARKER.pattern}|{QUOTE.pattern}|{WORKING.pattern})"
    prose = re.sub(pattern, number, answer).rstrip()
    cited = [by_id[k] for k in order if isinstance(k, str)]
    if not order:
        return Rendered(prose + unchecked, prose, [], unresolved, malformed, quotes, workings)

    def line(i: int, key) -> str:
        if isinstance(key, str):
            f = by_id[key]
            return f"[{i}] {f.statement} ({_source(f, results)})"
        if key[0] == "R":
            r = results[key[1]]
            return f'[{i}] "{_readable(key[2], r)}" ({describe(r.tool, r.arguments, r.at)})'
        body = WORKING.fullmatch(key[1]).group(1)
        shown = re.sub(r"F\d+", lambda m: f"[{order.index(m.group(0)) + 1}]"
                       if m.group(0) in order else m.group(0), body)
        return f"[{i}] worked out as {shown}"

    notes = "\n".join(line(i, k) for i, k in enumerate(order, 1))
    return Rendered(f"{prose}\n\n*Evidence*\n{notes}{unchecked}", prose, cited, unresolved,
                    malformed, quotes, workings)


def render_workspace(answer: str, workspace) -> str:
    """The answer as posted, from the session's own facts log and saved results;
    unchanged when the workspace is not on this host.

    A workspace that is here but holds no facts is rendered all the same, so a
    marker naming no fact is dropped rather than posted looking cited (#49).
    """
    from pathlib import Path

    from .log import FactLog
    from .results import load

    # No workspace here is not a log of nothing: leave the markers for a reader to see.
    if not Path(workspace).is_dir():
        return answer
    try:
        facts = FactLog(workspace).facts
        results = load(workspace)
    except OSError:
        return answer
    return render(answer, facts, results).text


def check_figures(answer: str, facts: list[Fact],
                  results: dict[int, Result] | None = None) -> list[fig.Figure]:
    """Every figure in the claims, each marked with how it passed (design 017 §3.3).

    Checked against the facts and quotes the whole answer cites, not the
    sentence: "300Mi" passes where any cited fact says 300Mi. A number in a
    next step, such as a limit to try, is advice and not a claim, so lines
    under a next-steps heading are not checked."""
    answer = normalise(answer)
    r = render(answer, facts, results)
    texts = [f"{f.statement} {f.scope}" for f in r.cited] + [q.text for q in r.good_quotes]
    said = fig.Said.of(texts)
    working = {w.marker: w for w in r.workings if w.status == "matches"}
    out: list[fig.Figure] = []
    for line in _claims(answer):
        # A working vouches for the figure before it in its sentence: its index
        # among the line's figures.
        vouched: set[int] = set()
        for m in WORKING.finditer(line):
            if m.group(0) in working:
                before = strip_markers(line[:m.start()])
                sent_start = fig.sentences(before)[-1][0] if before.strip() else 0
                if fig.figures(before[sent_start:]):
                    vouched.add(len(fig.figures(before)) - 1)
        found = fig.figures(strip_markers(line))
        for f in found:
            f.passed = fig.direct(f, said)
        for f in found:
            if f.passed is None:
                inputs = [g for g in fig.inputs_of(f.sentence)
                          if g.token != f.token and fig.direct(g, said)]
                if fig.worked_out(f, inputs):
                    f.passed = "worked out"
        for i in vouched:
            if i < len(found) and found[i].passed is None:
                found[i].passed = "working"
        out += found
    return out


def uncited_numbers(answer: str, facts: list[Fact],
                    results: dict[int, Result] | None = None) -> list[str]:
    """Figures in the prose that no fact or quote the answer cites states, and no
    rule of 017 §3.3 accounts for, as written."""
    out: list[str] = []
    for f in check_figures(answer, facts, results):
        if f.passed is None and f.token not in out:
            out.append(f.token)
    return out


def _claims(prose: str) -> list[str]:
    """The lines that state findings: everything before a next-steps heading."""
    out = []
    for line in prose.splitlines():
        if re.match(r"\W*next steps?\b", line.strip(), re.IGNORECASE):
            break
        out.append(line)
    return out
