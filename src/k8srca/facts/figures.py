"""The figures check: every figure in the prose has a source (design 010 §5.2, 017 §3.3).

A figure passes when a fact or quote the answer cites states it. Design 017 adds
three rules, each general to every tool and none interpreting what a result means:

1. **A timestamp, date or duration is one figure.** `23:13:57` matches
   `2026-10-31T23:13:57.893Z`; a duration such as `3d20h` matches the same length to
   its smallest unit.
2. **The same value in another unit or format.** Kubernetes quantities, ISO 8601
   durations, milliseconds and seconds are read as values; a figure with a unit
   passes when it equals one, rounded to its own precision; within 5% after
   "~", "about", "roughly" or "nearly"; at least the value when it ends in "+".
3. **A figure worked out in its own sentence,** from inputs in the sentence that
   pass themselves: a share, a ratio, a span between two times, a sum, a
   difference or a product, compared as in rule 2.

The values fixed here are plan 017's "Fixed before step 1"; changing one is the
instrument moving.
"""

from __future__ import annotations

import itertools
import re
from dataclasses import dataclass, field

#: Thousands separators belong to the number (#13).
_SEP = re.compile(r"(?<=\d),(?=\d{3}(?!\d))")

# -- times, dates and durations read whole (rule 1) ---------------------------------

_DATE = r"\d{4}-\d{2}-\d{2}"
_CLOCK = r"\d{1,2}:\d{2}(?::\d{2}(?:\.\d+)?)?"
_ZONE = r"(?:Z|[+-]\d{2}:?\d{2})?"
_PART = r"\d+(?:\.\d+)?(?:ms|d|h|m|s)"
#: One time figure in prose: a date with an optional time, a clock time, an ISO
#: 8601 duration, or a duration of two or more parts (`3d20h`, `9m49s`).
TIME = re.compile(
    rf"(?<![\w.:/-])(?:{_DATE}(?:[T ]{_CLOCK}{_ZONE})?|{_CLOCK}{_ZONE}"
    rf"|P(?:\d+D)?T(?:\d+H)?(?:\d+M)?(?:[\d.]+S)?|P\d+D|(?:{_PART}){{2,}})(?![\w:])")

#: Numbers worth checking: digits, with a decimal part or a unit glued on. A
#: bare one-digit number is prose, not a claim.
NUMBER = re.compile(r"(?<![\w.\-/])(\d{1,3}(?:,\d{3})+(?!\d)(?:\.\d+)?|\d+(?:\.\d+)?)([A-Za-z%]*)")

#: Words before a figure that make it approximate, and its tolerance.
_APPROX = re.compile(r"(?:~|\babout|\broughly|\bnearly)\s*$", re.IGNORECASE)
APPROX_TOLERANCE = 0.05

_ISO_DUR = re.compile(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:([\d.]+)S)?)?")
_PARTS = re.compile(r"(\d+(?:\.\d+)?)(ms|d|h|m|s)")
_SECS = {"ms": 1e-3, "s": 1, "m": 60, "h": 3600, "d": 86400}


def iso_seconds(s: str) -> float | None:
    m = _ISO_DUR.fullmatch(s)
    if not m or s in ("P", "PT") or not any(m.groups()):
        return None
    d, h, mi, se = m.groups()
    return int(d or 0) * 86400 + int(h or 0) * 3600 + int(mi or 0) * 60 + float(se or 0)


def duration_seconds(s: str) -> tuple[float, float] | None:
    """A duration figure's length in seconds and its smallest unit's."""
    if s.startswith("P"):
        v = iso_seconds(s)
        if v is None:
            return None
        small = 1 if "S" in s else 60 if s.endswith("M") else 3600 if s.endswith("H") else 86400
        return v, small
    parts = _PARTS.findall(s)
    if not parts or "".join(a + b for a, b in parts) != s:
        return None
    return sum(float(a) * _SECS[b] for a, b in parts), min(_SECS[b] for _, b in parts)


def _clock_key(c: str) -> tuple[str, str | None]:
    """`7:05:09.5` -> ("07:05", "07:05:09")."""
    p = c.split(":")
    hm = f"{int(p[0]):02d}:{p[1]}"
    return hm, (f"{hm}:{p[2][:2]}" if len(p) > 2 else None)


