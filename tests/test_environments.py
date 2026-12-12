"""The production and test environment pairs in .env, and the checks every command makes (issue #61)."""

from __future__ import annotations

from pathlib import Path

import pytest
from typer.testing import CliRunner

from k8srca import environments as envs
from k8srca.state import State

NAMES = ("ANTHROPIC_PROD_ENVIRONMENT_ID", "ANTHROPIC_PROD_ENVIRONMENT_KEY",
         "ANTHROPIC_TEST_ENVIRONMENT_ID", "ANTHROPIC_TEST_ENVIRONMENT_KEY")


@pytest.fixture
def clean(monkeypatch):
    for name in NAMES:
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


def flat(text: str) -> str:
    return " ".join(text.split())


class TestOldNames:
    def test_a_dotenv_with_only_current_names_passes(self):
        envs.DOTENV.write_text("# ANTHROPIC_ENVIRONMENT_KEY= in a comment is fine\n"
                               "ANTHROPIC_PROD_ENVIRONMENT_KEY=k\n")
        envs.require_current_names()

    def test_a_missing_dotenv_passes(self):
        envs.require_current_names(Path("/nonexistent/.env"))

    @pytest.mark.parametrize("old,new", sorted(envs.RENAMED.items()))
    def test_each_old_name_stops_and_names_its_replacement(self, old, new):
        envs.DOTENV.write_text(f"{old}=x\n")
        with pytest.raises(envs.EnvironmentConfigError) as exc:
            envs.require_current_names()
        assert f"{old} -> {new}" in str(exc.value) and "env migrate" in str(exc.value)

    def test_reading_an_id_checks_the_names_first(self, clean):
        clean.setenv("ANTHROPIC_TEST_ENVIRONMENT_ID", "env_test")
        envs.DOTENV.write_text("K8SRCA_SCENARIO_ENVIRONMENT_ID=env_test\n")
        with pytest.raises(envs.EnvironmentConfigError, match="replaced"):
            envs.environment_id(envs.TEST)


class TestPairs:
    def test_ids_and_keys_come_from_their_own_names(self, clean):
        for name in NAMES:
            clean.setenv(name, name.lower())
        assert envs.environment_id(envs.PROD) == "anthropic_prod_environment_id"
        assert envs.environment_key(envs.TEST, "env_t") == "anthropic_test_environment_key"

    @pytest.mark.parametrize("pair", [envs.PROD, envs.TEST])
    def test_a_missing_id_says_to_create_it_in_the_console(self, clean, pair):
        with pytest.raises(envs.EnvironmentConfigError) as exc:
            envs.environment_id(pair)
        message = str(exc.value)
        assert f"{pair.id_var} is not set" in message and "Anthropic Console" in message

    def test_the_test_id_message_says_it_must_not_be_production(self, clean):
        with pytest.raises(envs.EnvironmentConfigError, match="different environment"):
            envs.environment_id(envs.TEST)

    @pytest.mark.parametrize("pair", [envs.PROD, envs.TEST])
    def test_a_missing_key_names_the_environment_to_generate_it_for(self, clean, pair):
        clean.setenv(pair.key_var, "   ")
        with pytest.raises(envs.EnvironmentConfigError) as exc:
            envs.environment_key(pair, "env_abc")
        message = str(exc.value)
        assert f"{pair.key_var} is not set" in message
        assert "env_abc" in message and "Generate environment key" in message

    def test_the_sandbox_name_is_not_a_dotenv_name(self):
        assert envs.SANDBOX_KEY_VAR not in {p.key_var for p in envs.PAIRS.values()}
        assert envs.SANDBOX_KEY_VAR in envs.RENAMED


class TestState:
    def test_matching_state_passes(self):
        envs.check_state("env_a", "env_a", Path("state.json"))

    def test_no_sync_yet(self):
        with pytest.raises(envs.EnvironmentConfigError, match="k8srca sync"):
            envs.check_state("env_a", None, Path("state.json"))

    def test_a_different_environment_names_both(self):
        with pytest.raises(envs.EnvironmentConfigError) as exc:
            envs.check_state("env_new", "env_old", Path("state.json"))
        assert "env_new" in str(exc.value) and "env_old" in str(exc.value)

    def test_test_and_production_must_differ(self):
        envs.check_distinct("env_test", "env_prod", None)
        with pytest.raises(envs.EnvironmentConfigError, match="also the production"):
            envs.check_distinct("env_prod", None, "env_prod")


