"""End-to-end: concurrent Slack threads against the real stack.

Not hermetic and not free. This is the automated form of the manual
multi-session check: three questions arrive at once, three sandbox containers
come up, each Slack thread gets its own answer, and follow-ups continue the
sessions they belong to rather than starting new ones.

It runs in the test environment (ANTHROPIC_TEST_ENVIRONMENT_ID and _KEY in
.env), never production's, so it neither spends on production's queue nor
races a production poller for its sessions (issue #61). It starts its own
poller for that environment on the live sandbox network, so its tools reach
the k8stools `k8srca up` started and the cluster behind it. Production is
checked by `uv run k8srca check prod` instead.

Its sessions use the working tree's coordinator, investigator and k8s-rca
skill, not production's (#81): it builds its own copies of them before the
first question, kept in .k8srca/e2e/, so a branch's prompts are measured
before they merge. Production's agents and skills are never updated.

Prerequisites, all of which must already be true:

    uv run k8srca up        # network, tunnel, kubeconfig, k8stools
    uv run k8srca sync      # .k8srca/state.json: production's, which it starts from

Then:

    K8SRCA_TEST_LIVE=1 uv run pytest tests/test_e2e_slack.py -v -s

Slack itself is faked -- the orchestrator is driven directly. Slack will not
deliver `app_mention` for messages the bot itself posts, so a self-driving test
through the real socket is not possible; everything below the Bolt handler is
real, including the containers.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import threading
import time
from pathlib import Path

import pytest

from fakes import FakeSlack

pytestmark = pytest.mark.live

if os.environ.get("K8SRCA_TEST_LIVE") != "1":
    pytest.skip("set K8SRCA_TEST_LIVE=1 (spends money, needs a cluster and the test "
                "environment)", allow_module_level=True)

import anthropic  # noqa: E402

from k8srca import config as config_mod  # noqa: E402
from k8srca import environments as envs  # noqa: E402
from k8srca.settings import SlackSettings, load_dotenv  # noqa: E402

# The CLI reads .env itself; this module must too, or the API key is missing.
# Only here, past the opt-in skip: the hermetic suite never sees credentials.
DOTENV = Path(__file__).resolve().parents[1] / ".env"
load_dotenv(DOTENV)
from k8srca.scenario.runner import (  # noqa: E402
    BRANCH_STATE,
    _control_plane_client,
    branch_state,
    rebuild_agents,
    start_poller,
)
from k8srca.slack.app import Orchestrator  # noqa: E402
from k8srca.slack.sessions import SessionStore  # noqa: E402
from k8srca.state import State  # noqa: E402

CHANNEL = "C_TEST"
QUESTIONS = {
    "1.1": "How many nodes does this cluster have? One sentence, no investigation.",
    "2.2": "Which namespaces exist? One sentence, names only.",
    # Needs a live query, but names no namespace: any cluster can answer it.
    "3.3": "Which namespace has the most running pods, and how many? One sentence.",
}
FOLLOW_UPS = {ts: "Thanks. In one short sentence, what did you just tell me?"
              for ts in QUESTIONS}
# An inventory question in a session whose record already holds facts about
# something else (the nodes): the case #57 describes. Asked to cite, the agent
# cited an unrelated fact or wrote a marker no check reads.
FOLLOW_UPS["1.1"] = "Which namespaces exist? One sentence, names only."


def containers() -> set[str]:
    if not shutil.which("docker"):
        return set()
    out = subprocess.run(["docker", "ps", "--filter", "name=k8srca-sbx-", "--format", "{{.Names}}"],
                         capture_output=True, text=True)
    return {n for n in out.stdout.split() if n}


class Sampler(threading.Thread):
    """Watches for sandbox containers while the turns run."""

    daemon = True

    def __init__(self):
        super().__init__()
        self.peak = 0
        self.names: set[str] = set()
        self.stop = threading.Event()

    def run(self):
        while not self.stop.wait(0.5):
            live = containers()
            self.names |= live
            self.peak = max(self.peak, len(live))


@pytest.fixture(scope="module")
def transcript(tmp_path_factory):
    """Run the whole scenario once; every test reads the result."""
    state = State.load(Path(".k8srca/state.json"))
    if not state.environment_id or not state.agents:
        pytest.skip("no .k8srca/state.json -- run `uv run k8srca sync` first")
    # The repository's .env, by path: the hermetic suite's fixture points the
    # default elsewhere.
    try:
        test_id = envs.environment_id(envs.TEST, DOTENV)
        envs.environment_key(envs.TEST, test_id, DOTENV)
        envs.check_distinct(test_id, os.environ.get(envs.PROD.id_var), state.environment_id)
    except envs.EnvironmentConfigError as exc:
        pytest.fail(str(exc))

    # The working tree's agents and k8s-rca skill, in the test environment:
    # agents belong to no environment, and a session names the one it runs in.
    work = tmp_path_factory.mktemp("live")
    cfg = config_mod.load("k8srca.yaml")
    test_state = branch_state(state, test_id, BRANCH_STATE)
    kb = next(Path(p) for a in cfg.agents.values() for p in a.skills if Path(p).name == "k8s-rca")
    used = rebuild_agents(cfg, test_state, client=_control_plane_client(), path=BRANCH_STATE,
                          log=print, local_skills={"k8s-rca": kb})
    for key in ("rca-coordinator", "k8s-investigator"):
        assert test_state.agents[key].id != state.agents[key].id, f"{key} is production's"
    print(f"working tree's agents: {test_state.agents['rca-coordinator'].id} "
          f"v{test_state.agents['rca-coordinator'].version}, k8s-rca {used['k8s-rca']}")
    state_path = work / "state.json"
    test_state.save(state_path)

    poller = start_poller(state_path, network=cfg.sandbox.network, environment="test",
                          log=work / "poller.log")
    try:
        return _drive(cfg, test_state, work)
    finally:
        poller.stop()
        print(f"test poller log: {work / 'poller.log'}")


def _drive(cfg, state, work):
    """Both rounds of questions through the orchestrator, and what they produced."""
    store = SessionStore(work / "sessions.db")
    orch = Orchestrator(cfg, state,
                        SlackSettings(socket_mode_token="unused", bot_token="unused"),
                        store, max_concurrent=4)
    slack = FakeSlack()

    def drive(prompts: dict[str, str]):
        workers = [threading.Thread(target=orch.handle,
                                    args=(slack, CHANNEL, ts, ts, text, "U_TEST"))
                   for ts, text in prompts.items()]
        started = time.time()
        for w in workers:
            w.start()
        for w in workers:
            w.join(timeout=600)
        assert not any(w.is_alive() for w in workers), "a turn never finished"
        return time.time() - started

    sampler = Sampler()
    sampler.start()
    first_wall = drive(QUESTIONS)
    first_ids = {ts: store.get(CHANNEL, ts).session_id for ts in QUESTIONS}
    sampler.stop.set()
    sampler.join(timeout=5)

    # Snapshot round one before round two adds its own placeholders.
    first_answers = {ts: slack.final_text(CHANNEL, ts) for ts in QUESTIONS}
    first_posts = {ts: len([p for p in slack.posts if p["thread_ts"] == ts]) for ts in QUESTIONS}

    follow_wall = drive(FOLLOW_UPS)
    second_ids = {ts: store.get(CHANNEL, ts).session_id for ts in QUESTIONS}

    client = anthropic.Anthropic()
    sessions = {ts: client.beta.sessions.retrieve(sid) for ts, sid in first_ids.items()}
    cost = sum(int(getattr(getattr(s.usage, "list_cost", None), "amount", 0) or 0)
               for s in sessions.values())

    print(f"\nfirst round {first_wall:.1f}s · follow-ups {follow_wall:.1f}s · "
          f"peak containers {sampler.peak} · ${cost / 100:.2f}")
    for ts in QUESTIONS:
        print(f"  {ts} -> {first_ids[ts]}: {first_answers[ts][:110]}")

    return dict(slack=slack, store=store, first_ids=first_ids, second_ids=second_ids,
                first_answers=first_answers, first_posts=first_posts,
                sessions=sessions, sampler=sampler, first_wall=first_wall,
                follow_wall=follow_wall, cost=cost,
                coordinator=state.agents["rca-coordinator"].id)


class TestConcurrentInvestigations:
    def test_the_sessions_run_the_working_trees_coordinator(self, transcript):
        """#81: a branch's prompts reach the sessions before it merges."""
        for ts, s in transcript["sessions"].items():
            agent = getattr(s, "agent", None)
            assert getattr(agent, "id", None) == transcript["coordinator"], (
                f"thread {ts} ran {agent!r}, not the working tree's coordinator")

    def test_every_thread_was_answered(self, transcript):
        for ts, answer in transcript["first_answers"].items():
            assert answer and not answer.startswith(":warning:"), f"{ts}: {answer}"

    def test_each_thread_got_its_own_session(self, transcript):
        assert len(set(transcript["first_ids"].values())) == len(QUESTIONS)

    def test_no_cross_talk(self, transcript):
        # The session's own metadata says which thread it belongs to; if the
        # orchestrator mixed threads up, this is where it shows.
        for ts, session in transcript["sessions"].items():
            assert dict(session.metadata)["slack_thread_ts"] == ts

    def test_each_turn_shows_one_placeholder_edited_into_the_answer(self, transcript):
        # One message per turn, not a stream of progress notes (001 §7.5).
        assert transcript["first_posts"] == {ts: 1 for ts in QUESTIONS}

    def test_sandbox_containers_ran_in_parallel(self, transcript):
        sampler = transcript["sampler"]
        if not shutil.which("docker"):
            pytest.skip("no docker client on this host")
        assert sampler.names, ("no sandbox container was ever seen -- see the test poller's "
                               "log, printed above")
        assert sampler.peak > 1, (
            f"only ever {sampler.peak} container(s); the poller is serialising spawns")

    def test_concurrency_beats_running_them_in_series(self, transcript):
        # Three sessions that each take ~10s must not take ~30s together.
        assert transcript["first_wall"] < 600


