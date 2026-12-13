"""A shared archive of finished scenario runs and session workspaces (#71).

Runs and sessions are written locally, as always. `push` copies the finished
ones to `<archive>/<host>/`, where every machine that mounts the archive can
read them: the run details under `runs/` and the workspaces under
`workspaces/`. Nothing is ever written there live. `FactLog` locks
`facts.jsonl` with `flock`, which NFS may not honour, and the sandbox runs as
its workspace's owner, which NFS uid mapping can break.

Rules the copy keeps:
- **Only adds.** A file already in the archive with the same bytes is left as
  it is; one with different bytes is reported as a conflict and never
  overwritten. Nothing is deleted.
- **Only finished work.** A run file or workspace changed within `min_age`
  seconds may still be in use, and is left for a later push.
- **Only this repository's `.k8srca/`, and never a hold-out run.** A hold-out
  suite lives outside the repository (design 006), and its runs stay unread by
  us (constitution, the hold-out rule). A source that resolves into a
  directory holding a hold-out manifest is refused, and so is any symbolic
  link, which is how such a path could get in.
- **Readable by the developers' group only.** Workspaces hold cluster data
  that is not fully redacted (#66). Every directory the push creates is owned
  by `K8SRCA_ARCHIVE_GROUP` with mode 2770, and every file with mode 660.
  Pushing stops before copying anything if the group does not exist or the
  user is not in it.

Settings, in `.env` (site topology, like the tunnel host):
    K8SRCA_ARCHIVE_DIR     the archive's root, e.g. /mnt/cluster-data/k8srca-runs
    K8SRCA_ARCHIVE_GROUP   the group that may read it, the same gid on every machine
"""

from __future__ import annotations

import filecmp
import grp
import os
import socket
import time
from dataclasses import dataclass, field
from pathlib import Path

from .scenario.holdout import MANIFEST as HOLDOUT_MANIFEST

#: A file or workspace changed this recently may still be written to.
MIN_AGE_S = 10 * 60

DIR_MODE = 0o2770
FILE_MODE = 0o660


class ArchiveError(RuntimeError):
    pass


@dataclass
class ArchiveSettings:
    root: Path
    group: str

    @classmethod
    def from_env(cls) -> "ArchiveSettings | None":
        """None when no archive is configured: then nothing changes."""
        root = os.environ.get("K8SRCA_ARCHIVE_DIR", "").strip()
        if not root:
            return None
        group = os.environ.get("K8SRCA_ARCHIVE_GROUP", "").strip()
        if not group:
            raise ArchiveError("K8SRCA_ARCHIVE_DIR is set but K8SRCA_ARCHIVE_GROUP is not: "
                               "the archive is readable only by a group (#71), so name it.")
        return cls(Path(root).expanduser(), group)


def host_name() -> str:
    """This machine's short name: run files are named by time and pid, which can
    collide across machines, so each host has its own directory."""
    return socket.gethostname().split(".")[0]


def check_group(group: str) -> int:
    """The group's gid, if it exists and the user is in it; else ArchiveError."""
    try:
        gid = grp.getgrnam(group).gr_gid
    except KeyError:
        raise ArchiveError(f"group {group!r} does not exist on this machine. Create it with "
                           f"the same gid on every machine that mounts the archive.") from None
    if gid not in os.getgroups() and gid != os.getgid():
        raise ArchiveError(f"you are not in group {group!r} (or have not logged in again "
                           f"since being added), so files you push could not be "
                           f"given to it.")
    return gid


def in_holdout(path: Path) -> bool:
    """True if `path` resolves inside a hold-out suite: a directory above it
    holds a hold-out manifest."""
    p = path.resolve()
    return any((d / HOLDOUT_MANIFEST).is_file() for d in (p, *p.parents))


def _newest_mtime(path: Path) -> float:
    if path.is_file():
        return path.stat().st_mtime
    times = [path.stat().st_mtime]
    for dirpath, dirnames, filenames in os.walk(path):
        for name in dirnames + filenames:
            try:
                times.append(os.lstat(os.path.join(dirpath, name)).st_mtime)
            except OSError:
                pass
    return max(times)


@dataclass
class PushReport:
    copied: list[str] = field(default_factory=list)
    unchanged: int = 0
    too_recent: list[str] = field(default_factory=list)
    conflicts: list[str] = field(default_factory=list)
    refused: list[str] = field(default_factory=list)


