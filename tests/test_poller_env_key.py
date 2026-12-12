"""`k8srca poller --environment prod|test` serves one .env pair, and stops when it cannot (issue #61).

The poller authenticates with the pair's key and hands the sandbox that key as
`ANTHROPIC_ENVIRONMENT_KEY`, the name `docker/spawn.sh` and the sandbox
entrypoint read. Unless the poller sets it from the pair it serves, the
container exits at once (empty) or authenticates with another environment's
key, and the session waits for a sandbox that never starts.
"""

from __future__ import annotations

import os

import anthropic
import httpx2 as httpx
from typer.testing import CliRunner

from k8srca import cli
from k8srca.state import State

PROD_ENV = {"ANTHROPIC_PROD_ENVIRONMENT_ID": "env_prod",
            "ANTHROPIC_PROD_ENVIRONMENT_KEY": "production-key"}
TEST_ENV = {"ANTHROPIC_TEST_ENVIRONMENT_ID": "env_test",
            "ANTHROPIC_TEST_ENVIRONMENT_KEY": "test-key"}
ALL_NAMES = ("ANTHROPIC_ENVIRONMENT_KEY", *PROD_ENV, *TEST_ENV)


def run_poller(tmp_path, monkeypatch, *args, env, state_env="env_prod", run=None):
    state = tmp_path / "state.json"
    State(environment_id=state_env).save(state)
    script = tmp_path / "spawn.sh"
    script.write_text("#!/bin/bash\n")

    for name in ALL_NAMES:
        monkeypatch.delenv(name, raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(cli, "load_dotenv", lambda *a, **k: None)
    monkeypatch.setattr("k8srca.sandbox.image_exists", lambda ref: True)
    monkeypatch.setattr("k8srca.runtime.write", lambda *a, **k: None)
    seen = {}

    def fake_run(client, env_id, cfg):
        seen.update(key=os.environ.get("ANTHROPIC_ENVIRONMENT_KEY"), env_id=env_id,
                    auth=client.auth_token)
        if run:
            run()

    monkeypatch.setattr("k8srca.worker.poller.run", fake_run)
    result = CliRunner().invoke(cli.app, ["poller", "--state", str(state),
                                          "--spawn", str(script),
                                          "--image", "k8srca/sandbox:test", *args])
    return result, seen


def test_production_is_the_default(tmp_path, monkeypatch):
    result, seen = run_poller(tmp_path, monkeypatch, env={**PROD_ENV, **TEST_ENV})
    assert result.exit_code == 0, result.output
    assert seen == {"key": "production-key", "env_id": "env_prod", "auth": "production-key"}


def test_the_test_pair_becomes_the_sandbox_environment_key(tmp_path, monkeypatch):
    result, seen = run_poller(tmp_path, monkeypatch, "--environment", "test",
                              env={**PROD_ENV, **TEST_ENV}, state_env="env_test")
    assert result.exit_code == 0, result.output
    assert seen == {"key": "test-key", "env_id": "env_test", "auth": "test-key"}


def test_it_replaces_whatever_the_sandbox_name_held(tmp_path, monkeypatch):
    result, seen = run_poller(tmp_path, monkeypatch, "--environment", "test",
                              env={**TEST_ENV, "ANTHROPIC_ENVIRONMENT_KEY": "stale-key"},
                              state_env="env_test")
    assert result.exit_code == 0, result.output
    assert seen["key"] == "test-key"


def test_an_unknown_environment_is_refused(tmp_path, monkeypatch):
    result, seen = run_poller(tmp_path, monkeypatch, "--environment", "staging", env=PROD_ENV)
    assert result.exit_code == 2 and "prod or test" in result.output
    assert not seen


def test_a_missing_id_says_to_create_one_in_the_console(tmp_path, monkeypatch):
    result, seen = run_poller(tmp_path, monkeypatch,
                              env={"ANTHROPIC_PROD_ENVIRONMENT_KEY": "production-key"})
    assert result.exit_code == 2
    assert "ANTHROPIC_PROD_ENVIRONMENT_ID is not set" in result.output
    assert "Console" in result.output and not seen


def test_a_missing_key_says_to_generate_one_for_that_environment(tmp_path, monkeypatch):
    result, seen = run_poller(tmp_path, monkeypatch,
                              env={"ANTHROPIC_PROD_ENVIRONMENT_ID": "env_prod"})
    assert result.exit_code == 2
    assert "ANTHROPIC_PROD_ENVIRONMENT_KEY is not set" in result.output
    assert "env_prod" in result.output and "Generate environment key" in result.output
    assert not seen


def test_it_stops_when_the_last_sync_used_another_environment(tmp_path, monkeypatch):
    result, seen = run_poller(tmp_path, monkeypatch, env=PROD_ENV, state_env="env_old")
    assert result.exit_code == 2
    assert "env_prod" in result.output and "env_old" in result.output
    assert "k8srca sync" in result.output and not seen


def test_it_stops_when_nothing_has_been_synced(tmp_path, monkeypatch):
    result, seen = run_poller(tmp_path, monkeypatch, env=PROD_ENV, state_env=None)
    assert result.exit_code == 2 and "k8srca sync" in result.output and not seen


def test_a_refused_key_says_which_environment_it_is_not_for(tmp_path, monkeypatch):
    """The 403 seen on 2026-12-11: a key generated for another environment."""
    def refuse():
        request = httpx.Request("GET", "https://api.anthropic.com/v1/environments/x/work/poll")
        response = httpx.Response(403, request=request)
        raise anthropic.PermissionDeniedError(
            "Error code: 403", response=response,
            body={"type": "error", "error": {"type": "permission_error",
                                             "message": "Token not authorized for this "
                                                        "environment"}})

    result, _ = run_poller(tmp_path, monkeypatch, env=PROD_ENV, run=refuse)
    assert result.exit_code == 2
    output = " ".join(result.output.split())
    assert "ANTHROPIC_PROD_ENVIRONMENT_KEY is not a key for environment env_prod" in output
    assert "Token not authorized for this environment" in output
    assert "Traceback" not in output
