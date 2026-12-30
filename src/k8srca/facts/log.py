"""A session's facts: numbered, saved beside the evidence record (design 010 §3.1)."""

from __future__ import annotations

import fcntl
import json
import logging
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..evidence import DIRNAME
from .derive import derive
from .model import Fact

log = logging.getLogger(__name__)

FILENAME = "facts.jsonl"


class FactLog:
    """`<workdir>/evidence/facts.jsonl`, where `kb_query.py` reads it. Ids run on
    across the turns of a thread; a fact already recorded keeps its id.

    The agent appends to the same file from the sandbox (`kb_query.py fact`), so
    `add` re-reads it under a lock before numbering, and numbers past the highest
    id there -- never from a count it holds (issue #9)."""

    def __init__(self, workdir: str | os.PathLike[str]):
        self.path = Path(workdir) / DIRNAME / FILENAME
        self.facts: list[Fact] = []
        if self.path.exists():
            self.facts = _read(self.path.read_text())

    def add(self, facts: list[Fact], source: dict | None = None) -> list[Fact]:
        """Number and save `facts`, returning each as recorded."""
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            fh = self.path.open("a+")
        except OSError as exc:
            log.warning("facts_write_failed error=%s", exc)
            return self._number(facts, source)
        with fh:
            fcntl.flock(fh, fcntl.LOCK_EX)
            fh.seek(0)
            self.facts = _read(fh.read())
            out, new = self._number(facts, source, collect=True)
            try:
                for f in new:
                    fh.write(json.dumps(f.as_dict(), default=str) + "\n")
            except OSError as exc:
                log.warning("facts_write_failed error=%s", exc)
        return out

    def _number(self, facts: list[Fact], source: dict | None, collect: bool = False):
        out, new = [], []
        for f in facts:
            known = next((k for k in self.facts if k.same(f)), None)
            if known is not None:
                out.append(known)
                continue
            f.id = f"F{next_id(self.facts)}"
            f.source = f.source or dict(source or {})
            self.facts.append(f)
            new.append(f)
            out.append(f)
        return (out, new) if collect else out

    def observe(self, tool: str, remote: str, arguments: dict, result: Any,
                n: int | None = None, at: str | None = None) -> list[Fact]:
        """The facts in one MCP result. Never raises: a derivation that fails
        leaves the result as it was. A new fact's `source` records the result's
        number, when it was read (`at`, the evidence entry's time) and the
        call's arguments (design 016 §3.7). A fact already recorded keeps its
        first read's source: a later identical result adds nothing."""
        try:
            structured = _structured(result)
            facts = derive(remote, arguments, structured) if structured is not None else []
        except Exception:  # noqa: BLE001 - facts are an addition, never a failure
            log.exception("facts_derive_failed tool=%s", tool)
            return []
        at = at or datetime.now(timezone.utc).isoformat(timespec="seconds")
        return self.add(facts, {"tool": tool, **({"n": n} if n is not None else {}),
                                "at": at, "args": dict(arguments or {})})


_ID = re.compile(r"F(\d+)$")


def next_id(facts: list[Fact]) -> int:
    """One past the highest id: the file may hold ids this process never assigned."""
    return max((int(m.group(1)) for f in facts if (m := _ID.match(f.id or ""))), default=0) + 1


def _read(text: str) -> list[Fact]:
    facts = []
    for line in text.splitlines():
        try:
            facts.append(Fact.from_dict(json.loads(line)))
        except (ValueError, TypeError):
            continue
    return facts


def block(facts: list[Fact]) -> str:
    """The facts as the agent reads them, above the raw result."""
    if not facts:
        return ""
    lines = [f"[{f.id}] {f.statement}" + (f" ({f.scope})" if f.scope else "") for f in facts]
    return "facts (cite as [F<n>]):\n" + "\n".join(lines)


def _structured(result: Any) -> Any:
    for name in ("structured_content", "structuredContent"):
        value = getattr(result, name, None)
        if value is not None:
            return value
    if isinstance(result, (dict, list)):
        return result
    for item in getattr(result, "content", None) or []:
        text = getattr(item, "text", None)
        if text:
            try:
                return json.loads(text)
            except ValueError:
                return None
    return None
