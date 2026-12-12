"""`k8srca sync` — apply k8srca.yaml to the Anthropic control plane.

Design 001 §6. Agents are created once and thereafter *updated*: every update
produces a new immutable version, and sessions pin their version at creation,
so in-flight investigations keep the configuration they started with while new
sessions get the change. Recreating agents would forfeit that and accumulate
orphans.
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path

from anthropic import Anthropic

from . import tools as tools_mod
from .config import AgentConfig, Config
from .mcp_client import connect_all
from .state import AgentState, State


def git_rev() -> str | None:
    """Git SHA at sync time, recorded on each agent for provenance (003 §2.2)."""
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            capture_output=True, text=True, timeout=5, check=True,
        )
        dirty = subprocess.run(
            ["git", "status", "--porcelain"], capture_output=True, text=True, timeout=5,
        ).stdout.strip()
        return out.stdout.strip() + ("-dirty" if dirty else "")
    except Exception:  # noqa: BLE001 - provenance is best effort
        return None


@dataclass
class PlannedAgent:
    key: str
    cfg: AgentConfig
    tools: list[dict]
    manifest: str
    skills: list[dict]


def builtin_toolset(enabled: list[str]) -> dict:
    """Opt-in toolset: default off, then enable exactly what the agent needs.

    web_search / web_fetch are never enabled — cluster state is the source of
    truth, and those run on Anthropic's servers regardless of environment type,
    so disabling them per-tool is the only control that works (001 §8.3).
    """
    return {
        "type": "agent_toolset_20260401",
        "default_config": {"enabled": False},
        "configs": [{"name": name, "enabled": True} for name in enabled],
    }


async def plan(cfg: Config, uploaded: dict[str, Any] | None = None) -> dict[str, PlannedAgent]:
    """Resolve every agent's tool surface against the live MCP servers.

    Runs before any control-plane write, so a bad group name or an illegal
    schema fails before half the agents have been updated.
    """
    async with connect_all([s.for_host() for s in cfg.mcp]) as servers:
        per_server = {s.spec.name: tools_mod.declarations(s.tools, s.spec.prefix) for s in servers}
    tools_mod.check_collisions(per_server)

    planned: dict[str, PlannedAgent] = {}
    for key in cfg.sync_order():
        agent = cfg.agents[key]
        mcp_decls: list[dict] = []
        for server_name, group_name in agent.mcp_tools.items():
            spec = cfg.server(server_name)
            mcp_decls += tools_mod.select(
                per_server[server_name], spec.group(group_name), spec.prefix
            )
        planned[key] = PlannedAgent(
            key=key,
            cfg=agent,
            tools=[builtin_toolset(agent.builtin_tools), *mcp_decls],
            manifest=tools_mod.manifest_hash(mcp_decls),
            skills=resolve_skills(agent, uploaded),
        )
    return planned


def resolve_skills(agent: AgentConfig, uploaded: dict[str, Any] | None = None) -> list[dict]:
    """Skill references for the agent.

    **Version is deliberately "latest", not a pinned `skver_` id.** Pinning
    looks right and silently breaks skill delivery: the platform rewrites a
    pinned version into a numeric form when it snapshots the agent onto a
    session, and the skills endpoint rejects that form --

        GET /v1/skills/{id}/versions/1788915911927394
        400 invalid_request_error: Invalid version id

    The worker logs a warning and runs on without the skill, so the session
    succeeds and the agent simply has no knowledge base. Both `skver_` ids and
    "latest" are accepted directly by the API; only the substituted numeric is
    not, so "latest" is the form that survives the round trip.

    The cost is the determinism 003 §3.2 wanted -- a session's skill content is
    resolved when the session starts rather than fixed at sync. A pinned
    version that never arrives is worse than an unpinned one that does.
    """
    if not uploaded:
        return []
    refs = []
    for path in agent.skills:
        state = uploaded.get(path.name)
        if state is not None:
            refs.append({"type": "custom", "skill_id": state.skill_id, "version": "latest"})
    return refs


def missing_skills(cfg: Config) -> list[Path]:
    return [p for a in cfg.agents.values() for p in a.skills if not p.exists()]


def read_system_prompt(agent: AgentConfig) -> str | None:
    """The agent's system prompt, or None if it is still a placeholder.

    Placeholder files hold only an HTML comment. Sending that as a system
    prompt would be worse than sending nothing, so strip comments and treat a
    file with no remaining content as absent.
    """
    import re

    if not agent.system_prompt.exists():
        return None
    text = re.sub(r"<!--.*?-->", "", agent.system_prompt.read_text(), flags=re.DOTALL).strip()
    return text or None


def ensure_environment(client: Anthropic, cfg: Config, environment_id: str,
                       previous_id: str | None, log) -> str:
    """Check that the environment .env names exists, is usable, and is the configured type.

    Never creates one (issue #61). Creating one here used to follow any
    failure to retrieve the cached ID, a network error included, and the new
    environment left the key in .env belonging to another one.
    """
    import anthropic

    from .environments import PROD, EnvironmentConfigError

    try:
        env = client.beta.environments.retrieve(environment_id)
    except anthropic.NotFoundError as exc:
        raise EnvironmentConfigError(
            f"environment {environment_id} ({PROD.id_var}) was not found. Check the ID, or "
            f"create a self-hosted environment in the Anthropic Console (Environments) and "
            f"put its ID in .env as {PROD.id_var}.") from exc
    except Exception as exc:  # noqa: BLE001 - stop on anything; never fall back to creating
        raise EnvironmentConfigError(
            f"could not retrieve environment {environment_id}: {exc}") from exc
    if getattr(env, "archived_at", None):
        raise EnvironmentConfigError(
            f"environment {environment_id} ({PROD.id_var}) is archived. Create a self-hosted "
            f"environment in the Anthropic Console (Environments) and put its ID in .env as "
            f"{PROD.id_var}, with a key generated for it as {PROD.key_var}.")
    kind = getattr(getattr(env, "config", None), "type", None)
    if kind and kind != cfg.environment.type:
        raise EnvironmentConfigError(
            f"environment {environment_id} is {kind}, but k8srca.yaml expects "
            f"{cfg.environment.type}.")
    was = f", was {previous_id} in state.json" if previous_id and previous_id != env.id else ""
    log(f"environment  {env.id} ({getattr(env, 'name', '') or 'unnamed'}{was})")
    return env.id


def agent_payload(p: PlannedAgent, roster: list, rev: str | None) -> dict:
    body: dict = {
        "name": p.key,
        "model": p.cfg.model.to_api(),
        "tools": p.tools,
        "metadata": {"manifest": p.manifest, **({"config_rev": rev} if rev else {})},
    }
    body["description"] = p.cfg.description  # None clears it
    system = read_system_prompt(p.cfg)
    if system:
        body["system"] = system
    if p.skills:
        body["skills"] = p.skills
    if roster:
        body["multiagent"] = {"type": "coordinator", "agents": roster}
    return body


def ensure_agent(client: Anthropic, p: PlannedAgent, roster: list, state: State,
                 rev: str | None, log) -> AgentState:
    body = agent_payload(p, roster, rev)
    known = state.agents.get(p.key)

    if known:
        try:
            current = client.beta.agents.retrieve(known.id)
        except Exception:  # noqa: BLE001 - recorded id no longer resolves
            current = None
        if current is not None:
            # Optimistic concurrency: pass the version we believe is current so a
            # concurrent update is a 409 rather than a silent overwrite (001 §6).
            agent = client.beta.agents.update(known.id, version=current.version, **body)
            changed = "unchanged" if agent.version == current.version else f"v{current.version} -> v{agent.version}"
            log(f"agent        {p.key:20} {agent.id}  {changed}")
            return AgentState(id=agent.id, version=agent.version, manifest=p.manifest,
                              model=p.cfg.model.id)

    agent = client.beta.agents.create(**body)
    log(f"agent        {p.key:20} {agent.id}  created v{agent.version}")
    return AgentState(id=agent.id, version=agent.version, manifest=p.manifest,
                      model=p.cfg.model.id)


def resolve_roster(cfg: Config, key: str, state: State) -> list:
    """Map config roster entries to API roster entries.

    Specialists are synced first so their IDs exist by the time the coordinator
    references them. Entries pin the specialist's version at coordinator-save
    time, which is why updating a specialist re-saves the coordinator.
    """
    roster: list = []
    for member in cfg.agents[key].roster:
        if member == "self":
            roster.append({"type": "self"})
            continue
        resolved = state.agents.get(member)
        if resolved is None:
            raise RuntimeError(
                f"agent {key!r} rosters {member!r}, which has not been synced yet; "
                "this indicates a sync-order bug"
            )
        roster.append({"type": "agent", "id": resolved.id, "version": resolved.version})
    return roster


def upload_skills(client: Anthropic, cfg: Config, state: State, log) -> None:
    """Upload every configured skill bundle, recording ids and versions."""
    from .kb.skills import UploadedSkill, upload

    seen: set[Path] = set()
    for agent in cfg.agents.values():
        for path in agent.skills:
            if path in seen or not path.exists():
                continue
            seen.add(path)
            known = state.skills.get(path.name)
            prior = UploadedSkill(known.skill_id, known.version, known.digest) if known else None
            result = upload(client, path, prior, log)
            from .state import SkillState
            state.skills[path.name] = SkillState(result.skill_id, result.version, result.digest)
