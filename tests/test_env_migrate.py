"""`k8srca env migrate` renames .env's environment variables to the production and test pairs (issue #61)."""

from __future__ import annotations

import stat

import pytest
from typer.testing import CliRunner

from k8srca import cli, envmigrate
from k8srca.state import State

OLD = """\
# --- Anthropic ---
ANTHROPIC_API_KEY=sk-ant-api
# Poller and sandbox only.
ANTHROPIC_ENVIRONMENT_KEY=sk-ant-oat01-prod

ANTHROPIC_TEST_ENVIRONMENT_KEY=sk-ant-oat01-test
K8SRCA_SCENARIO_ENVIRONMENT_ID=env_test
K8SRCA_SSH_HOST=localhost
"""


class TestPlan:
    def test_renames_in_place_and_adds_the_production_id_before_its_key(self):
        result = envmigrate.plan(OLD, state_environment="env_prod")
        assert not result.problems
        assert result.text == OLD.replace(
            "ANTHROPIC_ENVIRONMENT_KEY=sk-ant-oat01-prod",
            "ANTHROPIC_PROD_ENVIRONMENT_ID=env_prod\n"
            "ANTHROPIC_PROD_ENVIRONMENT_KEY=sk-ant-oat01-prod").replace(
            "K8SRCA_SCENARIO_ENVIRONMENT_ID=env_test", "ANTHROPIC_TEST_ENVIRONMENT_ID=env_test")
        assert result.prod_id == "env_prod" and result.prod_id_source == "state.json"
        assert len(result.changes) == 3

    def test_a_given_id_wins_over_state(self):
        result = envmigrate.plan(OLD, state_environment="env_state", given_prod_id="env_given")
        assert "ANTHROPIC_PROD_ENVIRONMENT_ID=env_given\n" in result.text
        assert result.prod_id_source == "--prod-environment-id"

    def test_comments_and_values_are_kept(self):
        text = "# ANTHROPIC_ENVIRONMENT_KEY is described here\nANTHROPIC_ENVIRONMENT_KEY=a=b\n"
        result = envmigrate.plan(text, state_environment="env_p")
        assert result.text.startswith("# ANTHROPIC_ENVIRONMENT_KEY is described here\n")
        assert "ANTHROPIC_PROD_ENVIRONMENT_KEY=a=b\n" in result.text

    def test_without_an_id_to_propose_it_renames_and_says_to_add_one(self):
        result = envmigrate.plan(OLD, state_environment=None)
        assert result.prod_id is None and "ANTHROPIC_PROD_ENVIRONMENT_ID" not in result.text
        assert result.needed and "Console" in result.notes[0]

    def test_an_id_already_set_is_left_alone(self):
        text = "ANTHROPIC_PROD_ENVIRONMENT_ID=env_mine\nANTHROPIC_ENVIRONMENT_KEY=k\n"
        result = envmigrate.plan(text, state_environment="env_state")
        assert result.prod_id is None
        assert result.text == "ANTHROPIC_PROD_ENVIRONMENT_ID=env_mine\n" \
                              "ANTHROPIC_PROD_ENVIRONMENT_KEY=k\n"

    def test_without_a_key_line_the_id_is_appended(self):
        result = envmigrate.plan("A=1", state_environment="env_p")
        assert result.text == "A=1\nANTHROPIC_PROD_ENVIRONMENT_ID=env_p\n"

    @pytest.mark.parametrize("old,new", sorted(envmigrate.RENAMED.items()))
    def test_an_old_and_a_new_name_together_is_refused(self, old, new):
        result = envmigrate.plan(f"{old}=a\n{new}=b\n", state_environment="env_p")
        assert result.problems and old in result.problems[0] and new in result.problems[0]

    def test_a_migrated_file_needs_nothing(self):
        once = envmigrate.plan(OLD, state_environment="env_prod").text
        again = envmigrate.plan(once, state_environment="env_prod")
        assert not again.needed and again.text == once


class TestCommand:
    def invoke(self, tmp_path, monkeypatch, *args, text=OLD, state_env="env_prod", input=None):
        dotenv = tmp_path / ".env"
        dotenv.write_text(text)
        dotenv.chmod(0o600)
        state = tmp_path / "state.json"
        State(environment_id=state_env).save(state)
        monkeypatch.setattr(cli, "load_dotenv", lambda *a, **k: None)
        monkeypatch.setattr(cli, "_describe_environment",
                            lambda env_id: f"{env_id}: name 'k8srca', created 2026-11-26")
        result = CliRunner().invoke(cli.app, ["env", "migrate", "--env-file", str(dotenv),
                                              "--state", str(state), *args], input=input)
        return result, dotenv

    def test_the_default_is_a_dry_run(self, tmp_path, monkeypatch):
        result, dotenv = self.invoke(tmp_path, monkeypatch)
        assert result.exit_code == 0, result.output
        assert "dry run" in result.output and "ANTHROPIC_PROD_ENVIRONMENT_KEY" in result.output
        assert dotenv.read_text() == OLD and not (tmp_path / ".env.bak").exists()

    def test_write_confirms_the_id_from_state_then_backs_up_and_writes(self, tmp_path,
                                                                       monkeypatch):
        result, dotenv = self.invoke(tmp_path, monkeypatch, "--write", input="y\n")
        assert result.exit_code == 0, result.output
        assert "created 2026-11-26" in result.output
        assert "ANTHROPIC_PROD_ENVIRONMENT_ID=env_prod" in dotenv.read_text()
        backup = tmp_path / ".env.bak"
        assert backup.read_text() == OLD
        assert stat.S_IMODE(backup.stat().st_mode) == 0o600

    def test_declining_writes_nothing(self, tmp_path, monkeypatch):
        result, dotenv = self.invoke(tmp_path, monkeypatch, "--write", input="n\n")
        assert result.exit_code == 1 and "--prod-environment-id" in result.output
        assert dotenv.read_text() == OLD and not (tmp_path / ".env.bak").exists()

    def test_a_given_id_needs_no_confirmation(self, tmp_path, monkeypatch):
        result, dotenv = self.invoke(tmp_path, monkeypatch, "--write",
                                     "--prod-environment-id", "env_given")
        assert result.exit_code == 0, result.output
        assert "ANTHROPIC_PROD_ENVIRONMENT_ID=env_given" in dotenv.read_text()

    def test_an_existing_backup_is_never_overwritten(self, tmp_path, monkeypatch):
        (tmp_path / ".env.bak").write_text("older backup")
        result, dotenv = self.invoke(tmp_path, monkeypatch, "--write", input="y\n")
        assert result.exit_code == 2 and "already exists" in result.output
        assert dotenv.read_text() == OLD
        assert (tmp_path / ".env.bak").read_text() == "older backup"

    def test_both_names_set_is_refused(self, tmp_path, monkeypatch):
        result, dotenv = self.invoke(
            tmp_path, monkeypatch, "--write",
            text="ANTHROPIC_ENVIRONMENT_KEY=a\nANTHROPIC_PROD_ENVIRONMENT_KEY=b\n")
        assert result.exit_code == 2 and "both" in result.output

    def test_nothing_to_migrate(self, tmp_path, monkeypatch):
        result, _ = self.invoke(tmp_path, monkeypatch, "--write",
                                text="ANTHROPIC_PROD_ENVIRONMENT_ID=env_p\n")
        assert result.exit_code == 0 and "nothing to migrate" in result.output
