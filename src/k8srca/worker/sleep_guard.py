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

Only the shell's `sleep` command is guarded. A wait inside another program
(`python -c "time.sleep(60)"`, `read -t 60`) is not.
"""

from __future__ import annotations

import logging
import os
import re
import shlex
from typing import Any

from anthropic.lib.tools import ToolError

log = logging.getLogger(__name__)

#: The longest `sleep` allowed, in seconds. A short pause is harmless; the
#: session in #17 slept 30 to 120 s at a time.
MAX_SLEEP_S = 5.0

_UNITS = {"": 1, "s": 1, "m": 60, "h": 3600, "d": 86400}
_DURATION = re.compile(r"(\d+(?:\.\d*)?|\.\d+)([smhd]?)")
# Operators, as shlex groups runs of punctuation into one token: split them.
_OPERATOR = re.compile(r"&&|\|\||;;|>>|>&|<<|&>|<&|[;&|()<>]")
_SEPARATORS = {";", ";;", "&", "&&", "||", "|", "(", ")"}
_REDIRECTS = {">", ">>", ">&", "<", "<<", "&>", "<&"}
# A heredoc's body is data, not commands: `cat <<EOF > s.sh` writing a script
# that sleeps does not sleep.
_HEREDOC = re.compile(r"(<<-?[ \t]*(['\"]?)(\w+)\2[^\n]*)\n.*?^[ \t]*\3[ \t]*$",
                      re.DOTALL | re.MULTILINE)
# A file descriptor written against its redirection (`2>&1`) is not an argument.
_FD = re.compile(r"(?<![\w.])\d+(?=[<>])")
_ASSIGNMENT = re.compile(r"[A-Za-z_]\w*=")
_LOOPS = {"while", "until", "for", "select"}
_KEYWORDS = {"if", "then", "else", "elif", "do", "!", "{", "}", "fi", "esac", "time"}
# Commands that run the command after them: `timeout 100 sleep 60` sleeps.
_WRAPPERS = {"timeout", "nohup", "command", "exec", "env", "nice", "time"}
_INF = float("inf")


def _tokens(command: str) -> list[str] | None:
    """`command` as shell words and operators, or None when it does not parse
    (an unclosed quote, which bash would not run either)."""
    text = _HEREDOC.sub(r"\1", command).replace("\\\n", " ")
    text = _FD.sub("", text).replace("`", " ; ").replace("\n", " ; ")
    lex = shlex.shlex(text, posix=True, punctuation_chars=True)
    lex.whitespace_split = True
    try:
        raw = list(lex)
    except ValueError:
        return None
    out: list[str] = []
    for tok in raw:
        ops = _OPERATOR.findall(tok)
        out.extend(ops if ops and "".join(ops) == tok else [tok])
    return out


def _background_groups(tokens: list[str]) -> set[int]:
    """Indexes of the tokens inside a `( ... ) &` group, which runs in the
    background and holds up nothing."""
    inside: set[int] = set()
    opened: list[int] = []
    for i, tok in enumerate(tokens):
        if tok == "(":
            opened.append(i)
        elif tok == ")" and opened:
            start = opened.pop()
            if i + 1 < len(tokens) and tokens[i + 1] == "&":
                inside.update(range(start, i + 1))
    return inside


def _command_word(words: list[str]) -> tuple[int, bool, bool]:
    """Where the command proper starts in one simple command's `words`, and
    whether the words opened or closed a loop on the way."""
    i, opened, closed = 0, False, False
    while i < len(words):
        w = words[i]
        if w in _LOOPS:
            opened = True
            if w in ("for", "select"):
                return len(words), opened, closed  # `for i in ...` runs nothing itself
            i += 1
        elif w == "done":
            closed = True
            i += 1
        elif w in _KEYWORDS or _ASSIGNMENT.match(w):
            i += 1
        elif os.path.basename(w) in _WRAPPERS:
            wrapper = os.path.basename(w)
            i += 1
            while i < len(words) and (words[i].startswith("-") or
                                      (wrapper == "env" and _ASSIGNMENT.match(words[i]))):
                takes_value = words[i] in ("-s", "-k", "-n", "-u", "--signal", "--kill-after")
                i += 2 if takes_value else 1
            if wrapper == "timeout" and i < len(words):
                i += 1  # its duration
        else:
            break
    return i, opened, closed


def _duration(args: list[str]) -> float | None:
    """What `sleep args...` sleeps, in seconds: GNU sleep sums its arguments
    and takes the suffixes s, m, h and d; infinite when one is not a literal."""
    total, seen, i = 0.0, False, 0
    while i < len(args):
        a = args[i]
        if a in _REDIRECTS:
            i += 2  # the operator and its target
            continue
        i += 1
        if a == "--":
            continue
        d = _DURATION.fullmatch(a)
        if d is None:
            return _INF
        total += float(d.group(1)) * _UNITS[d.group(2)]
        seen = True
    return total if seen else None  # `sleep` alone is an error, not a wait


def sleep_seconds(command: str) -> float | None:
    """How long the `sleep` commands in `command` hold the shell, in seconds;
    None when it runs none.

    The command is read as the shell reads it: quotes, comments, heredoc
    bodies and redirections are not arguments, and `sleep` counts after
    `if`, `while`, `!`, an assignment or a wrapper such as `timeout`, `nohup`
    or `env`, and by path (`/bin/sleep`). Sleeps are added up, so
    `sleep 5; sleep 5` is 10. A sleep that runs in the background (`sleep 60 &`)
    holds nothing and is not counted. A sleep inside a loop, or whose duration
    is not a literal (`sleep $N`, `sleep infinity`), is infinite: a loop that
    sleeps is polling, and how often it runs is not known from its text.
    """
    tokens = _tokens(command)
    if tokens is None:
        return None
    background = _background_groups(tokens)
    found: float | None = None
    loops = 0
    start = 0
    for end in range(len(tokens) + 1):
        if end < len(tokens) and tokens[end] not in _SEPARATORS:
            continue
        words, first = tokens[start:end], start
        start = end + 1
        i, opened, closed = _command_word(words)
        if opened:
            loops += 1
        if closed:
            loops = max(0, loops - 1)
        if i >= len(words) or os.path.basename(words[i]) != "sleep":
            continue
        if first in background or (end < len(tokens) and tokens[end] == "&"):
            continue
        seconds = _duration(words[i + 1:])
        if seconds is None:
            continue
        if loops:
            seconds = _INF
        found = seconds if found is None else found + seconds
    return found


def refusal(seconds: float) -> str:
    """What the agent reads when its sleep is refused."""
    how_long = ("a time that cannot be known from the command (a sleep in a loop, or a "
                "duration that is not a number)" if seconds == _INF else f"{seconds:g} s")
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
