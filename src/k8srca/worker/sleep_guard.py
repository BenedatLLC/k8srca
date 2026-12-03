"""The sandbox's bash tool, refusing a long `sleep` (#17).

Every agent thread's tool calls go through one serial dispatch loop in the
SDK's `EnvironmentWorker`: it takes a call, awaits it, posts the result, then
takes the next. So while one agent's `sleep 60` runs, no other agent's call
runs. When the coordinator waited for the investigator that way, the
investigator's calls were served only in the gaps between sleeps: in one SREGym
session, eight sleeps (561 s in total) stretched its phase from a median of
73 s to 584 s, and the session past the benchmark's 600 s limit.

The coordinator's prompt already says to end its turn instead
(`agents/rca-coordinator.system.md`); it was ignored once in 31 delegated
sessions, too rarely for a run to show whether another prompt line would help.
This guard cannot be ignored. It applies to every agent, because the tools are
one union shared by all threads and a call does not say which agent made it;
a long sleep by any agent stalls the others just the same.
"""

from __future__ import annotations

import logging
import re
from typing import Any

from anthropic.lib.tools import ToolError

log = logging.getLogger(__name__)

#: The longest `sleep` allowed, in seconds. A short pause is harmless; the
#: session in #17 slept 30 to 120 s at a time.
MAX_SLEEP_S = 5.0

_UNITS = {"": 1, "s": 1, "m": 60, "h": 3600, "d": 86400}
_DURATION = re.compile(r"(\d+(?:\.\d*)?|\.\d+)([smhd]?)")
# `sleep` as a command: at the start, or after a separator, `do`/`then`, or a
# subshell; its arguments run to the next separator.
_SLEEP = re.compile(r"(?:^|[;&|(`{]|\$\(|\b(?:do|then|else)\b)\s*sleep((?:[ \t]+[^\s;&|)`}]+)*)",
                    re.MULTILINE)


def sleep_seconds(command: str) -> float | None:
    """How long the `sleep` commands in `command` sleep in all, in seconds;
    infinite when one's duration is not a literal (`sleep $N`, `sleep infinity`);
    None when it has none.

    Sleeps are added up, so `sleep 5; sleep 5` is 10. GNU `sleep` sums its
    arguments and takes the suffixes s, m, h and d, so `sleep 1m 30s` is 90.
    A sleep inside a loop is counted once: how often a loop runs is not known
    from its text.
    """
    found: float | None = None
    for m in _SLEEP.finditer(command):
        args = m.group(1).split()
        if not args:
            continue  # `sleep` alone is an error, not a wait
        total = 0.0
        for arg in args:
            d = _DURATION.fullmatch(arg)
            if d is None:
                total = float("inf")
                break
            total += float(d.group(1)) * _UNITS[d.group(2)]
        found = total if found is None else found + total
    return found


def refusal(seconds: float) -> str:
    """What the agent reads when its sleep is refused."""
    how_long = "a duration that is not a number" if seconds == float("inf") else f"{seconds:g} s"
    return (f"bash: refused: this command sleeps for {how_long}, and sleeps over "
            f"{MAX_SLEEP_S:g} s are not run. Every agent's tool calls in this session run one at "
            f"a time, so a sleep holds up all of them, including the investigator's. If you "
            f"are waiting for a subagent, end your turn: its report is delivered to you when "
            f"it is ready.")


class SleepGuard:
    """The SDK's bash tool with long sleeps refused; everything else, the shell
    that persists across calls, its schema and its cleanup, is the SDK's own,
    reached through attribute lookup."""

    def __init__(self, bash: Any) -> None:
        self._bash = bash

    def __getattr__(self, name: str) -> Any:
        return getattr(self._bash, name)

    async def call(self, input: object) -> Any:
        command = input.get("command") if isinstance(input, dict) else None
        if isinstance(command, str):
            seconds = sleep_seconds(command)
            if seconds is not None and seconds > MAX_SLEEP_S:
                log.warning("sleep_refused seconds=%s command=%r", seconds, command[:200])
                raise ToolError(refusal(seconds))
        return await self._bash.call(input)


def guard_sleep(tools: list[Any]) -> list[Any]:
    """`tools` with the bash tool wrapped in a `SleepGuard`."""
    return [SleepGuard(t) if getattr(t, "name", None) == "bash" else t for t in tools]
