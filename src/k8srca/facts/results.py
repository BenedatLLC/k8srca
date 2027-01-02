"""The tool results a session saw, read back from its evidence record (design 017 §3.1).

A quote marker, `[R12: "..."]`, names a result and quotes it. The host checks
the quote against result 12 as the agent saw it: the text content, and the
structured content. Both are read from the evidence record
(`evidence/<session>/<n>-<tool>.json`, see `k8srca.evidence`), which numbers
results across every turn of a session, so a follow-up can quote a result from
an earlier turn.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..evidence import DIRNAME

_FILE = re.compile(r"^(\d+)-.*\.json$")


def squash(text: str) -> str:
    """Runs of whitespace made single, ends stripped: how quotes are compared."""
    return " ".join(text.split())


def _strings(value: Any) -> list[str]:
    """Every string in a JSON value, at any depth."""
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [s for v in value.values() for s in _strings(v)]
    if isinstance(value, list):
        return [s for v in value for s in _strings(v)]
    return []


@dataclass
class Result:
    n: int
    tool: str = ""
    arguments: dict = field(default_factory=dict)
    #: When the call was made, ISO 8601 in UTC.
    at: str | None = None
    text: list[str] = field(default_factory=list)
    structured: Any = None
    error: str | None = None

    def chunks(self) -> list[str]:
        """The result as the agent saw it, in the forms a quote may be taken from:
        each text item as written; the structured content as JSON; and, for JSON,
        each string value on its own, so a log line reads without JSON's escapes."""
        out = list(self.text)
        if self.error:
            out.append(self.error)
        for t in self.text:
            try:
                out += _strings(json.loads(t))
            except ValueError:
                pass
        if self.structured is not None:
            out.append(json.dumps(self.structured, indent=1, ensure_ascii=False))
            out += _strings(self.structured)
        return out

    def lines(self) -> list[str]:
        """Every line of every chunk, whitespace made single, empty ones dropped."""
        seen: dict[str, None] = {}
        for c in self.chunks():
            for line in str(c).splitlines():
                if (s := squash(line)):
                    seen.setdefault(s)
        return list(seen)

    def contains(self, quote: str) -> bool:
        q = squash(quote)
        return bool(q) and any(q in squash(str(c)) for c in self.chunks())


def load(workspace: str | Path) -> dict[int, Result]:
    """Every saved result in the workspace's evidence record, by number."""
    root = Path(workspace) / DIRNAME
    out: dict[int, Result] = {}
    if not root.is_dir():
        return out
    for d in sorted(p for p in root.iterdir() if p.is_dir()):
        for p in sorted(d.iterdir()):
            if not _FILE.match(p.name):
                continue
            try:
                e = json.loads(p.read_text(errors="replace"))
                n = int(e.get("n") or _FILE.match(p.name).group(1))
            except (OSError, ValueError, TypeError):
                continue
            out[n] = Result(n=n, tool=str(e.get("tool") or ""),
                            arguments=dict(e.get("arguments") or {}), at=e.get("at"),
                            text=[str(t) for t in e.get("text") or []],
                            structured=e.get("structured"), error=e.get("error"))
    return out
