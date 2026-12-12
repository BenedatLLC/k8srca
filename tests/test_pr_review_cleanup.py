"""pr-review's cleanup script removes its own scratch directory and nothing else.

An agent runs `.agents/skills/pr-review/cleanup.sh` with a path it was told;
a mistaken or hostile path must be refused (issue #63).
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / ".agents/skills/pr-review/cleanup.sh"


def run(tmp_path: Path, *args: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "TMPDIR": str(tmp_path)}
    return subprocess.run(["bash", str(SCRIPT), *args], env=env,
                          capture_output=True, text=True)


def scratch(tmp_path: Path, name: str = "k8srca-pr-67.abc123") -> Path:
    d = tmp_path / name
    (d / "repo" / "src").mkdir(parents=True)
    (d / "review.json").write_text("{}")
    (d / ".k8srca-pr-review").touch()
    return d


def test_it_removes_the_scratch_directory(tmp_path):
    d = scratch(tmp_path)
    assert run(tmp_path, str(d)).returncode == 0
    assert not d.exists()


@pytest.mark.parametrize("args", [(), ("a", "b")])
def test_it_takes_exactly_one_path(tmp_path, args):
    d = scratch(tmp_path)
    assert run(tmp_path, *args).returncode != 0
    assert d.exists()


def test_extra_arguments_do_not_reach_rm(tmp_path):
    d = scratch(tmp_path)
    victim = tmp_path / "keep"
    victim.mkdir()
    assert run(tmp_path, str(d), str(victim)).returncode != 0
    assert d.exists() and victim.exists()


def test_it_refuses_a_directory_with_another_name(tmp_path):
    other = tmp_path / "project"
    other.mkdir()
    assert run(tmp_path, str(other)).returncode != 0
    assert other.exists()


def test_it_refuses_a_scratch_name_outside_tmpdir(tmp_path):
    nested = tmp_path / "deeper" / "k8srca-pr-1.abc"
    nested.mkdir(parents=True)
    assert run(tmp_path, str(nested)).returncode != 0
    assert nested.exists()


def test_it_refuses_a_symlink_and_leaves_its_target(tmp_path):
    target = tmp_path / "real"
    target.mkdir()
    (target / "file").write_text("x")
    link = tmp_path / "k8srca-pr-2.lnk"
    link.symlink_to(target)
    assert run(tmp_path, str(link)).returncode != 0
    assert (target / "file").exists()


@pytest.mark.parametrize("path", ["", "/", "k8srca-pr-3.missing"])
def test_it_refuses_empty_root_and_missing_paths(tmp_path, path):
    keep = scratch(tmp_path)
    arg = str(tmp_path / path) if path.startswith("k8srca") else path
    assert run(tmp_path, arg).returncode != 0
    assert keep.exists()


@pytest.mark.parametrize("via", ["{own}/../{sib}", "{tmp}/./{sib}", "{tmp}/x/../{sib}"])
def test_it_refuses_a_path_through_dot_or_dotdot(tmp_path, via):
    """A name that looks right, reached through .. or ., is another directory:
    Codex's fourth review of #67 showed one reaching a sibling review's clone."""
    own = scratch(tmp_path, "k8srca-pr-67.own")
    sibling = scratch(tmp_path, "k8srca-pr-68.sib")
    (tmp_path / "x").mkdir()
    arg = via.format(own=own, sib=sibling.name, tmp=tmp_path)
    assert run(tmp_path, arg).returncode != 0
    assert own.exists() and sibling.exists()


def test_it_refuses_a_directory_with_the_name_but_no_marker(tmp_path):
    """Codex's fifth review of #67: a hand-made k8srca-pr-* directory with
    unrelated data passed every other check and was deleted."""
    unrelated = tmp_path / "k8srca-pr-67.abc123"
    unrelated.mkdir()
    (unrelated / "notes.txt").write_text("keep me")
    assert run(tmp_path, str(unrelated)).returncode != 0
    assert (unrelated / "notes.txt").exists()


def test_a_symlinked_marker_does_not_count(tmp_path):
    d = scratch(tmp_path)
    (d / ".k8srca-pr-review").unlink()
    elsewhere = tmp_path / "marker-elsewhere"
    elsewhere.touch()
    (d / ".k8srca-pr-review").symlink_to(elsewhere)
    assert run(tmp_path, str(d)).returncode != 0
    assert d.exists()