class _Copier:
    def __init__(self, gid: int, dry_run: bool, report: PushReport):
        self.gid, self.dry_run, self.report = gid, dry_run, report

    def mkdir(self, d: Path) -> None:
        if d.is_dir() or self.dry_run:
            return
        self.mkdir(d.parent)
        d.mkdir(mode=0o700)
        os.chown(d, -1, self.gid)
        os.chmod(d, DIR_MODE)

    def file(self, src: Path, dest: Path, label: str) -> None:
        if src.is_symlink():
            self.report.refused.append(f"{label}: a symbolic link")
            return
        if dest.exists():
            if dest.is_file() and filecmp.cmp(src, dest, shallow=False):
                self.report.unchanged += 1
            else:
                self.report.conflicts.append(label)
            return
        self.report.copied.append(label)
        if self.dry_run:
            return
        self.mkdir(dest.parent)
        tmp = dest.with_name(f".{dest.name}.partial-{os.getpid()}")
        # Created owner-only, then given to the group: never readable by others.
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            with os.fdopen(fd, "wb") as out, src.open("rb") as inp:
                while chunk := inp.read(1 << 20):
                    out.write(chunk)
            os.chown(tmp, -1, self.gid)
            os.chmod(tmp, FILE_MODE)
            os.link(tmp, dest)  # fails, rather than overwriting, if dest appeared meanwhile
        finally:
            tmp.unlink(missing_ok=True)

    def tree(self, src: Path, dest: Path, label: str) -> None:
        for dirpath, dirnames, filenames in os.walk(src):
            here = Path(dirpath)
            for name in list(dirnames):
                if (here / name).is_symlink():
                    self.report.refused.append(f"{label}/{(here / name).relative_to(src)}: "
                                               f"a symbolic link")
                    dirnames.remove(name)
            for name in sorted(filenames):
                rel = (here / name).relative_to(src)
                self.file(here / name, dest / rel, f"{label}/{rel}")


def _linked(path: Path, local: Path) -> Path | None:
    """The first symbolic link among `path` and its parents down from `local`
    (`local` included); only `path` itself when it is not under `local`. The
    files and workspaces are each checked again as they are copied: this is for
    a source directory, whose contents look like ordinary files once listed."""
    chain = [path]
    if path.is_relative_to(local):
        chain = [local, *(local / Path(*path.relative_to(local).parts[:i + 1])
                          for i in range(len(path.relative_to(local).parts)))]
    return next((p for p in chain if p.is_symlink()), None)


def push(local: Path, workspaces: Path, settings: ArchiveSettings, *,
         host: str | None = None, min_age: float = MIN_AGE_S, dry_run: bool = False,
         now: float | None = None) -> PushReport:
    """Copy finished run files (`local/scenario/runs/*.jsonl`) and workspaces
    (`workspaces/sesn_*`) to `<root>/<host>/`."""
    gid = check_group(settings.group)
    if not settings.root.is_dir():
        raise ArchiveError(f"{settings.root} is not a directory: is the archive mounted?")
    runs = local / "scenario" / "runs"
    for root in (runs, workspaces):
        linked = _linked(root, local)
        if linked is not None:
            raise ArchiveError(f"{linked} is a symbolic link: the push copies only what is "
                               f"really under {local}, so nothing was copied")
    now = time.time() if now is None else now
    report = PushReport()
    copier = _Copier(gid, dry_run, report)
    base = settings.root / (host or host_name())

    sources: list[tuple[Path, Path, str]] = []
    if runs.is_dir():
        sources += [(p, base / "runs" / p.name, f"runs/{p.name}")
                    for p in sorted(runs.glob("*.jsonl"))]
    if workspaces.is_dir():
        sources += [(p, base / "workspaces" / p.name, f"workspaces/{p.name}")
                    for p in sorted(workspaces.glob("sesn_*"))]

    for src, dest, label in sources:
        if src.is_symlink():
            report.refused.append(f"{label}: a symbolic link")
            continue
        if in_holdout(src):
            report.refused.append(f"{label}: inside a hold-out suite")
            continue
        if now - _newest_mtime(src) < min_age:
            report.too_recent.append(label)
            continue
        if src.is_dir():
            copier.tree(src, dest, label)
        else:
            copier.file(src, dest, label)
    return report


def find_workspace(session_id: str, local: Path, settings: ArchiveSettings | None) -> Path | None:
    """A session's workspace: this machine's first, then any host's in the archive."""
    if (local / session_id).is_dir():
        return local / session_id
    if settings is None or not settings.root.is_dir():
        return None
    for host in sorted(p for p in settings.root.iterdir() if p.is_dir()):
        if (host / "workspaces" / session_id).is_dir():
            return host / "workspaces" / session_id
    return None


def run_files(local: Path, settings: ArchiveSettings | None) -> list[tuple[str, Path]]:
    """Every run file, local and archived, with where it came from: `local` or
    the archive host's name. A file archived from this machine and still here
    is listed once, as local."""
    out = [("local", p) for p in sorted((local / "scenario" / "runs").glob("*.jsonl"))]
    here = {p.name for _, p in out}
    if settings is not None and settings.root.is_dir():
        me = host_name()
        for host in sorted(p for p in settings.root.iterdir() if p.is_dir()):
            for p in sorted((host / "runs").glob("*.jsonl")):
                if not (host.name == me and p.name in here):
                    out.append((host.name, p))
    return out
