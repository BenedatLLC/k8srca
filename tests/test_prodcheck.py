"""`k8srca check prod` judges one question and its follow-up through the orchestrator (issue #61).

The orchestrator is faked here: what is tested is how a conversation is
judged, not a live production.
"""

from __future__ import annotations

import threading
from types import SimpleNamespace

from typer.testing import CliRunner

from k8srca import cli, prodcheck


class Store:
    def __init__(self):
        self.session = None

    def get(self, channel, thread_ts):
        return SimpleNamespace(session_id=self.session) if self.session else None


class Orchestrator:
    """Posts a placeholder, edits it into `answers[n]`, and records the session."""

    def __init__(self, store, answers, sessions=("sesn_1", "sesn_1"), hang=False):
        self.store, self.answers, self.sessions, self.hang = store, list(answers), sessions, hang
        self.turn = 0
        self.release = threading.Event()

    def handle(self, slack, channel, thread_ts, message_ts, text, user):
        if self.hang:
            self.release.wait(5)
            return
        posted = slack.chat_postMessage(channel=channel, thread_ts=thread_ts, text="working…")
        self.store.session = self.sessions[self.turn]
        slack.chat_update(channel=channel, ts=posted["ts"], text=self.answers[self.turn])
        self.turn += 1


def check(answers, **kw):
    store = Store()
    timeout = kw.pop("timeout", 5)
    orch = Orchestrator(store, answers, **kw)
    try:
        return prodcheck.run(orch, store, timeout=timeout)
    finally:
        orch.release.set()


def test_two_answers_in_one_session_pass():
    result = check(["The cluster has 4 nodes.", "I said it has 4 nodes."])
    assert result.ok, result.failures
    assert result.first.session_id == result.follow_up.session_id == "sesn_1"


def test_a_warning_fails_and_skips_the_follow_up():
    result = check([":warning: the agent could not reach the cluster", "unused"])
    assert result.failures == [
        "first turn answered with a warning: :warning: the agent could not reach the cluster"]
    assert not result.follow_up.text


def test_a_follow_up_in_a_new_session_fails():
    result = check(["4 nodes.", "I said 4 nodes."], sessions=("sesn_1", "sesn_2"))
    assert any("sesn_2" in f and "sesn_1" in f for f in result.failures)


def test_a_repeated_answer_fails():
    result = check(["4 nodes.", "4 nodes."])
    assert result.failures == ["the follow-up repeated the first answer"]


def test_a_turn_that_never_finishes_fails():
    result = check(["unused"], hang=True, timeout=0.2)
    assert result.failures == ["first turn did not finish in time"]


def test_the_recorder_returns_the_latest_text_of_the_latest_message():
    slack = prodcheck.RecordingSlack()
    first = slack.chat_postMessage(channel="C", thread_ts="t", text="one")
    slack.chat_update(channel="C", ts=first["ts"], text="one, edited")
    assert slack.final_text("C", "t") == "one, edited"
    slack.chat_postMessage(channel="C", thread_ts="t", text="two")
    assert slack.final_text("C", "t") == "two"
    assert slack.final_text("C", "other") == ""


def test_the_command_spends_nothing_when_a_check_fails(tmp_path, monkeypatch):
    """No session is created while the setup is wrong: here, no poller."""
    from k8srca import bringup
    from k8srca.state import AgentState, State

    monkeypatch.setattr(cli, "load_dotenv", lambda *a, **k: None)
    monkeypatch.setenv("ANTHROPIC_PROD_ENVIRONMENT_ID", "env_p")
    monkeypatch.setenv("ANTHROPIC_PROD_ENVIRONMENT_KEY", "k")
    state = tmp_path / "state.json"
    cfg = cli._load(cli.CONFIG.default)
    State(environment_id="env_p",
          agents={cfg.coordinator: AgentState("agent_1", 1, "m", "claude")}).save(state)
    monkeypatch.setattr(bringup, "running", lambda pattern, ps_output=None: [])
    monkeypatch.setattr(bringup, "cluster_reachable",
                        lambda cfg: bringup.Step("cluster reachable", True, "ok"))
    monkeypatch.setattr(prodcheck, "run",
                        lambda *a, **k: (_ for _ in ()).throw(AssertionError("spent money")))
    result = CliRunner().invoke(cli.app, ["check", "prod", "--state", str(state)])
    assert result.exit_code == 2, result.output
    assert "poller" in result.output and "nothing was spent" in result.output
