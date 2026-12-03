"""The sandbox's bash refuses a long `sleep` (#17).

All agent threads' tool calls run one at a time through the SDK's dispatch
loop, so a coordinator sleeping to wait for the investigator held up every one
of the investigator's calls. The prompt already forbids it and was ignored once
in 31 delegated sessions; the guard is what cannot be ignored. These tests
pin it: long sleeps are refused before the shell runs them, everything else
reaches the SDK's own bash unchanged, and the worker's toolset uses the guard.
"""

from __future__ import annotations

import contextlib
import time
from types import SimpleNamespace

import pytest
from anthropic.lib.tools import ToolError
from anthropic.lib.tools._beta_functions import aclose_runnable_tool
from anthropic.lib.tools.agent_toolset import AgentToolContext, beta_agent_toolset_20260401

from k8srca.worker import runner
from k8srca.worker.sleep_guard import MAX_SLEEP_S, SleepGuard, guard_sleep, sleep_seconds

from fakes import config


# -- reading a command's sleeps ----------------------------------------------------

INF = float("inf")


@pytest.mark.parametrize("command, seconds", [
    ("sleep 60", 60),
    ("sleep 1m 30s", 90),                      # GNU sleep sums its arguments
    ("sleep\t7s", 7),
    ("sleep 0.5", 0.5),
    ("echo waiting; sleep 90", 90),            # the shape in #17's session
    ("ls && sleep 10 && ls", 10),
    ("ls\nsleep 40", 40),
    ("x=$(sleep 30)", 30),
    ("echo `sleep 30`", 30),
    ("(sleep 20)", 20),
    ("sleep 5; sleep 5", 10),                  # added up, so short sleeps cannot chain
    ("sleep $N", INF),                         # not a literal: cannot be shown short
    ("sleep infinity", INF),
    # After a keyword, an assignment or a wrapper, and by path: the retries a
    # refused agent would try first.
    ("if sleep 60; then :; fi", 60),
    ("if true; then sleep 40; fi", 40),
    ("! sleep 60", 60),
    ("X=1 sleep 60", 60),
    ("timeout 100 sleep 60", 60),
    ("timeout -s KILL 100 sleep 60", 60),
    ("nohup sleep 60", 60),
    ("exec sleep 60", 60),
    ("command sleep 60", 60),
    ("time sleep 60", 60),
    ("env -i A=1 sleep 60", 60),
    ("/bin/sleep 60", 60),
    # In a loop: polling, however short each sleep.
    ("while sleep 30; do ls; done", INF),
    ("until sleep 30; do :; done", INF),
    ("while true; do sleep 5; done", INF),
    ("for i in $(seq 100); do sleep 5; done", INF),
    ("while ! test -f x; do sleep 30; done", INF),
    ("for f in a b; do echo $f; done; sleep 2", 2),  # after the loop, not in it
    # Comments, redirections, `--` and quotes are not durations.
    ("sleep 2 # wait", 2),
    ("sleep 1 >/dev/null", 1),
    ("sleep 3 2>&1", 3),
    ("sleep -- 2", 2),
    ('sleep "2"', 2),
])
def test_sleeps_are_read(command, seconds):
    assert sleep_seconds(command) == seconds


@pytest.mark.parametrize("command", [
    "python3 skills/k8s-rca/kb_query.py facts",
    "echo sleep 60",                           # an argument, not the command
    "echo do sleep 60",
    'echo "done; sleep 60"',                   # quoted
    "git log --grep='x; sleep 60'",
    "grep -n sleep agents/rca-coordinator.system.md",
    "python3 tool.py --sleep 60",
    "# sleep 60",
    "sleep",                                   # an error, not a wait
    "cat <<EOF > poll.sh\nsleep 60\nEOF",      # a heredoc's body is data
    "cat <<'EOF' > poll.sh\nsleep 60\nEOF\nls",
    "sleep 60 &",                              # in the background: holds nothing
    "sleep 60 & pid=$!",
    "(sleep 30; touch done) &",
    "echo 'unclosed",                          # bash would not run it either
])
def test_commands_that_do_not_hold_the_shell(command):
    assert sleep_seconds(command) is None


