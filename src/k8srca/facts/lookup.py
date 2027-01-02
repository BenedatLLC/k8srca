"""Where a flagged figure is, for the revision turn (design 017 §3.4).

When the figures check flags a figure, the host looks for its source before
writing the finding, and names what it finds: a fact the answer did not cite,
or a line of a result the agent could quote. The findings go to the agent, so
they use its numbering (F14, result 12); only what the reader sees changes.

Two rules keep the lookup from pointing at the wrong line (017 §1's hand check):
among the lines holding the figure, the one sharing most words with the
figure's sentence is offered; and a figure with a unit is never looked up by
its number alone. A figure of one or two digits with no unit is looked up in
facts only: in results it matches too much.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from . import figures as fig
from .model import Fact
from .results import Result

QUOTE_MAX = 200
QUOTE_MIN = 4
_WORD = re.compile(r"[A-Za-z][A-Za-z_/\-]{2,}")


@dataclass
class Found:
    figure: str
    #: "fact" or "result".
    kind: str
    #: A fact id, or a result number.
    where: str | int
    #: For a result, the span of its line to quote.
    quote: str = ""

    def finding(self) -> str:
        if self.kind == "fact":
            return f"{self.figure} is stated by {self.where}: cite it."
        return (f"{self.figure} is in result {self.where}: quote the line, as "
                f"[R{self.where}: \"{self.quote}\"].")


def words(text: str) -> set[str]:
    return {w.lower() for w in _WORD.findall(text)}


def _bound(token: str, text: str) -> re.Match | None:
    return re.search(rf"(?<![\w.]){re.escape(token)}(?![\w])", text)


def _in_text(f: fig.Figure, text: str) -> re.Match | None:
    """Where the figure is written in a text: as written, or its number when it
    has no unit (a plural such as `500s` is looked up as 500)."""
    plain = fig._SEP.sub("", text)
    if (m := _bound(f.token, text)) or (m := _bound(f.token.replace(",", ""), plain)):
        return m
    if f.kind == "number" and (not f.unit or (f.unit == "s" and len(f.number) >= 3)):
        return _bound(f.number, plain)
    return None


def _passes(f: fig.Figure, text: str) -> bool:
    """The text states the figure: as written, or (rules 1 and 2) the same time
    or value in another format; never a unit figure by its number alone."""
    if _in_text(f, text) is not None:
        return True
    if f.kind == "number" and not f.unit:
        return False
    if f.kind == "number" and not re.search(r"d", text):
        return False
    return fig.by_value(f, fig.Said.of([text])) is not None


def span(line: str, f: fig.Figure, shared: set[str]) -> str | None:
    """The shortest span of `line` covering the figure and the words it shares
    with its sentence, at most QUOTE_MAX characters, cut at word boundaries and
    never holding `"]`, which would end the marker."""
    m = _in_text(f, line)
    if m is None:
        m = next((x for x in fig.figures(line) if fig.by_value(f, fig.Said.of([x.token]))), None)
        if m is None:
            return None
        start0, end0 = m.start, m.end
    else:
        start0, end0 = m.span()
    pos = [(start0, end0)]
    low = line.lower()
    for w in shared:
        i = low.find(w)
        if i >= 0:
            pos.append((i, i + len(w)))
    while True:
        a, b = min(p[0] for p in pos), max(p[1] for p in pos)
        if b - a <= QUOTE_MAX or len(pos) == 1:
            break
        centre = (start0 + end0) / 2
        pos.remove(max(pos[1:], key=lambda p: abs((p[0] + p[1]) / 2 - centre)))
    a, b = min(p[0] for p in pos), max(p[1] for p in pos)
    if b - a > QUOTE_MAX:
        half = (QUOTE_MAX - (end0 - start0)) // 2
        a, b = max(0, start0 - half), min(len(line), end0 + half)
    # out to word boundaries, while the span stays within the limit
    while a > 0 and not line[a - 1].isspace() and b - a < QUOTE_MAX:
        a -= 1
    while b < len(line) and not line[b].isspace() and b - a < QUOTE_MAX:
        b += 1
    q = line[a:b].strip()
    if '"]' in q:
        q = q[:q.index('"]')].strip()
    if len(q) < QUOTE_MIN:
        q = line[:QUOTE_MAX].strip()
    return q if QUOTE_MIN <= len(q) <= QUOTE_MAX and '"]' not in q else None


def locate(f: fig.Figure, facts: list[Fact], results: dict[int, Result]) -> Found | None:
    """A fact that states the figure, else a result line to quote, else None."""
    for fact in facts:
        if fact.id and _passes(f, f"{fact.statement} {fact.scope}"):
            return Found(f.token, "fact", fact.id)
    if f.short():
        return None
    sent = words(f.sentence)
    best = None
    for n in sorted(results):
        for line in results[n].lines():
            if not _passes(f, line):
                continue
            score = len(sent & words(line))
            if best is None or score > best[0]:
                best = (score, n, line)
    if best is None:
        return None
    _, n, line = best
    q = span(line, f, sent & words(line))
    return Found(f.token, "result", n, q) if q else None
