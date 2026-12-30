"""Running one scenario end to end (design 004 §7).

The agent runs exactly as it does in production -- same sandbox image, same
spawn script, same poller -- with one thing changed: the docker network. The
replay server is aliased `k8stools` on that network, so the sandbox resolves the
same hostname baked into its own k8srca.yaml and cannot tell the difference.

That is the reason the runner drives a real poller rather than the in-process
worker. The suite exists to measure reasoning, and measuring it on a code path
production never executes would answer a question nobody asked.

Scenario sessions run in their own *environment*. Sharing production's would let
whichever poller claimed a work item first serve it -- and the production poller
is wired to the live cluster, so a scenario could be answered from real state
and still look like it passed.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import os
import re
import threading
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from ..config import Config
from ..review import check
from ..state import State

log = logging.getLogger(__name__)
from .checks import CheckResult, run_all
from .grader import Grade, grade
from .model import ScenarioDir
from . import sources


class RunError(RuntimeError):
    pass


class BillingExhausted(RunError):
    """The account cannot pay for the rest of the suite.

    Distinguished from an ordinary failure because the response is different:
    every remaining run will fail the same way, so the suite stops rather than
    burning through its scenarios to collect identical errors. It surfaces two
    ways -- as a raised API error when a session is created, and as an error
    event inside a session that had already started -- and both are the same
    situation.
    """


#: Substrings that identify a billing failure across both shapes.
_BILLING_MARKERS = ("credit balance is too low", "billing_error")


def _is_billing(text: str) -> bool:
    low = (text or "").lower()
    return any(marker in low for marker in _BILLING_MARKERS)


@dataclass
class Run:
    """What one run of one scenario produced."""

    scenario_id: str
    answer: str
    tool_calls: list[str] = field(default_factory=list)
    usd: float = 0.0
    session_id: str = ""
    #: Digest of the cluster-architecture bundle this run actually used, and the
    #: capture it answered against. A baseline is only comparable to a run that
    #: saw the same world, so both travel with the result.
    skill_digest: str = ""
    #: Which form of the cluster-architecture skill it was (model.ARCHES).
    arch: str = "legacy"
    #: Skills this run took from the working tree instead of production
    #: (`--local-skill`), name -> digest. Their digests are also folded into
    #: `skill_digest`, so such a run is never diffed against a baseline as if
    #: only the agent had changed.
    local_skills: dict[str, str] = field(default_factory=dict)
    capture_captured_at: str = ""
    #: Digest of truth.yaml, so a rewritten rubric cannot be read as a change
    #: in the agent.
    truth_digest: str = ""
    setup_log: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    #: Why this run measured nothing, when it did not: its turn never finished
    #: (#2). Such a run is neither graded nor counted, so a lost stream cannot
    #: read as the agent getting everything wrong.
    invalid: str = ""
    checks: CheckResult | None = None
    grade: Grade | None = None
    #: What the host's check of the first answer found (review.Review), and
    #: that answer when a revision turn replaced it (007 §6.1).
    review: dict | None = None
    first_answer: str = ""
    #: Every message of every turn, narration included: what the agent said,
    #: kept apart from `answer`, which is only each turn's last message (#15).
    transcript: str = ""
    #: The answer as the agent wrote it, with fact markers, when `answer` is
    #: the rendered one a reader sees (010 §5.2).
    raw_answer: str = ""
    #: The answer graded once on the scenario's checklist (010 §7): the score
    #: (`met`, `listed`, `groups`, `missed`), the verdicts, and what pinned it.
    checklist: dict | None = None

    @property
    def passed(self) -> bool:
        """Deterministic checks only.

        The rubric dimensions are reported per-dimension rather than folded in
        here: 004 §6.4 wants pass rates against a baseline, not a pass/fail
        gate, because a scenario that gets the cause right and one rival's
        disposition wrong is a different signal from one that fabricated a pod.
        """
        return not self.errors and self.checks is not None and self.checks.passed


def scenario_state(state: State, environment_id: str, path: Path) -> State:
    """Per-scenario control-plane state, loaded from `path` if it exists.

    Production's agents and skills are inherited as defaults, then the pieces
    that describe *the cluster* are replaced per scenario. What is inherited and
    what is pinned is the whole design decision:

    * **cluster-architecture is pinned.** It describes the world the scenario
      replays. Left at production's it is a second observed read of the cluster
      from a different moment, and the agent silently reasons over two worlds.
    * **k8s-rca is inherited.** The knowledge base is the agent's *method*, and
      it is what the suite exists to measure -- S3's whole question is whether
      it beats the L0 floor. Pinning it would freeze the variable under test.
    * **Every agent with tools is rebuilt per scenario.** An agent's tool
      declarations are snapshotted from the k8stools it was synced against, and
      the sandbox refuses to run when they differ from the server it is given.
      Inherited from production, k8s-investigator carried production's
      k8stools surface into a replay of a newer one, and every session failed
      (ManifestMismatch). It is synced against the replay instead, like the
      coordinator.

    Pin what describes the world; leave free what constitutes the method.
    """
    existing = State.load(path) if path.exists() else State()

    # Scenario-scoped entries are *dropped* from the production base, not
    # overlaid on it. Overlaying leaves production's ids in place on the first
    # run, when the scenario file is empty -- and then the scenario publishes
    # its frozen cluster as a new version of the production skill, which every
    # agent references at "latest". The Slack bot starts answering from a
    # scenario's snapshot, and nothing anywhere reports an error.
    agents = {k: v for k, v in state.agents.items() if k not in SCENARIO_SCOPED_AGENTS}
    agents.update({k: v for k, v in existing.agents.items() if k in SCENARIO_SCOPED_AGENTS})
    skills = {k: v for k, v in state.skills.items() if k not in SCENARIO_SCOPED_SKILLS}
    skills.update({k: v for k, v in existing.skills.items() if k in SCENARIO_SCOPED_SKILLS})
    return State(environment_id=environment_id, agents=agents, skills=skills,
                 config_rev=state.config_rev)


#: Agents rebuilt per scenario: the coordinator because its skills are, and
#: both because their tools are declared from the scenario's own k8stools.
#: Specialists first, so the coordinator's roster can reference them.
SCENARIO_SCOPED_AGENTS = ("k8s-investigator", "rca-coordinator")
#: Skills pinned per scenario, because they describe the cluster.
SCENARIO_SCOPED_SKILLS = ("cluster-architecture",)


def upload_local_skill(name: str, source: Path, state: State, *, client: Any, path: Path,
                       log) -> str:
    """Publish a working-tree skill as this scenario's own copy, and use it.

    For measuring a change to a skill the scenario otherwise inherits from
    production (k8s-rca) before production has it. It gets its own skill
    object, recorded beside the scenario's state, never a new version of
    production's: agents reference skills at "latest", so a version added to
    production's would repoint the Slack bot at an unmeasured change. The next
    run without `--local-skill` inherits production's again. Returns the digest.
    """
    from ..kb.skills import UploadedSkill, upload
    from ..state import SkillState

    records_path = path.with_name("local-skills.json")
    records = json.loads(records_path.read_text()) if records_path.exists() else {}
    known = records.get(name)
    prior = UploadedSkill(known["skill_id"], known["version"], known["digest"]) if known else None
    uploaded = upload(client, source, prior, log)
    records[name] = {"skill_id": uploaded.skill_id, "version": uploaded.version,
                     "digest": uploaded.digest, "source": str(source)}
    records_path.parent.mkdir(parents=True, exist_ok=True)
    records_path.write_text(json.dumps(records, indent=2, sort_keys=True) + "\n")
    state.skills[name] = SkillState(uploaded.skill_id, uploaded.version, uploaded.digest)
    return uploaded.digest


def sync_scenario_agent(sd: ScenarioDir, cfg: Config, state: State, *,
                        client: Any, path: Path, log,
                        local_skills: dict[str, Path] | None = None) -> dict[str, str]:
    """Upload the scenario's pinned skill and point its own agent at it.

    The scenario gets its own skill object rather than a new version of
    production's: agents reference skills at "latest" (sync.py resolve_skills),
    so publishing the scenario's frozen cluster as a new version of the
    production skill would repoint the Slack bot at it.
    """
    sd.ensure_data()
    if not sd.skill_dir.exists():
        how = (f"Build it from the capture: k8srca scenario build-wiki {sd.scenario.id}"
               if sd.arch == "wiki" else
               "Re-record it: the agent reads that skill as a second view of the "
               "cluster, and an unpinned one describes a different moment than the capture.")
        raise RunError(f"{sd.scenario.id} pins no {sd.arch} cluster-architecture skill "
                       f"({sd.skill_dir} missing). {how}")
    sd.check_truth_is_current()
    return sync_agent(sd.skill_dir, cfg, state, client=client, path=path, log=log,
                      local_skills=local_skills)


def sync_agent(skill_dir: Path, cfg: Config, state: State, *,
               client: Any, path: Path, log,
               local_skills: dict[str, Path] | None = None) -> dict[str, str]:
    """Upload `skill_dir` as the pinned cluster-architecture skill and rebuild the
    scoped agents against it, saving the state at `path`.

    The part of `sync_scenario_agent` that needs no scenario: anything with a
    skill directory and a state file can use it (design 014 §3.8).
    """
    import asyncio

    from ..kb.skills import UploadedSkill, upload
    from ..sync import ensure_agent, git_rev, plan, resolve_roster

    # None on the first run, so a *new* skill object is created rather than a
    # version being added to production's.
    known = state.skills.get("cluster-architecture")
    prior = UploadedSkill(known.skill_id, known.version, known.digest) if known else None
    uploaded = upload(client, skill_dir, prior, log)

    from ..state import SkillState

    state.skills["cluster-architecture"] = SkillState(
        uploaded.skill_id, uploaded.version, uploaded.digest)
    return rebuild_agents(cfg, state, client=client, path=path, log=log,
                          local_skills=local_skills)


def rebuild_agents(cfg: Config, state: State, *, client: Any, path: Path, log,
                   local_skills: dict[str, Path] | None = None) -> dict[str, str]:
    """Upload `local_skills` as this state's own copies, rebuild the scoped
    agents from the working tree's prompts against them, and save the state at
    `path`. Returns each local skill's digest.

    `state` must already hold its own agents or none of them
    (`scenario_state`, `branch_state`): an agent it inherited from
    production would be updated in place, and the Slack bot with it.
    """
    import asyncio

    from ..sync import ensure_agent, git_rev, plan, resolve_roster

    used = {name: upload_local_skill(name, source, state, client=client, path=path, log=log)
            for name, source in sorted((local_skills or {}).items())}

    planned = asyncio.run(plan(cfg, state.skills))
    for key in [k for k in SCENARIO_SCOPED_AGENTS if k in planned]:
        roster = resolve_roster(cfg, key, state)
        state.agents[key] = ensure_agent(client, planned[key], roster, state, git_rev(), log)
    state.save(path)
    return used


#: Where the end-to-end test keeps the agents and skill it builds from the
#: working tree (#81), so each run updates its own objects rather than making
#: new ones. Never production's: `branch_state` drops those.
BRANCH_STATE = Path(".k8srca/e2e/state.json")


def branch_state(state: State, environment_id: str, path: Path) -> State:
    """Production's state with the agents this working tree builds (#81).

    The end-to-end test asks the live cluster, so unlike a scenario it keeps
    production's cluster-architecture skill. The coordinator and investigator
    are its own, loaded from `path` when an earlier run made them: their
    prompts are what a branch changes, and an agent inherited from production
    would be updated in place by `rebuild_agents`. A local skill is put in by
    `rebuild_agents` too, as its own skill object.

    A stored agent whose id is one of production's is dropped too, whatever
    file it came from: `rebuild_agents` would update it in place, before the
    test could notice it was production's.
    """
    existing = State.load(path) if path.exists() else State()
    prod_ids = {v.id for v in state.agents.values()}
    agents = {k: v for k, v in state.agents.items() if k not in SCENARIO_SCOPED_AGENTS}
    agents.update({k: v for k, v in existing.agents.items()
                   if k in SCENARIO_SCOPED_AGENTS and v.id not in prod_ids})
    return State(environment_id=environment_id, agents=agents, skills=dict(state.skills),
                 config_rev=state.config_rev)


@dataclass
class Poller:
    process: subprocess.Popen
    log: Path

    def stop(self) -> None:
        self.process.terminate()
        try:
            self.process.wait(timeout=20)
        except subprocess.TimeoutExpired:
            self.process.kill()


def start_poller(state_path: Path, *, network: str, log: Path,
                 environment: str = "test", sandbox_image: str | None = None,
                 env: dict[str, str] | None = None) -> Poller:
    """Run `k8srca poller` against the test environment and the given network.

    `environment` names the pair in .env the poller serves (issue #61). The
    state at `state_path` must record that pair's environment ID: the poller
    refuses to serve one .env does not name.

    `sandbox_image` is passed explicitly rather than left for the poller to
    derive. The tag is a hash of the working tree, the poller is a fresh
    subprocess per run, and a suite takes tens of minutes -- so a commit or an
    edit part-way through moves the tag and every later run dies on an image
    that was never built. That is how an n=3 run came back with one result.
    """
    log.parent.mkdir(parents=True, exist_ok=True)
    handle = log.open("wb")
    argv = ["uv", "run", "k8srca", "poller", "--state", str(state_path),
            "--network", network, "--environment", environment]
    if sandbox_image:
        argv += ["--image", sandbox_image]
    proc = subprocess.Popen(argv, stdout=handle, stderr=subprocess.STDOUT,
                            env={**os.environ, **(env or {})})
    deadline = time.time() + 45
    while time.time() < deadline:
        if proc.poll() is not None:
            raise RunError(f"scenario poller exited immediately:\n"
                           f"{log.read_text()[-600:]}")
        if "poller_start" in _read(log):
            return Poller(proc, log)
        time.sleep(0.4)
    proc.kill()
    raise RunError(f"scenario poller did not start:\n{_read(log)[-600:]}")


def _read(path: Path) -> str:
    try:
        return path.read_text(errors="replace")
    except OSError:
        return ""


#: Retries for control-plane calls (skill and agent sync before each run).
#:
#: The SDK default of 2 gives up after about 1.5s. Twice in one day a 503
#: "Overloaded" on agent sync crashed a whole batch before its first session,
#: and fifteen minutes later the same call succeeded. The SDK's backoff doubles
#: from 0.5s to a cap of 8s, so 25 retries waits about 2-3 minutes in all
#: (jitter shortens each wait by up to a quarter) and honours a `retry-after` of
#: up to 60s. Nothing is spent while it waits -- no session exists yet.
CONTROL_PLANE_MAX_RETRIES = 25


def _control_plane_client() -> Any:
    """An API-key client, for writes the environment key cannot make.

    Creating skills and agents is control-plane work and needs the org key. The
    poller still gets only the environment key -- the split in 001 §3.1 is about
    what sits on the host running agent-authored bash, and this does not.
    """
    import os

    from anthropic import Anthropic

    return Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"],
                     max_retries=CONTROL_PLANE_MAX_RETRIES)


def _spend_usd(session: Any) -> float:
    """What one session cost, in dollars.

    The API reports `usage.list_cost` as {amount, currency} with `amount` in
    *minor units* as a string -- "25" is $0.25, not $25. Reading it as dollars
    would understate every run by 100x and make the budget check decorative.
    """
    usage = getattr(session, "usage", None)
    cost = getattr(usage, "list_cost", None) if usage is not None else None
    amount = getattr(cost, "amount", None) if cost is not None else None
    if amount is None:
        return 0.0
    try:
        return float(amount) / 100.0
    except (TypeError, ValueError):
        return 0.0


def _against_replay(cfg: Config, host_url: str) -> Config:
    """`cfg` with its k8stools server read, from the host, at the replay.

    Only the host-side address changes: the agent's tools still name the
    server the sandbox reaches (`k8stools` on the scenario network).
    """
    server = cfg.mcp[0].model_copy(update={"sync_url": host_url})
    if server.host_url() != host_url:
        raise RunError(f"the {server.name} MCP server's host URL is overridden "
                       f"({server.host_url()}), so the scenario agent would be planned "
                       f"against it, not the replay; unset the override")
    return cfg.model_copy(update={"mcp": [server, *cfg.mcp[1:]]})


def _consume_turn(client: Any, session_id: str, stream: Any, run: "Run", **where):
    """One turn, marking the run invalid if it never finished (#2)."""
    from ..session import StreamEnded, Turn, consume, turn_events

    from ..session import DROPPED

    try:
        turn = consume(turn_events(client, session_id, stream,
                                   abort=lambda: bool(run.invalid), **where))
    except (StreamEnded, *DROPPED) as exc:
        run.invalid = run.invalid or f"incomplete turn: {exc}"
        return Turn()
    if not turn.complete and not turn.errors:
        run.invalid = f"incomplete turn: stopped at {turn.stop_reason or 'no idle event'}"
    return turn


#: How long one run's session may take, both turns together. The slowest first
#: turn on record took 26 minutes; past this, the run is invalid, not slow.
SESSION_DEADLINE_S = 45 * 60
#: After interrupting, how long the session gets to go idle before the stream
#: is closed under it.
INTERRUPT_GRACE_S = 60


class Watchdog:
    """Ends a run that cannot finish, instead of waiting for it forever.

    A sandbox that fails (the poller logs `sandbox_failed`, or `container_exit`
    with a non-zero code when the container never got as far as logging) leaves
    the session waiting on tool results nothing will send, and the stream waits with it: a
    single run hung for over 25 minutes this way. On a failed sandbox, or past
    the deadline, the run is marked invalid, the session is interrupted, and if
    it still has not gone idle after a grace period the stream is closed.
    """

    def __init__(self, client: Any, session_id: str, run: "Run", poller_log: Path, *,
                 deadline_s: float = SESSION_DEADLINE_S, grace_s: float = INTERRUPT_GRACE_S,
                 poll_s: float = 5.0):
        self.client, self.session_id, self.run = client, session_id, run
        self.poller_log, self.deadline_s, self.grace_s, self.poll_s = \
            poller_log, deadline_s, grace_s, poll_s
        self.stream: Any = None          # the stream currently being read
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._watch, daemon=True)

    def __enter__(self) -> "Watchdog":
        self._thread.start()
        return self

    def __exit__(self, *exc) -> None:
        self._stop.set()
        self._thread.join(timeout=self.poll_s * 2)

    def reason(self, elapsed: float) -> str | None:
        try:
            text = self.poller_log.read_text()
        except OSError:
            text = ""
        m = re.search(rf"sandbox_failed session={re.escape(self.session_id)} ([^\"\n]*)", text)
        if m:
            return f"sandbox failed: {m.group(1)}"
        # A container that exits non-zero before its own logging starts (the spawn
        # script refusing to run, for one) never writes `sandbox_failed`; without
        # this the session waited out the whole deadline for a sandbox that was gone.
        m = re.search(rf'"event": "container_exit", "session": "{re.escape(self.session_id)}", '
                      rf'"work": "[^"]*", "code": (\d+)', text)
        if m and m.group(1) != "0":
            return f"sandbox container exited with code {m.group(1)}"
        if elapsed > self.deadline_s:
            return f"no answer within {self.deadline_s / 60:.0f} minutes"
        return None

    def _watch(self) -> None:
        start = time.monotonic()
        while not self._stop.wait(self.poll_s):
            why = self.reason(time.monotonic() - start)
            if why is None:
                continue
            self.run.invalid = why
            log.warning("abandoning session %s: %s", self.session_id, why)
            _interrupt(self.client, self.session_id)
            if not self._stop.wait(self.grace_s) and self.stream is not None:
                try:
                    self.stream.close()
                except Exception:  # noqa: BLE001 - closing is the last resort
                    pass
            return


def _interrupt(client: Any, session_id: str) -> None:
    """Stop an abandoned session, so the next run's poller -- same environment --
    does not go on serving its tool calls and then tear its tools away."""
    try:
        client.beta.sessions.events.send(session_id=session_id,
                                         events=[{"type": "user.interrupt"}])
    except Exception:  # noqa: BLE001 - best effort; the run is already invalid
        log.warning("could not interrupt abandoned session %s", session_id)


def _join(*texts: str) -> str:
    """Texts in order, blank-line separated, skipping empty ones."""
    return "\n\n".join(t for t in texts if t)


def _revise(client: Any, session_id: str, run: "Run", watchdog: "Watchdog", review) -> None:
    """The revision turn, when the host's check found something: the revised
    answer replaces the first, which the run keeps for comparison."""
    from ..session import sent_event_id

    run.review = review.as_dict()
    if not review.prompt:
        return
    with client.beta.sessions.events.stream(session_id=session_id) as stream:
        watchdog.stream = stream
        sent = client.beta.sessions.events.send(
            session_id=session_id,
            events=[{"type": "user.message",
                     "content": [{"type": "text", "text": review.prompt}]}])
        nxt = _consume_turn(client, session_id, stream, run, after=sent_event_id(sent))
    run.tool_calls += list(nxt.tool_calls)
    run.errors += list(nxt.errors)
    run.transcript = _join(run.transcript, nxt.transcript)
    # A revision that does not finish leaves the first answer, as in Slack.
    if nxt.answer and not run.invalid:
        run.first_answer, run.answer = run.answer, nxt.answer


def run_session(client: Any, cfg: Config, state: State, question: str, run: "Run", *,
                poller_log: Path, title: str, metadata: dict[str, str] | None = None,
                follow_up: str | None = None) -> "Run":
    """One session on `question`, read through to its answer, recorded on `run`.

    Everything `run_once` does between starting a poller and grading: create
    the session, read its first turn, the host's check and revision turn, the
    follow-up, the facts rendering and the spend. It knows nothing of scenarios
    -- no truth, capture or checklist -- so a live exam can run the agent the
    same way the suite does (design 014 §3.8). The caller owns the poller, and
    `state` is the control-plane state the agent was synced into.
    """
    from ..session import create, sent_event_id

    try:
        session = create(client, cfg, state, question, title=title,
                         metadata=metadata or {})
    except Exception as exc:  # noqa: BLE001 - re-raised unless billing
        if _is_billing(str(exc)):
            raise BillingExhausted(
                "could not start a session: the account is out of credits"
            ) from exc
        raise
    run.session_id = session.id
    with Watchdog(client, session.id, run, poller_log) as watchdog:
        # initial_events already started the run; just read it.
        with client.beta.sessions.events.stream(session_id=session.id) as stream:
            watchdog.stream = stream
            turn = _consume_turn(client, session.id, stream, run, from_start=True)
        run.answer = turn.answer or ""
        run.transcript = turn.transcript
        run.tool_calls = list(turn.tool_calls)
        run.errors = list(turn.errors)
        for err in run.errors:
            if _is_billing(str(err)):
                raise BillingExhausted(
                    "the session stopped because the account is out of credits; "
                    "the remaining runs would fail the same way"
                )

        if (cfg.review.completeness or cfg.review.answer
                or cfg.review.light_reviewer) \
                and turn.ok and not run.invalid:
            review = check(run.answer, cfg.sandbox.workspaces_dir() / session.id,
                           session.id, cfg.review, client)
            if review is None:
                log.warning("review skipped for %s: its workspace is not on this host",
                            session.id)
            else:
                _revise(client, session.id, run, watchdog, review)

        if follow_up and turn.ok and not run.invalid:
            # Stream before send (001 §7.2): the stream only carries events
            # emitted after it opens, so sending first loses the whole turn
            # and the follow-up silently reads as an empty answer.
            with client.beta.sessions.events.stream(session_id=session.id) as stream:
                watchdog.stream = stream
                sent = client.beta.sessions.events.send(
                    session_id=session.id,
                    events=[{"type": "user.message",
                             "content": [{"type": "text", "text": follow_up}]}],
                )
                nxt = _consume_turn(client, session.id, stream, run,
                                    after=sent_event_id(sent))
            # The follow-up's answer, appended to the first: graded together.
            run.answer = _join(run.answer, nxt.answer or "")
            run.transcript = _join(run.transcript, nxt.transcript)
            run.tool_calls += list(nxt.tool_calls)
            run.errors += list(nxt.errors)

        if cfg.facts.enabled and run.answer:
            from ..facts.render import render_workspace

            run.raw_answer = run.answer
            run.answer = render_workspace(run.answer,
                                          cfg.sandbox.workspaces_dir() / session.id)

        run.usd = _spend_usd(client.beta.sessions.retrieve(session_id=session.id))
        if run.invalid:
            _interrupt(client, session.id)
    return run


def run_once(sd: ScenarioDir, cfg: Config, state: State, *, environment_id: str,
             image: str, workdir: Path,
             sandbox_image: str | None = None,
             grader_model: str | None = None, grades: int | None = None,
             local_skills: dict[str, Path] | None = None, rubric: bool = False) -> Run:
    """Stand up the sources, run the agent once, grade deterministically."""
    from anthropic import Anthropic

    sd.check_truth_is_current()

    api_key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if not api_key:
        raise RunError("ANTHROPIC_API_KEY is not set; the runner creates sessions")
    from ..environments import TEST
    if not os.environ.get(TEST.key_var, "").strip():
        raise RunError(f"{TEST.key_var} is not set; the scenario poller needs it")
    if environment_id == state.environment_id:
        raise RunError(
            "the scenario environment is the production environment; the "
            "production poller would claim these sessions and answer them from "
            "the live cluster"
        )

    src = sd.scenario.sources.k8stools
    scenario_dir = workdir / sd.scenario.id
    scenario_dir.mkdir(parents=True, exist_ok=True)
    state_path = scenario_dir / "state.json"

    lines: list[str] = []
    with contextlib.ExitStack() as stack:
        rp = stack.enter_context(sources.replay(sd.capture_path, image, clock=src.clock))
        # A scenario with a metrics capture gets the metrics server the config
        # declares, pointed at its replay, and the poller turns it on in the
        # sandbox (009 §5). One without one declares no prometheus capability,
        # as a deployment without Prometheus must not.
        metrics_env: dict[str, str] = {}
        if sd.metrics_path is not None:
            if cfg.metrics is None:
                raise RunError(f"{sd.scenario.id} replays metrics, but k8srca.yaml "
                               f"declares no metrics server")
            om = sources.ensure_metrics(sd.metrics_path, sd.truth.capture.metrics.digest)
            mr = stack.enter_context(sources.metrics_replay(
                om, sd.metrics_end(), manifest=sd.metrics_manifest()))
            cfg = cfg.with_metrics(sync_url=mr.host_url)
            metrics_env = {"K8SRCA_METRICS": "1"}
            lines.append(f"metrics replay: shifted {mr.shift / 86400:.1f}d to end now")
        # The scenario's own skill and agent, published before anything runs:
        # the session snapshots the agent at creation, so a late upload is a
        # session answering from the previous scenario's cluster. Its tools are
        # declared from the replayed k8stools -- the version under test -- not
        # production's container: planned against production, a tool newer
        # than production's k8stools could never be measured before it shipped.
        scoped = scenario_state(state, environment_id, state_path)
        used = sync_scenario_agent(sd, _against_replay(cfg, rp.host_url), scoped,
                                   client=_control_plane_client(), path=state_path,
                                   log=lines.append, local_skills=local_skills)
        # The legacy digest stays bare, so runs compare with baselines recorded
        # before there was a choice; any other form says which it is.
        run = Run(scenario_id=sd.scenario.id, answer="", local_skills=used, arch=sd.arch,
                  skill_digest=("" if sd.arch == "legacy" else f"{sd.arch}:")
                  + (sd.skill_sha() or "")
                  + "".join(f"+{name}:{digest}" for name, digest in sorted(used.items())),
                  capture_captured_at=sd.truth.capture.captured_at,
                  truth_digest=sd.truth_sha())
        run.setup_log = lines

        poller = start_poller(state_path, network=sources.NETWORK,
                              log=scenario_dir / "poller.log",
                              sandbox_image=sandbox_image, env=metrics_env)
        try:
            client = Anthropic(api_key=api_key)
            run_session(client, cfg, scoped, sd.scenario.question, run,
                        poller_log=scenario_dir / "poller.log",
                        title=f"scenario:{sd.scenario.id}",
                        metadata={"k8srca_scenario": sd.scenario.id},
                        follow_up=sd.scenario.follow_up)
        finally:
            poller.stop()

    if run.invalid:
        return run
    run.checks = run_all(sd, run.answer, run.tool_calls, len(run.tool_calls), run.usd)
    checklist = sd.checklist()
    if run.answer.strip() and checklist is not None:
        # The checklist is the measurement (010 §7); the rubric grader is opt-in.
        try:
            run.checklist = grade_checklist(sd, checklist, run.answer, client)
        except Exception as exc:  # noqa: BLE001
            if not _is_billing(str(exc)):
                raise
            run.errors.append("not graded: the account's credit ran out while grading")
    if run.answer.strip() and (rubric or checklist is None):
        kwargs = {"model": grader_model} if grader_model else {}
        if grades:
            kwargs["grades"] = grades
        try:
            run.grade = grade(sd, run.answer, run.tool_calls, client=client, **kwargs)
        except Exception as exc:  # noqa: BLE001
            if not _is_billing(str(exc)):
                raise
            # The session is paid for; its answer must survive to be graded
            # later (`scenario regrade`). The next session creation stops the
            # suite, so nothing is lost by returning ungraded.
            run.errors.append("not graded: the account's credit ran out while grading")
    return run


def grade_checklist(sd: ScenarioDir, checklist: Any, answer: str, client: Any) -> dict:
    """One grading of `answer` on `checklist`, as a run keeps it."""
    from . import checklist as cl

    g = cl.grade(checklist, sd.scenario.question, answer, client=client)
    return {"score": cl.score(checklist, g), "verdicts": g.model_dump()["items"],
            "checklist_sha": cl.checklist_sha(sd.checklist_path),
            "grader_view": cl.grader_view(checklist),
            "grader": cl.apparatus_digest()}


def regrade(sd: ScenarioDir, record: dict, *, client: Any,
            grader_model: str | None = None, grades: int | None = None) -> Run:
    """A saved run, checked and graded again under the current apparatus.

    The agent's answer is what a session costs; grading it is a few cents. When
    the grader changes -- as it did when it was found not to see pod specs --
    re-grading the answers already paid for measures the same agent behaviour
    under the corrected instrument, which a fresh batch would not: it would
    also be a fresh sample.
    """
    run = _saved(sd, record)
    if run.invalid:
        return run
    run.checks = run_all(sd, run.answer, run.tool_calls, len(run.tool_calls), run.usd)
    if run.answer.strip():
        kwargs = {"model": grader_model} if grader_model else {}
        if grades:
            kwargs["grades"] = grades
        try:
            run.grade = grade(sd, run.answer, run.tool_calls, client=client, **kwargs)
        except Exception as exc:  # noqa: BLE001
            if _is_billing(str(exc)):
                raise BillingExhausted("the account's credit ran out while grading") from exc
            raise
    return run


class RescoreRefused(RunError):
    """Saved verdicts cannot be scored on the current checklist."""


def rescore(sd: ScenarioDir, record: dict, graded_view: str | None = None) -> Run:
    """A saved run's checklist verdicts scored again on the current checklist.

    No grader call. Only what the score reads of a checklist may have changed
    (`expect`, `group`, `diagnosis`): an item whose text the grader reads
    differs from what it graded would need a new grading, and is refused.
    `graded_view` is the grader view the verdicts were given on, for records
    saved before it was kept (`graded_view_from_git`).
    """
    from . import checklist as cl

    saved = record.get("checklist")
    if not saved:
        raise RescoreRefused(f"{record['scenario_id']}: the run was not graded on a checklist")
    checklist = sd.checklist()
    was = saved.get("grader_view") or graded_view
    now = cl.grader_view(checklist)
    if was != now:
        raise RescoreRefused(
            f"{record['scenario_id']}: the checklist's graded text changed since these "
            f"verdicts ({was or 'unknown'} vs {now}); grade again with `scenario checklist`")
    run = _saved(sd, record)
    if run.invalid:
        return run
    run.checks = run_all(sd, run.answer, run.tool_calls, len(run.tool_calls), run.usd)
    grading = cl.ChecklistGrade(items=saved["verdicts"])
    run.checklist = {"score": cl.score(checklist, grading), "verdicts": saved["verdicts"],
                     "checklist_sha": cl.checklist_sha(sd.checklist_path),
                     "grader_view": now, "grader": saved.get("grader", "")}
    return run


def graded_view_from_git(path: Path, sha: str) -> str | None:
    """The grader view of the committed version of `path` whose sha is `sha`,
    for verdicts saved before runs kept the view. None if no commit has it."""
    from . import checklist as cl

    top = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True,
                         text=True, check=False).stdout.strip()
    if not top:
        return None
    rel = os.path.relpath(path.resolve(), top)
    revs = subprocess.run(["git", "-C", top, "log", "--format=%H", "--", rel],
                          capture_output=True, text=True, check=False).stdout.split()
    for rev in revs:
        shown = subprocess.run(["git", "-C", top, "show", f"{rev}:{rel}"],
                               capture_output=True, check=False)
        if shown.returncode == 0 and hashlib.sha256(shown.stdout).hexdigest()[:16] == sha:
            return cl.grader_view(cl.Checklist.model_validate(yaml.safe_load(shown.stdout)))
    return None


def _saved(sd: ScenarioDir, record: dict) -> Run:
    """A saved run, as a Run to check and grade again."""
    return Run(scenario_id=record["scenario_id"], answer=record.get("answer", ""),
               tool_calls=list(record.get("tool_calls") or []), usd=record.get("usd", 0.0),
               session_id=record.get("session_id", ""), arch=sd.arch,
               skill_digest=record.get("skill_digest", ""),
               local_skills=dict(record.get("local_skills") or {}),
               capture_captured_at=sd.truth.capture.captured_at,
               truth_digest=sd.truth_sha(),
               errors=list(record.get("errors") or []),
               invalid=record.get("invalid", ""),
               review=record.get("review"), first_answer=record.get("first_answer", ""),
               raw_answer=record.get("raw_answer", ""),
               transcript=record.get("transcript", ""))
