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
#: listing]`, `[F12 for kube-system; ...]`. It looks cited to a reader, but no
#: check could read it and rendering left it in place, so it was posted as
#: written (#57). Rendering drops it, and the checks flag it.
NEAR_MARKER = re.compile(r"\[F\d+(?![\d\w])[^\[\]\n]*\]")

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


def malformed_markers(answer: str) -> list[str]:
    """The brackets in `answer` that start like a marker but are not one."""
    out: list[str] = []
    for m in NEAR_MARKER.finditer(answer):
        if not MARKER.fullmatch(m.group(0)) and m.group(0) not in out:
            out.append(m.group(0))
    return out


def _strip_malformed(answer: str) -> str:
    """`answer` without its malformed markers, each with the space before it."""
    return re.sub(r"[ \t]*" + NEAR_MARKER.pattern,
                  lambda m: m.group(0) if MARKER.fullmatch(m.group(0).lstrip(" \t")) else "",
                  answer)


def render(answer: str, facts: list[Fact]) -> Rendered:
    """Number the markers in `answer` against `facts`, and append the notes.

    A malformed marker is dropped like a marker that names no fact, so nothing
    is posted looking cited that no check could read."""
    malformed = malformed_markers(answer)
    answer = _strip_malformed(answer)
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
        return Rendered(prose, prose, [], unresolved, malformed)
    notes = "\n".join(f"[{n}] {f.statement} ({_source(f)})" for n, f in enumerate(cited, 1))
    return Rendered(f"{prose}\n\n*Evidence*\n{notes}", prose, cited, unresolved, malformed)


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
    cited = render(answer, facts).cited
    said = _SEPARATOR.sub("", " ".join(f"{f.statement} {f.scope}" for f in cited))
    out = []
    prose = MARKER.sub("", _strip_malformed(answer))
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