# -- the guard ---------------------------------------------------------------------

class FakeBash:
    name = "bash"
    marker = "the SDK's own attribute"

    def __init__(self):
        self.calls = []

    async def call(self, input):
        self.calls.append(input)
        return "ran"


async def test_a_long_sleep_is_refused_before_the_shell_runs_it():
    bash = FakeBash()
    with pytest.raises(ToolError) as e:
        await SleepGuard(bash).call({"command": "echo waiting; sleep 60"})
    assert bash.calls == []
    message = str(e.value)
    assert "60 s" in message and "end your turn" in message
    assert "one at a time" in message      # why, so the agent can act on it


async def test_a_sleep_with_no_literal_duration_is_refused():
    with pytest.raises(ToolError, match="not a number"):
        await SleepGuard(FakeBash()).call({"command": "sleep $WAIT"})


async def test_a_polling_loop_is_refused_and_told_why():
    bash = FakeBash()
    with pytest.raises(ToolError, match="a sleep in a loop"):
        await SleepGuard(bash).call({"command": "while true; do ls; sleep 2; done"})
    assert bash.calls == []


@pytest.mark.parametrize("command", [f"sleep {MAX_SLEEP_S:g}", "sleep 1", "ls -la", "date"])
async def test_short_sleeps_and_other_commands_run(command):
    bash = FakeBash()
    assert await SleepGuard(bash).call({"command": command}) == "ran"
    assert bash.calls == [{"command": command}]


async def test_a_restart_with_no_command_reaches_the_shell():
    bash = FakeBash()
    await SleepGuard(bash).call({"restart": True})
    assert bash.calls == [{"restart": True}]


def test_everything_else_is_the_sdk_tool():
    bash = FakeBash()
    guarded = SleepGuard(bash)
    assert guarded.name == "bash" and guarded.marker == "the SDK's own attribute"


def test_only_bash_is_wrapped(tmp_path):
    tools = guard_sleep(beta_agent_toolset_20260401(AgentToolContext(workdir=tmp_path)))
    by_name = {t.name: t for t in tools}
    assert isinstance(by_name["bash"], SleepGuard)
    assert not any(isinstance(t, SleepGuard) for n, t in by_name.items() if n != "bash")


# -- on the SDK's real bash --------------------------------------------------------

async def test_on_the_sdk_bash_a_sleep_is_refused_at_once_and_the_shell_still_works(tmp_path):
    [bash] = [t for t in guard_sleep(beta_agent_toolset_20260401(AgentToolContext(workdir=tmp_path)))
              if t.name == "bash"]
    try:
        assert "hello" in await bash.call({"command": "echo hello"})
        start = time.monotonic()
        with pytest.raises(ToolError):
            await bash.call({"command": "sleep 60"})
        assert time.monotonic() - start < 1, "refused, not slept"
        # The persistent shell is the SDK's: state set before the refusal survives it.
        await bash.call({"command": "export K8SRCA_SEEN=yes"})
        assert "yes" in await bash.call({"command": "echo $K8SRCA_SEEN"})
    finally:
        await aclose_runnable_tool(bash)  # the SDK's cleanup reaches the shell through the guard


# -- the worker uses it ------------------------------------------------------------

async def test_the_workers_toolset_has_the_guarded_bash(monkeypatch, tmp_path):
    @contextlib.asynccontextmanager
    async def no_servers(specs):
        yield []

    monkeypatch.setattr(runner, "connect_all", no_servers)
    async with runner.build_tools(config(), host_side=True) as factory:
        tools = factory(SimpleNamespace(workdir=str(tmp_path), session=None))
    [bash] = [t for t in tools if t.name == "bash"]
    assert isinstance(bash, SleepGuard)