# -- quantities (rule 2) ---------------------------------------------------------------

#: A unit, to its kind and its scale in the kind's base (bytes, seconds, cores,
#: percent). `m` is minutes or millicores: both are tried.
UNITS: dict[str, list[tuple[str, float]]] = {}
for _u, _s in {"Ki": 1024, "Mi": 1024**2, "Gi": 1024**3, "Ti": 1024**4,
               "KiB": 1024, "MiB": 1024**2, "GiB": 1024**3, "TiB": 1024**4,
               "k": 1e3, "K": 1e3, "M": 1e6, "G": 1e9, "T": 1e12,
               "KB": 1e3, "kB": 1e3, "MB": 1e6, "GB": 1e9, "TB": 1e12, "B": 1,
               "byte": 1, "bytes": 1}.items():
    UNITS[_u] = [("bytes", _s)]
for _u, _s in {"ms": 1e-3, "s": 1, "sec": 1, "secs": 1, "second": 1, "seconds": 1,
               "min": 60, "mins": 60, "minute": 60, "minutes": 60, "h": 3600, "hr": 3600,
               "hrs": 3600, "hour": 3600, "hours": 3600, "d": 86400, "day": 86400,
               "days": 86400}.items():
    UNITS[_u] = [("time", _s)]
#: `m` is minutes, millicores, or milli of any Kubernetes quantity (a quota's
#: `1503238553600m` of memory is 1.4Gi).
UNITS["m"] = [("time", 60), ("cpu", 1e-3), ("bytes", 1e-3)]
for _u in ("core", "cores", "CPU", "CPUs", "cpu", "cpus", "vCPU"):
    UNITS[_u] = [("cpu", 1)]
UNITS["%"] = [("pct", 1)]
UNITS["percent"] = [("pct", 1)]

_WORD_UNITS = {u for u in UNITS if len(u) > 2 and u.isalpha()} | {"MiB", "GiB", "KiB", "TiB", "MB", "GB", "KB", "kB", "TB"}
_GLUED = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)(KiB|MiB|GiB|TiB|Ki|Mi|Gi|Ti|KB|kB|MB|GB|TB|ms|m|s|h|d|k|K|M|G|T|B|%)(?![A-Za-z])")
_SPACED = re.compile(r"(?<![\w.])(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)\s?(" + "|".join(
    sorted((re.escape(u) for u in _WORD_UNITS), key=len, reverse=True)) + r")\b")
_PLAIN = re.compile(r"(?<![\w.])(\d{1,3}(?:,\d{3})+(?!\d)(?:\.\d+)?|\d+(?:\.\d+)?)(?![\d.]\d)")


@dataclass
class Said:
    """What a set of sources (cited facts and quotes) states, read for the checks."""
    text: str = ""
    dates: set[str] = field(default_factory=set)
    minutes: set[str] = field(default_factory=set)
    seconds_: set[str] = field(default_factory=set)
    stamps: set[tuple[str, str]] = field(default_factory=set)
    values: dict[str, list[float]] = field(default_factory=dict)
    plain: list[float] = field(default_factory=list)

    @classmethod
    def of(cls, texts: list[str]) -> "Said":
        text = _SEP.sub("", " ".join(t for t in texts if t))
        s = cls(text=text)
        for m in re.finditer(rf"({_DATE})(?:[T ]({_CLOCK}))?", text):
            s.dates.add(m.group(1))
            if m.group(2):
                hm, hms = _clock_key(m.group(2))
                s.stamps.add((m.group(1), hm))
                if hms:
                    s.stamps.add((m.group(1), hms))
        for m in re.finditer(rf"(?<![\d:]){_CLOCK}", text):
            hm, hms = _clock_key(m.group(0))
            s.minutes.add(hm)
            if hms:
                s.seconds_.add(hms)
        add = lambda kind, v: s.values.setdefault(kind, []).append(v)
        for m in re.finditer(r"P(?:\d+D)?(?:T(?:\d+H)?(?:\d+M)?(?:[\d.]+S)?)?", text):
            if (v := iso_seconds(m.group(0))) is not None:
                add("time", v)
        for m in re.finditer(r"(?<![\w.])(?:\d+(?:\.\d+)?(?:ms|d|h|m|s)){2,}(?![\w])", text):
            if (d := duration_seconds(m.group(0))):
                add("time", d[0])
        for rx in (_GLUED, _SPACED):
            for m in rx.finditer(text):
                n = float(m.group(1).replace(",", ""))
                for kind, scale in UNITS.get(m.group(2), []):
                    add(kind, n * scale)
        s.plain = [float(m.group(1).replace(",", "")) for m in _PLAIN.finditer(text)]
        return s

    def states(self, number: str) -> bool:
        """The number, as written less separators, is in the text."""
        return re.search(rf"(?<![\d.]){re.escape(number)}(?!\d)", self.text) is not None


