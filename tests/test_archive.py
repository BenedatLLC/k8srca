"""The shared archive of runs and workspaces (#71).

Hermetic: the archive is a temporary directory and its group is the user's own
primary group, so every test runs without NFS or an administrator.
"""

from __future__ import annotations

import grp
import json
import os
import stat
from pathlib import Path

import pytest

from k8srca import archive
from k8srca.archive import ArchiveError, ArchiveSettings, find_workspace, push, run_files
from k8srca.facts import Fact, FactLog
from k8srca.review import answer_problems

GROUP = grp.getgrgid(os.getgid()).gr_name
OLD = 10_000.0          # an mtime well before NOW
NOW = OLD + 24 * 3600
SESSION = "sesn_01ABCDEF"


def age(path: Path, t: float = OLD) -> None:
    for p in [path, *path.rglob("*")] if path.is_dir() else [path]:
        os.utime(p, (t, t), follow_symlinks=False)


@pytest.fixture
def machine(tmp_path):
    """A machine's `.k8srca/` with one finished run and its session's workspace,
    and an empty archive."""
    local = tmp_path / "repo" / ".k8srca"
    runs = local / "scenario" / "runs"
    runs.mkdir(parents=True)
    (runs / "20261212T010203Z-42.jsonl").write_text(
        json.dumps({"scenario_id": "s", "session_id": SESSION, "answer": "x [F1]"}) + "\n")
    ws = local / "workspaces" / SESSION
    FactLog(ws).add([Fact("default/Deployment/ad", "k", 1, "ad is one")], {"tool": "t"})
    (ws / ".image").write_text("k8srca/sandbox:abc\n")
    age(local)
    root = tmp_path / "archive"
    root.mkdir()
    return local, local / "workspaces", ArchiveSettings(root, GROUP)


def do_push(machine, **kw):
    local, workspaces, settings = machine
    return push(local, workspaces, settings, host="a", now=NOW, **kw)


def files(root: Path) -> dict[str, bytes]:
    return {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def test_it_copies_run_files_and_workspaces_under_the_host(machine):
    report = do_push(machine)
    root = machine[2].root
    assert sorted(files(root)) == ["a/runs/20261212T010203Z-42.jsonl",
                                   f"a/workspaces/{SESSION}/.image",
                                   f"a/workspaces/{SESSION}/evidence/facts.jsonl"]
    assert len(report.copied) == 3 and not report.conflicts and not report.refused


def test_what_it_creates_is_the_groups_and_no_one_elses(machine):
    do_push(machine)
    root = machine[2].root
    gid = grp.getgrnam(GROUP).gr_gid
    for p in (root / "a").rglob("*"):
        st = p.stat()
        assert st.st_gid == gid, p
        assert stat.S_IMODE(st.st_mode) & 0o007 == 0, p
        assert stat.S_IMODE(st.st_mode) == (archive.DIR_MODE if p.is_dir() else archive.FILE_MODE)
    assert not list(root.rglob(".*.partial-*"))


def test_pushing_twice_changes_nothing(machine):
    do_push(machine)
    before = {p: p.stat().st_mtime_ns for p in machine[2].root.rglob("*")}
    report = do_push(machine)
    assert report.copied == [] and report.unchanged == 3
    assert {p: p.stat().st_mtime_ns for p in machine[2].root.rglob("*")} == before


def test_different_bytes_in_the_archive_are_a_conflict_and_are_kept(machine):
    do_push(machine)
    archived = machine[2].root / "a" / "runs" / "20261212T010203Z-42.jsonl"
    archived.write_text("someone else's run\n")
    report = do_push(machine)
    assert report.conflicts == ["runs/20261212T010203Z-42.jsonl"]
    assert archived.read_text() == "someone else's run\n"


def test_work_changed_recently_is_left_for_later(machine):
    local, workspaces, _ = machine
    age(workspaces / SESSION / "evidence" / "facts.jsonl", NOW - 60)
    report = do_push(machine)
    assert report.too_recent == [f"workspaces/{SESSION}"]
    assert not (machine[2].root / "a" / "workspaces" / SESSION).exists()


def test_a_dry_run_copies_nothing(machine):
    report = do_push(machine, dry_run=True)
    assert len(report.copied) == 3 and files(machine[2].root) == {}


# -- what never goes in ---------------------------------------------------------

def test_a_holdout_suites_runs_are_refused(machine, tmp_path):
    """The hold-out rule: a workspace that resolves into a hold-out suite (a
    directory holding its manifest) is never copied."""
    _, workspaces, settings = machine
    suite = tmp_path / "holdout"
    (suite / ".runs" / "sesn_HOLDOUT").mkdir(parents=True)
    (suite / "holdout.yaml").write_text("scenarios: []\n")
    (suite / ".runs" / "sesn_HOLDOUT" / "answer.txt").write_text("a hold-out answer")
    age(suite)
    # Not through a link (refused on its own, below): the workspaces directory
    # itself is inside the suite.
    report = push(suite / ".runs" / "..", suite / ".runs", settings, host="a", now=NOW)
    assert report.refused == ["workspaces/sesn_HOLDOUT: inside a hold-out suite"]
    assert files(settings.root) == {}


def test_a_symbolic_link_is_refused_and_not_followed(machine, tmp_path):
    local, workspaces, settings = machine
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "secret.txt").write_text("not ours")
    (workspaces / "sesn_LINK").symlink_to(elsewhere)
    (workspaces / SESSION / "evidence" / "link.txt").symlink_to(elsewhere / "secret.txt")
    age(local)
    report = do_push(machine)
    assert sorted(report.refused) == [f"workspaces/{SESSION}/evidence/link.txt: a symbolic link",
                                      "workspaces/sesn_LINK: a symbolic link"]
    assert not any(b"not ours" in b for b in files(settings.root).values())