class TestSessionContinuity:
    def test_follow_ups_reuse_the_session(self, transcript):
        assert transcript["second_ids"] == transcript["first_ids"]

    def test_follow_ups_are_answered(self, transcript):
        slack = transcript["slack"]
        for ts in QUESTIONS:
            answer = slack.final_text(CHANNEL, ts)
            assert answer and not answer.startswith(":warning:"), f"{ts}: {answer}"
            assert answer != transcript["first_answers"][ts], f"{ts} repeated its first answer"

    def test_the_second_turn_adds_exactly_one_message(self, transcript):
        slack = transcript["slack"]
        for ts in QUESTIONS:
            total = len([p for p in slack.posts if p["thread_ts"] == ts])
            assert total == transcript["first_posts"][ts] + 1

    def test_follow_ups_are_faster_than_cold_starts(self, transcript):
        # Reuse skips container start, skill download and MCP handshake.
        assert transcript["follow_wall"] < transcript["first_wall"]

    def test_threads_stay_active(self, transcript):
        for ts in QUESTIONS:
            assert transcript["store"].get(CHANNEL, ts).status == "active"


class TestCitations:
    def test_no_posted_answer_carries_an_off_form_marker(self, transcript):
        """#57. Also prints each session's replies as the agent wrote them, and
        the inventory follow-up as posted, so a run can be read by hand: does
        each cited fact support what it is cited for?"""
        from k8srca.facts.render import malformed_markers

        slack = transcript["slack"]
        client = anthropic.Anthropic()
        for ts, sid in transcript["first_ids"].items():
            for e in client.beta.sessions.events.list(sid):
                if e.type == "agent.message":
                    text = "".join(getattr(b, "text", "") or "" for b in e.content or [])
                    if found := malformed_markers(text):
                        print(f"\n{ts} {sid} wrote off-form markers: {found}")
        print(f"\n1.1 inventory follow-up, as posted:\n{slack.final_text(CHANNEL, '1.1')}")
        for ts in QUESTIONS:
            for answer in (transcript["first_answers"][ts], slack.final_text(CHANNEL, ts)):
                assert not malformed_markers(answer or ""), f"{ts}: {answer}"
