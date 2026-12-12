"""`k8srca sync` uses the environment .env names and never creates one (issue #61).

It used to create a new environment whenever retrieving the cached ID raised
anything, a network error included. The new environment left the key in .env
belonging to another one, which showed only as the poller's 403.
"""

from __future__ import annotations

from types import SimpleNamespace

import anthropic
import httpx2 as httpx
import pytest
from typer.testing import CliRunner

from k8srca import cli
from k8srca import sync as sync_mod
from k8srca.environments import EnvironmentConfigError
from k8srca.state import State


def api_error(cls, status):
    request = httpx.Request("GET", "https://api.anthropic.com/v1/environments/env_x")
    return cls(f"Error code: {status}", response=httpx.Response(status, request=request),
               body=None)


class Environments:
    """The control plane's environments endpoint. Creating one fails the test."""

    def __init__(self, result):
        self.result = result
        self.retrieved: list[str] = []

    def retrieve(self, environment_id):
        self.retrieved.append(environment_id)
        if isinstance(self.result, Exception):
            raise self.result
        return self.result

    def create(self, **_):
        pytest.fail("sync created an environment")


def client(result):
    return SimpleNamespace(beta=SimpleNamespace(environments=Environments(result)))


def env(id="env_x", name="k8srca", type="self_hosted", archived_at=None):
    return SimpleNamespace(id=id, name=name, config=SimpleNamespace(type=type),
                           archived_at=archived_at)


CFG = SimpleNamespace(environment=SimpleNamespace(type="self_hosted"))


class TestEnsureEnvironment:
    def test_it_returns_the_environment_env_names(self):
        lines = []
        c = client(env())
        assert sync_mod.ensure_environment(c, CFG, "env_x", "env_x", lines.append) == "env_x"
        assert c.beta.environments.retrieved == ["env_x"]
        assert "env_x" in lines[0] and "was" not in lines[0]

    def test_it_says_when_the_environment_changed_since_the_last_sync(self):
        lines = []
        sync_mod.ensure_environment(client(env()), CFG, "env_x", "env_old", lines.append)
        assert "was env_old" in lines[0]

    def test_not_found_says_to_create_one_in_the_console(self):
        with pytest.raises(EnvironmentConfigError, match="not found.*Console"):
            sync_mod.ensure_environment(client(api_error(anthropic.NotFoundError, 404)),
                                        CFG, "env_x", None, print)

    @pytest.mark.parametrize("error", [
        api_error(anthropic.InternalServerError, 500),
        api_error(anthropic.RateLimitError, 429),
        ConnectionError("network unreachable"),
    ])
    def test_any_other_failure_stops_rather_than_creating_one(self, error):
        with pytest.raises(EnvironmentConfigError, match="could not retrieve environment env_x"):
            sync_mod.ensure_environment(client(error), CFG, "env_x", "env_x", print)

    def test_an_archived_environment_is_refused(self):
        with pytest.raises(EnvironmentConfigError, match="archived"):
            sync_mod.ensure_environment(client(env(archived_at="2026-12-01T00:00:00Z")),
                                        CFG, "env_x", None, print)

    def test_an_environment_of_another_type_is_refused(self):
        with pytest.raises(EnvironmentConfigError, match="cloud.*self_hosted"):
            sync_mod.ensure_environment(client(env(type="cloud")), CFG, "env_x", None, print)


class TestSyncCommand:
    """The command stops before any control-plane write when .env cannot name the environment."""

    def invoke(self, tmp_path, monkeypatch, env_vars, dotenv=""):
        from k8srca import environments

        for name in ("ANTHROPIC_PROD_ENVIRONMENT_ID", "ANTHROPIC_PROD_ENVIRONMENT_KEY"):
            monkeypatch.delenv(name, raising=False)
        for name, value in env_vars.items():
            monkeypatch.setenv(name, value)
        environments.DOTENV.write_text(dotenv)
        monkeypatch.setattr(cli, "load_dotenv", lambda *a, **k: None)

        def no_planning(*_a, **_k):
            pytest.fail("sync went past the environment check")

        monkeypatch.setattr(sync_mod, "missing_skills", no_planning)
        return CliRunner().invoke(cli.app, ["sync", "--state", str(tmp_path / "state.json")])

    def test_a_missing_id_stops_it(self, tmp_path, monkeypatch):
        result = self.invoke(tmp_path, monkeypatch, {})
        assert result.exit_code == 2
        assert "ANTHROPIC_PROD_ENVIRONMENT_ID is not set" in result.output
        assert "Nothing in k8srca creates one" in " ".join(result.output.split())

    def test_an_old_name_in_env_stops_it(self, tmp_path, monkeypatch):
        result = self.invoke(tmp_path, monkeypatch, {"ANTHROPIC_PROD_ENVIRONMENT_ID": "env_x"},
                             dotenv="ANTHROPIC_ENVIRONMENT_KEY=k\n")
        assert result.exit_code == 2
        assert "ANTHROPIC_ENVIRONMENT_KEY -> ANTHROPIC_PROD_ENVIRONMENT_KEY" in " ".join(
            result.output.split())
        assert "env migrate" in result.output


def test_nothing_in_k8srca_creates_an_environment():
    """A search of the source, so a create call cannot come back in another module."""
    from pathlib import Path

    import k8srca

    root = Path(k8srca.__file__).parent
    offenders = [str(p.relative_to(root)) for p in root.rglob("*.py")
                 if "environments.create" in p.read_text()]
    assert offenders == []