class TestStatus:
    def step(self, tmp_path, clean, state_env, **values):
        from k8srca.bringup import environment_step

        for name, value in values.items():
            clean.setenv(name, value)
        state = tmp_path / "state.json"
        State(environment_id=state_env).save(state)
        return environment_step(state)

    def test_ok_when_env_and_the_last_sync_agree(self, tmp_path, clean):
        step = self.step(tmp_path, clean, "env_p", ANTHROPIC_PROD_ENVIRONMENT_ID="env_p",
                         ANTHROPIC_PROD_ENVIRONMENT_KEY="k")
        assert step.ok and "env_p" in step.detail

    def test_down_when_the_key_is_missing(self, tmp_path, clean):
        step = self.step(tmp_path, clean, "env_p", ANTHROPIC_PROD_ENVIRONMENT_ID="env_p")
        assert not step.ok and "ANTHROPIC_PROD_ENVIRONMENT_KEY" in step.detail

    def test_down_when_they_disagree(self, tmp_path, clean):
        step = self.step(tmp_path, clean, "env_old", ANTHROPIC_PROD_ENVIRONMENT_ID="env_p",
                         ANTHROPIC_PROD_ENVIRONMENT_KEY="k")
        assert not step.ok and "env_old" in step.detail


class TestProductionSessions:
    """`slack run` and `session` create production sessions in the environment the last sync used."""

    @pytest.mark.parametrize("argv", [["slack", "run"], ["session", "hello"]])
    def test_they_stop_when_env_names_another_environment(self, tmp_path, clean, argv):
        from k8srca import cli

        clean.setattr(cli, "load_dotenv", lambda *a, **k: None)
        clean.setenv("ANTHROPIC_PROD_ENVIRONMENT_ID", "env_new")
        state = tmp_path / "state.json"
        State(environment_id="env_old").save(state)
        result = CliRunner().invoke(cli.app, [*argv, "--state", str(state)])
        assert result.exit_code == 2, result.output
        assert "env_new" in result.output and "env_old" in result.output


class TestTestRuns:
    """The scenario suite and the hold-out kit read the test pair, and stop before spending."""

    def setup(self, tmp_path, clean, state_env="env_prod", **values):
        import typer

        from k8srca import cli

        clean.setattr(cli, "load_dotenv", lambda *a, **k: None)
        for name, value in values.items():
            clean.setenv(name, value)
        state = tmp_path / "state.json"
        State(environment_id=state_env).save(state)
        try:
            return cli._suite_setup(cli.CONFIG.default, str(state)), None
        except typer.Exit as exc:
            return None, exc

    def test_a_missing_test_id_stops_the_run(self, tmp_path, clean, capsys):
        _, exc = self.setup(tmp_path, clean)
        assert exc is not None and exc.exit_code == 2
        assert "ANTHROPIC_TEST_ENVIRONMENT_ID is not set" in flat(capsys.readouterr().err)

    def test_a_missing_test_key_stops_the_run(self, tmp_path, clean, capsys):
        _, exc = self.setup(tmp_path, clean, ANTHROPIC_TEST_ENVIRONMENT_ID="env_test")
        assert exc is not None and exc.exit_code == 2
        assert "ANTHROPIC_TEST_ENVIRONMENT_KEY is not set" in flat(capsys.readouterr().err)

    def test_the_production_environment_is_refused(self, tmp_path, clean, capsys):
        _, exc = self.setup(tmp_path, clean, ANTHROPIC_TEST_ENVIRONMENT_ID="env_prod",
                            ANTHROPIC_TEST_ENVIRONMENT_KEY="k")
        assert exc is not None and exc.exit_code == 2
        assert "also the production environment" in flat(capsys.readouterr().err)

    def test_the_holdout_doctor_reports_the_test_pair(self, tmp_path, clean):
        from k8srca import cli

        clean.setattr(cli, "load_dotenv", lambda *a, **k: None)
        clean.setenv("ANTHROPIC_TEST_ENVIRONMENT_ID", "env_test")
        state = tmp_path / "state.json"
        State(environment_id="env_prod").save(state)
        result = CliRunner().invoke(cli.app, ["holdout", "doctor", "--root",
                                              str(tmp_path / "suite"), "--state", str(state)])
        output = flat(result.output)
        assert "test environment set" in output and "env_test" in output
        assert "ANTHROPIC_TEST_ENVIRONMENT_KEY is not set" in output
