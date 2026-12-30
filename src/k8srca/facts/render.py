"""The answer as a reader sees it (design 010 §5.2).

The agent writes plain sentences with markers that name facts, `[F7]`. Before
the answer goes out, the host numbers the markers in order of first use and
appends an Evidence block that prints each cited fact's statement and where it
came from. The model never writes the Evidence block, and readers never see an
id.

The checks of §5.2 run on the same parse: every marker resolves, the prose is
within the length limit, and every number in the prose is in a fact it cites.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .model import Fact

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
    #: Brackets that start like a marker but are not in its form (NEAR_MARKER).
    malformed: list[str] = field(default_factory=list)

    @property
    def words(self) -> int:
        return len(MARKER.sub("", self.prose).split())


def _source(f: Fact) -> str:
    if f.by == "agent":
        n = f.source.get("n")
        return "the agent's reading" + (f" of result {n}" if n is not None else "")
    return f.source.get("tool") or "tool result"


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


def render(answer: str, facts: list[Fact]) -> Rendered:
    """Number the markers in `answer` against `facts`, and append the notes.

    Lists and short ranges are read first (`normalise`). A malformed marker
    is reported in `malformed` and left in the text as written (NEAR_MARKER
    says why); when one holds a claim, a line under the notes says it was not
    checked (NOT_CHECKED)."""
    answer = normalise(answer)
    malformed = malformed_markers(answer)
    unchecked = f"\n\n{NOT_CHECKED}" if bracket_claims(answer) else ""
    by_id = {f.id: f for f in facts}
    order: list[str] = []
    unresolved: list[str] = []

    def number(m: re.Match) -> str:
        notes = []
        for fid in (x.strip() for x in m.group(2).split(",")):
            if fid not in by_id:
                if fid not in unresolved:
                    unresolved.append(fid)
                continue
            if fid not in order:
                order.append(fid)
            notes.append(f"[{order.index(fid) + 1}]")
        # A marker that names no fact goes with the space before it: "27 [F1]."
        # is posted "27.", not "27 .".
        return m.group(1) + "".join(notes) if notes else ""

    prose = re.sub(r"([ \t]*)" + MARKER.pattern, number, answer).rstrip()
    cited = [by_id[fid] for fid in order]
    if not cited:
        return Rendered(prose + unchecked, prose, [], unresolved, malformed)
    notes = "\n".join(f"[{n}] {f.statement} ({_source(f)})" for n, f in enumerate(cited, 1))
    return Rendered(f"{prose}\n\n*Evidence*\n{notes}{unchecked}", prose, cited, unresolved,
                    malformed)


def render_workspace(answer: str, workspace) -> str:
    """The answer as posted, from the session's own facts log; unchanged when
    the workspace is not on this host.

    A workspace that is here but holds no facts is rendered all the same, so a
    marker naming no fact is dropped rather than posted looking cited (#49).
    """
    from pathlib import Path

    from .log import FactLog

    # No workspace here is not a log of nothing: leave the markers for a reader to see.
    if not Path(workspace).is_dir():
        return answer
    try:
        facts = FactLog(workspace).facts
    except OSError:
        return answer
    return render(answer, facts).text


def uncited_numbers(answer: str, facts: list[Fact]) -> list[str]:
    """Numbers in the prose that no fact the answer cites states.

    Checked against the facts the whole answer cites, not the sentence: "300Mi"
    passes where any cited fact says 300Mi. A number in a next step, such as a
    limit to try, is advice and not a claim, so lines under a next-steps heading
    are not checked.
    """
    answer = normalise(answer)
    cited = render(answer, facts).cited
    said = _SEPARATOR.sub("", " ".join(f"{f.statement} {f.scope}" for f in cited))
    out = []
    prose = MARKER.sub("", answer)
    for line in _claims(prose):
        for m in _NUMBER.finditer(line):
            token = m.group(0)
            if len(m.group(1)) == 1 and not m.group(2):
                continue
            figure = m.group(1).replace(",", "")
            if not re.search(rf"(?<![\d.]){re.escape(figure)}(?![\d])", said):
                if token not in out:
                    out.append(token)
    return out


def _claims(prose: str) -> list[str]:
    """The lines that state findings: everything before a next-steps heading."""
    out = []
    for line in prose.splitlines():
        if re.match(r"\W*next steps?\b", line.strip(), re.IGNORECASE):
            break
        out.append(line)
    return out