@dataclass
class Figure:
    """One figure in the prose."""
    token: str
    #: Where it is in its line, and the sentence holding it.
    start: int
    end: int
    sentence: str
    #: "time" for rule 1's figures, else "number".
    kind: str = "number"
    number: str = ""
    unit: str = ""
    approx: bool = False
    plus: bool = False
    #: How it passed: "fact or quote", "time", "format", "worked out", "working";
    #: None while it has no source.
    passed: str | None = None

    @property
    def decimals(self) -> int:
        return len(self.number.split(".")[1]) if "." in self.number else 0

    @property
    def n(self) -> float:
        return float(self.number) if self.number else 0.0

    def quantities(self) -> list[tuple[str, float, float]]:
        """(kind, value in base units, scale) for each reading of its unit."""
        if self.kind == "time":
            d = duration_seconds(self.token)
            return [("time", d[0], 1)] if d else []
        return [(k, self.n * s, s) for k, s in UNITS.get(self.unit, [])]

    def short(self) -> bool:
        """One or two digits and no unit: looked up in facts only (017 §3.4)."""
        return self.kind == "number" and not self.unit and len(self.number.replace(".", "")) <= 2


def sentences(line: str) -> list[tuple[int, str]]:
    """The sentences of a line, with where each starts."""
    out, start = [], 0
    for m in re.finditer(r"(?<=[.!?])\s+(?=\S)", line):
        out.append((start, line[start:m.start()]))
        start = m.end()
    out.append((start, line[start:]))
    return out


#: Hyphens other than the ASCII one (hyphen, non-breaking hyphen, figure dash),
#: read as it, so a date the agent wrote with one still reads as a date.
_HYPHENS = str.maketrans({c: "-" for c in "\u2010\u2011\u2012"})


def figures(line: str) -> list[Figure]:
    """The figures in one line of prose, times read whole first."""
    line = line.translate(_HYPHENS)
    out: list[Figure] = []
    taken: list[tuple[int, int]] = []
    sents = sentences(line)

    def sentence(i: int) -> str:
        return next((s for st, s in reversed(sents) if st <= i), line)

    for m in TIME.finditer(line):
        tok = m.group(0)
        if re.fullmatch(rf"{_PART}", tok):
            continue
        out.append(Figure(tok, m.start(), m.end(), sentence(m.start()), kind="time"))
        taken.append(m.span())
    for m in NUMBER.finditer(line):
        if any(a <= m.start() < b for a, b in taken):
            continue
        number, unit = m.group(1).replace(",", ""), m.group(2)
        if len(m.group(1)) == 1 and not unit:
            continue
        end = m.end()
        if not unit:
            w = re.match(r"\+?\s?(" + "|".join(sorted(map(re.escape, _WORD_UNITS), key=len, reverse=True))
                         + r")\b", line[end:])
            unit = w.group(1) if w else ""
        if unit not in UNITS:
            unit = ""
        before = line[max(0, m.start() - 12):m.start()]
        out.append(Figure(m.group(0), m.start(), m.end(), sentence(m.start()), number=number,
                          unit=unit, approx=bool(_APPROX.search(before)),
                          plus=line[m.end():m.end() + 1] == "+"))
    out.sort(key=lambda f: f.start)
    return out


def _close(x: float, f: Figure, scale: float = 1.0) -> bool:
    """`x` (in the figure's units) equals the figure as rule 2 compares."""
    n = f.n
    if f.plus:
        return x >= n - 1e-9
    tol = max(0.5 * 10 ** -f.decimals, n * APPROX_TOLERANCE if f.approx else 0)
    return abs(x - n) <= tol + 1e-9


