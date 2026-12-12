"""The two Managed Agents environments, production and test, and the checks every command makes.

An environment is the work queue a session's tool calls go to. A poller claims
work from it with an environment key, which is valid for that one environment
only, so each environment's ID and key are set together in `.env`:

    ANTHROPIC_PROD_ENVIRONMENT_ID / ANTHROPIC_PROD_ENVIRONMENT_KEY
    ANTHROPIC_TEST_ENVIRONMENT_ID / ANTHROPIC_TEST_ENVIRONMENT_KEY

Nothing in k8srca creates an environment. One is created by a person in the
Anthropic Console, and every command that needs an ID or a key it cannot find
stops and says where to get it (issue #61). `sync` used to create one whenever
it could not retrieve the ID it had cached, and a network error was enough:
the new environment left the key in `.env` belonging to another one, and that
showed only as the poller's 403.

`.k8srca/state.json` keeps the ID the last `sync` used, as a cache. `.env` is
the authority: a process stops when the two disagree, rather than serve the
environment `.env` no longer names.

Inside the sandbox the key is still `ANTHROPIC_ENVIRONMENT_KEY`
(`SANDBOX_KEY_VAR`): `docker/spawn.sh` and the sandbox entrypoint read that
name, and the poller copies whichever key it was given into it.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

#: The name the sandbox reads its key from. Not a `.env` name.
SANDBOX_KEY_VAR = "ANTHROPIC_ENVIRONMENT_KEY"

#: Read at call time, so tests can point it elsewhere.
DOTENV = Path(".env")


@dataclass(frozen=True)
class Pair:
    name: str        # "prod" or "test", as `--environment` takes it
    purpose: str     # how messages describe it
    id_var: str
    key_var: str


PROD = Pair("prod", "production", "ANTHROPIC_PROD_ENVIRONMENT_ID",
            "ANTHROPIC_PROD_ENVIRONMENT_KEY")
TEST = Pair("test", "the test runs (scenario suite, hold-outs, end-to-end test)",
            "ANTHROPIC_TEST_ENVIRONMENT_ID", "ANTHROPIC_TEST_ENVIRONMENT_KEY")
PAIRS = {p.name: p for p in (PROD, TEST)}

#: Names `.env` used before issue #61, and what replaced each.
RENAMED = {
    "ANTHROPIC_ENVIRONMENT_KEY": PROD.key_var,
    "K8SRCA_SCENARIO_ENVIRONMENT_ID": TEST.id_var,
}


class EnvironmentConfigError(RuntimeError):
    """An environment is missing or misconfigured. The message says what to do."""


def dotenv_names(path: Path | None = None) -> list[str]:
    """The variable names assigned in a .env file, in order. Comments are ignored."""
    path = path or DOTENV
    if not path.exists():
        return []
    names = []
    for raw in path.read_text().splitlines():
        line = raw.strip()
        if line and not line.startswith("#") and "=" in line:
            names.append(line.partition("=")[0].strip())
    return names


def require_current_names(path: Path | None = None) -> None:
    """Stop when .env still uses a name issue #61 replaced.

    The old names are not read as a fallback, so a half-migrated .env cannot
    work by accident. Only the file is checked: the poller itself sets
    `ANTHROPIC_ENVIRONMENT_KEY` in its own environment for the spawn script.
    """
    path = path or DOTENV
    old = [name for name in dotenv_names(path) if name in RENAMED]
    if old:
        renames = ", ".join(f"{name} -> {RENAMED[name]}" for name in old)
        raise EnvironmentConfigError(
            f"{path} uses names that have been replaced: {renames}. "
            "Run `uv run k8srca env migrate` to see the change, then again with --write.")


def _value(name: str) -> str:
    return os.environ.get(name, "").strip()


def environment_id(pair: Pair, path: Path | None = None) -> str:
    """The pair's environment ID from .env, or stop saying how to create one."""
    require_current_names(path)
    value = _value(pair.id_var)
    if not value:
        extra = " It must be a different environment from production's." if pair is TEST else ""
        raise EnvironmentConfigError(
            f"{pair.id_var} is not set. Create a self-hosted environment for {pair.purpose} "
            f"in the Anthropic Console (Environments), then put its ID in .env as "
            f"{pair.id_var}.{extra} Nothing in k8srca creates one.")
    return value


def environment_key(pair: Pair, environment: str, path: Path | None = None) -> str:
    """The pair's environment key from .env, or stop saying how to generate one."""
    require_current_names(path)
    value = _value(pair.key_var)
    if not value:
        raise EnvironmentConfigError(
            f"{pair.key_var} is not set. In the Anthropic Console, open environment "
            f"{environment}, choose Generate environment key, and put the key in .env as "
            f"{pair.key_var}.")
    return value


def check_state(environment: str, state_environment: str | None, state_path: Path) -> None:
    """Stop when the last sync used a different environment from the one .env names."""
    if not state_environment:
        raise EnvironmentConfigError(
            f"{state_path} records no environment. Run `uv run k8srca sync`.")
    if state_environment != environment:
        raise EnvironmentConfigError(
            f".env names {environment}, but the last sync ({state_path}) used "
            f"{state_environment}. Run `uv run k8srca sync`.")


def check_distinct(test_environment: str, *others: str | None) -> None:
    """Stop when the test environment is production's.

    A production poller would claim the test sessions and answer them from
    the live cluster.
    """
    if test_environment in {o for o in others if o}:
        raise EnvironmentConfigError(
            f"{TEST.id_var} is {test_environment}, which is also the production environment. "
            "Create a separate environment for test runs in the Anthropic Console.")


def refused_message(pair: Pair, environment: str, detail: str) -> str:
    """What the poller says when the API refuses its key for the environment.

    A key cannot be checked against an environment without polling it, and a
    poll can claim real work, so this is where a mismatched pair shows.
    """
    return (f"{pair.key_var} is not a key for environment {environment}: the API refused it "
            f"({detail}). In the Anthropic Console, open {environment}, choose Generate "
            f"environment key, and put the key in .env as {pair.key_var}.")
