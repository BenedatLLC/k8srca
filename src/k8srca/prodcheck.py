"""`k8srca check prod`: one short conversation through production, to prove it is wired up.

The end-to-end test runs in the test environment, so it cannot show that
production's own pieces fit: the environment .env names, a key for it, the
agents the last sync made, a poller serving it, and a cluster k8stools can
reach. This asks one question any cluster can answer and one follow-up in the
same thread, through the real orchestrator with Slack replaced by a recorder,
so nothing is posted. It costs one short session.

Concurrency is not checked here: it is a property of the code, and the
end-to-end test covers it in the test environment.
"""

from __future__ import annotations

import itertools
import threading
import time
from dataclasses import dataclass, field

CHANNEL = "C_K8SRCA_CHECK"
THREAD = "check.1"
QUESTION = "How many nodes does this cluster have? One sentence, no investigation."
FOLLOW_UP = "Thanks. In one short sentence, what did you just tell me?"


class RecordingSlack:
    """The three Slack calls the orchestrator makes, recorded instead of sent."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.posts: list[dict] = []
        self.updates: list[dict] = []
        self._ts = itertools.count(1)

    def chat_postMessage(self, channel, thread_ts, text):  # noqa: N802 - Slack's name
        with self.lock:
            ts = f"ph.{next(self._ts)}"
            self.posts.append({"channel": channel, "thread_ts": thread_ts, "ts": ts,
                               "text": text})
        return {"ts": ts}

    def chat_update(self, channel, ts, text):
        with self.lock:
            self.updates.append({"channel": channel, "ts": ts, "text": text})
        return {"ts": ts}

    def reactions_add(self, channel, timestamp, name):
        return None

    def final_text(self, channel: str, thread_ts: str) -> str:
        """The latest text of the latest message posted in the thread."""
        with self.lock:
            mine = [p["ts"] for p in self.posts
                    if p["channel"] == channel and p["thread_ts"] == thread_ts]
            if not mine:
                return ""
            updates = [u["text"] for u in self.updates if u["ts"] == mine[-1]]
            first = next(p["text"] for p in self.posts if p["ts"] == mine[-1])
        return updates[-1] if updates else first


@dataclass
class Turn:
    text: str
    seconds: float
    session_id: str | None
    finished: bool


@dataclass
class Result:
    first: Turn
    follow_up: Turn
    failures: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.failures


def _turn(orch, slack: RecordingSlack, store, text: str, message_ts: str,
          timeout: float) -> Turn:
    started = time.time()
    worker = threading.Thread(target=orch.handle,
                              args=(slack, CHANNEL, THREAD, message_ts, text, "U_CHECK"),
                              daemon=True)
    worker.start()
    worker.join(timeout=timeout)
    session = store.get(CHANNEL, THREAD)
    return Turn(text=slack.final_text(CHANNEL, THREAD), seconds=time.time() - started,
                session_id=session.session_id if session else None,
                finished=not worker.is_alive())


def answered(turn: Turn) -> str | None:
    """Why a turn does not count as answered, or None."""
    if not turn.finished:
        return "did not finish in time"
    if not turn.text.strip():
        return "posted nothing"
    if turn.text.startswith(":warning:"):
        return f"answered with a warning: {turn.text[:200]}"
    return None


def run(orch, store, slack: RecordingSlack | None = None, timeout: float = 600) -> Result:
    """Ask the question, then the follow-up in the same thread, and judge both."""
    slack = slack or RecordingSlack()
    first = _turn(orch, slack, store, QUESTION, THREAD, timeout)
    failures = [f"first turn {why}" for why in [answered(first)] if why]
    if failures:
        return Result(first, Turn("", 0.0, first.session_id, False), failures)
    follow_up = _turn(orch, slack, store, FOLLOW_UP, "check.2", timeout)
    failures += [f"follow-up {why}" for why in [answered(follow_up)] if why]
    if follow_up.session_id != first.session_id:
        failures.append(f"the follow-up went to session {follow_up.session_id}, "
                        f"not {first.session_id}")
    if not failures and follow_up.text == first.text:
        failures.append("the follow-up repeated the first answer")
    return Result(first, follow_up, failures)