def _time_passes(f: Figure, said: Said) -> bool:
    tok = f.token
    m = re.fullmatch(rf"({_DATE})(?:[T ]({_CLOCK}){_ZONE})?", tok)
    if m:
        if not m.group(2):
            return m.group(1) in said.dates
        hm, hms = _clock_key(m.group(2))
        return (m.group(1), hms or hm) in said.stamps
    m = re.fullmatch(rf"({_CLOCK}){_ZONE}", tok)
    if m:
        hm, hms = _clock_key(m.group(1))
        return hms in said.seconds_ if hms else hm in said.minutes
    d = duration_seconds(tok)
    if d is None:
        return False
    if re.search(rf"(?<![\w.]){re.escape(tok)}(?![\w])", said.text):
        return True
    # The same length to its smallest unit: a source's 3d20h22m is 3d20h, rounded
    # or cut, and not 3d21h.
    secs, small = d
    want = round(secs / small)
    return any(round(v / small) == want or int(v // small) == want
               for v in said.values.get("time", []))


def direct(f: Figure, said: Said) -> str | None:
    """How a figure passes on its own against what is said (today's check and
    rules 1 and 2), or None."""
    if f.kind == "number" and said.states(f.number):
        return "fact or quote"
    return by_value(f, said)


def by_value(f: Figure, said: Said) -> str | None:
    """Rules 1 and 2 alone: the same time, or the same value in another format.
    Never the number as written, so a figure with a unit is not matched by its
    number alone (017 §3.4)."""
    if f.kind == "time":
        return "time" if _time_passes(f, said) else None
    for kind, _, scale in f.quantities():
        if any(_close(v / scale, f) for v in said.values.get(kind, [])):
            return "format"
    return None


def _value(f: Figure) -> list[tuple[str, float]]:
    """A figure as inputs to arithmetic: (kind, value in base units)."""
    q = [(k, v) for k, v, _ in f.quantities()]
    return q or ([("", f.n)] if f.kind == "number" else [])


def inputs_of(sentence: str) -> list[Figure]:
    """Every number in a sentence that could be an input to rule 3: its figures,
    and also single digits and the second number of a pair such as `513/517`,
    which are not figures to check but can be inputs."""
    found = figures(sentence)
    taken = [(f.start, f.end) for f in found]
    for m in re.finditer(r"(?<![\w.])(\d+(?:\.\d+)?)(?![\w.]\d)", sentence.translate(_HYPHENS)):
        if any(a <= m.start() < b for a, b in taken):
            continue
        found.append(Figure(m.group(0), m.start(), m.end(), sentence, number=m.group(1)))
    return found


def worked_out(f: Figure, inputs: list[Figure]) -> bool:
    """Rule 3: the figure follows from two passing figures in its sentence."""
    if f.kind != "number":
        return False
    wants = [(k, s) for k, _, s in f.quantities()] or [("", 1.0)]
    vals = [(g, v) for g in inputs if g is not f for v in _value(g)]
    for (ga, (ka, a)), (gb, (kb, b)) in itertools.permutations(vals, 2):
        if ga is gb:
            continue
        for kind, scale in wants:
            cands = []
            if kind == "pct" and ka == kb and b:
                cands += [a / b * 100, 100 - a / b * 100]
            if kind == "" and ka == kb and b:
                cands.append(a / b)
            if ka == kb == kind:
                cands += [a + b, abs(a - b)]
            if kind == "" and ka == kb == "":
                cands.append(a * b)
            elif ka == "" and kb == kind and kind:
                cands.append(a * b)
            if any(_close(c / scale, f) for c in cands):
                return True
    # a span between two clock times in the sentence
    if any(k == "time" for k, _ in wants):
        clocks = [g for g in inputs if g.kind == "time" and re.fullmatch(rf"{_CLOCK}{_ZONE}", g.token)]
        secs = lambda t: sum(float(x) * m for x, m in zip(re.sub(r"[Z+].*", "", t).split(":"), (3600, 60, 1)))
        scale = dict((k, s) for k, s in wants)["time"]
        for a, b in itertools.permutations(clocks, 2):
            d = secs(b.token) - secs(a.token)
            if d > 0 and _close(d / scale, f):
                return True
    return False


# -- the derivation marker (017 §3.5, choice e) ----------------------------------------

_OPS = {"+": "+", "-": "-", "−": "-", "*": "*", "×": "*", "/": "/", "÷": "/"}
_TOKEN = re.compile(r"\s*(?:(F\d+|R\d+)|(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)([A-Za-z%]*)|([+\-−*×/÷()]))")

#: The most combinations of operand readings a working is evaluated over.
_MAX_COMBINATIONS = 256


class WorkingError(ValueError):
    """A working the host cannot evaluate: its form, or an operand it cannot read."""


def parse_working(expr: str) -> list[tuple[str, str]]:
    """The tokens of a working: ("id", "F6"), ("num", "10s"), ("op", "-"), ("(", "(")."""
    out, i = [], 0
    expr = expr.strip()
    while i < len(expr):
        m = _TOKEN.match(expr, i)
        if not m or m.end() == i:
            raise WorkingError(f"cannot read {expr[i:]!r}")
        if m.group(1):
            out.append(("id", m.group(1)))
        elif m.group(2):
            unit = m.group(3)
            if unit and unit not in UNITS:
                raise WorkingError(f"unknown unit in {m.group(0).strip()!r}")
            out.append(("num", m.group(2).replace(",", "") + unit))
        else:
            op = m.group(4)
            out.append((op, op) if op in "()" else ("op", _OPS[op]))
        i = m.end()
        while i < len(expr) and expr[i].isspace():
            i += 1
    if not out:
        raise WorkingError("empty")
    return out


def _num_value(s: str) -> list[float]:
    m = re.fullmatch(r"(\d+(?:\.\d+)?)([A-Za-z%]*)", s)
    n, u = float(m.group(1)), m.group(2)
    return [n * scale for _, scale in UNITS.get(u, [("", 1.0)])] if u else [n]


def operand_values(text: str) -> list[float]:
    """Every value an operand's source states: in base units, and as written."""
    said = Said.of([text])
    vals = [v for vs in said.values.values() for v in vs] + said.plain
    return list(dict.fromkeys(vals))


def evaluate(tokens: list[tuple[str, str]], operands: dict[str, list[float]]) -> list[float]:
    """Every value the working takes over the readings of its operands."""
    ids = sorted({t for k, t in tokens if k == "id"})
    choices = [operands.get(i) or [] for i in ids]
    missing = [i for i, c in zip(ids, choices) if not c]
    if missing:
        raise WorkingError(f"{', '.join(missing)} states no figure the working can use")
    nums = [_num_value(t) for k, t in tokens if k == "num"]
    out = []
    for combo in itertools.islice(itertools.product(*choices), _MAX_COMBINATIONS):
        env = dict(zip(ids, combo))
        for picked in itertools.islice(itertools.product(*nums), 8):
            it = iter(picked)
            src = " ".join(repr(env[t]) if k == "id" else repr(next(it)) if k == "num"
                           else t for k, t in tokens)
            try:
                out.append(_arith(src))
            except ZeroDivisionError:
                continue
    return out


def _arith(src: str) -> float:
    """A +, -, *, / and parentheses expression over numbers, without eval."""
    toks = re.findall(r"\d+(?:\.\d+)?(?:e[+-]?\d+)?|[-+*/()]", src)
    pos = 0

    def peek():
        return toks[pos] if pos < len(toks) else None

    def take():
        nonlocal pos
        if pos >= len(toks):
            raise WorkingError("incomplete")
        pos += 1
        return toks[pos - 1]

    def atom():
        t = take()
        if t == "(":
            v = expr()
            if take() != ")":
                raise WorkingError("unbalanced parentheses")
            return v
        if t == "-":
            return -atom()
        if not re.match(r"\d", t):
            raise WorkingError("bad form")
        return float(t)

    def term():
        v = atom()
        while peek() in ("*", "/"):
            op = take()
            r = atom()
            v = v * r if op == "*" else v / r
        return v

    def expr():
        v = term()
        while peek() in ("+", "-"):
            op = take()
            r = term()
            v = v + r if op == "+" else v - r
        return v

    v = expr()
    if pos != len(toks):
        raise WorkingError("bad form")
    return v


def matches_working(f: Figure, values: list[float]) -> bool:
    """The figure equals a value of its working, compared as in rule 2."""
    scales = [s for _, _, s in f.quantities()] or [1.0]
    return any(_close(v / s, f) for v in values for s in scales)