@pytest.mark.parametrize("linked", ["runs", "scenario", "workspaces"])
def test_a_linked_source_directory_stops_the_push(machine, tmp_path, linked):
    """A link above the files: once listed, they look like ordinary files."""
    local, workspaces, settings = machine
    elsewhere = tmp_path / "elsewhere"
    target = {"runs": local / "scenario" / "runs", "scenario": local / "scenario",
              "workspaces": workspaces}[linked]
    target.rename(elsewhere)
    target.symlink_to(elsewhere)
    age(local)
    with pytest.raises(ArchiveError, match="symbolic link"):
        do_push(machine)
    assert files(settings.root) == {}


def test_nothing_is_copied_unless_the_user_is_in_the_group(machine):
    local, workspaces, settings = machine
    with pytest.raises(ArchiveError, match="does not exist"):
        push(local, workspaces, ArchiveSettings(settings.root, "k8srca-no-such-group"),
             host="a", now=NOW)
    assert files(settings.root) == {}


def test_an_unmounted_archive_stops_the_push(machine, tmp_path):
    local, workspaces, _ = machine
    with pytest.raises(ArchiveError, match="mounted"):
        push(local, workspaces, ArchiveSettings(tmp_path / "not-there", GROUP), now=NOW)


# -- settings -------------------------------------------------------------------

def test_no_archive_configured_means_none(monkeypatch):
    monkeypatch.delenv("K8SRCA_ARCHIVE_DIR", raising=False)
    assert ArchiveSettings.from_env() is None


def test_an_archive_without_a_group_is_refused(monkeypatch):
    monkeypatch.setenv("K8SRCA_ARCHIVE_DIR", "/mnt/x")
    monkeypatch.delenv("K8SRCA_ARCHIVE_GROUP", raising=False)
    with pytest.raises(ArchiveError, match="K8SRCA_ARCHIVE_GROUP"):
        ArchiveSettings.from_env()


# -- reading it from another machine --------------------------------------------

def test_another_machine_checks_an_archived_answer(machine, tmp_path):
    """#71's done criterion: a run made on one machine is read on another. Its
    run file is a path the regrade and comparison commands take as is; its
    workspace is found through the archive, and the answer checks run on it."""
    do_push(machine)
    settings = machine[2]
    other_local = tmp_path / "other" / ".k8srca"
    (other_local / "scenario" / "runs").mkdir(parents=True)
    [(where, run)] = run_files(other_local, settings)
    assert where == "a"
    record = json.loads(run.read_text())
    ws = find_workspace(record["session_id"], other_local / "workspaces", settings)
    assert ws == settings.root / "a" / "workspaces" / SESSION
    assert answer_problems("ad is one [F1].", ws) == []
    assert answer_problems("ad is one [F9].", ws)  # the record is really read


def test_a_local_workspace_wins_over_the_archive(machine):
    do_push(machine)
    local, workspaces, settings = machine
    assert find_workspace(SESSION, workspaces, settings) == workspaces / SESSION


def test_this_hosts_own_run_is_listed_once(machine, monkeypatch):
    monkeypatch.setattr(archive, "host_name", lambda: "a")
    do_push(machine)
    local, _, settings = machine
    assert [w for w, _ in run_files(local, settings)] == ["local"]
