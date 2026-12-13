# The run archive

Scenario runs and session workspaces are written on the machine that made them. The run archive
is a directory on a shared filesystem where each machine copies its finished ones, so offline
checks, regrading and comparisons can read them from any machine
([#71](https://github.com/BenedatLLC/k8srca/issues/71)).

## What goes in, and what never does

`uv run k8srca archive push` copies, into `<archive>/<host>/`:
- `runs/`: `.k8srca/scenario/runs/*.jsonl`, the run details and the regrade, rescore and
  checklist files made from them;
- `workspaces/`: each `sesn_*` session workspace: its `evidence/` (MCP results and
  `facts.jsonl`) and the sandbox image it ran on.

It copies only what has not changed for ten minutes (`--min-age`), so a run or session still in
progress is left for the next push. It only adds: a file the archive already holds with the
same bytes is skipped, and one with different bytes is reported as a conflict and never
overwritten. Nothing is deleted. `--dry-run` says what it would copy.

Never copied:
- **Hold-out runs.** A hold-out suite's runs stay unread by us
  ([constitution P4](constitution.md#p4-hold-out-tests-stay-unread);
  [design 006](../designs/006-holdout-suite.md)). The push reads only this repository's
  `.k8srca/`, refuses anything that resolves into a directory holding a hold-out manifest, and
  refuses symbolic links, which is how such a path could get in.
- **Anything live.** Sessions are never written to the archive directly. `facts.jsonl` is
  locked with `flock`, which a network filesystem may not honour, and the sandbox runs as its
  workspace's owner, which NFS user mapping can break.

## Who can read it

Workspaces hold cluster data as the agent saw it. k8stools redacts secret-shaped values, but
container logs, event messages and plain environment values can still carry sensitive data
([#66](https://github.com/BenedatLLC/k8srca/issues/66)). So the archive is readable only by one
group: everything the push creates belongs to `K8SRCA_ARCHIVE_GROUP`, directories with mode
2770 and files with mode 660, and a push stops before copying anything if the group does not
exist or you are not in it.

On NFS with `sec=sys`, the server checks numeric ids, so the group must have the **same gid on
every machine** that mounts the archive.

## Setting it up

Our archive uses the group `cluster` with gid 888. Once, by an administrator, on every machine
that mounts the archive (check first that the gid is free there: `getent group 888`):

```bash
sudo groupadd -g 888 cluster
sudo usermod -aG cluster <user>       # for each developer
```

Once, on the NFS server (root on a client is usually squashed and cannot change ownership),
for the archive's root. The server needs only the number: with `sec=sys` it checks numeric ids.
On our QNAP, over SSH as an administrator, where the `cluster` export is `/share/cluster`:

```bash
chgrp 888 /share/cluster/k8srca-runs
chmod 2770 /share/cluster/k8srca-runs
```

Don't edit that folder's permissions in the QNAP's web interface afterwards: with its advanced
folder permissions on, a change there can rewrite these.

The push sets the group and modes on everything it creates, so this is needed only for the
root. Until it is done, the root stays open to every user on every machine: they can list the
host directories, though not read inside them, and can rename or remove what they may write.

Then, on each machine, in `.env`:

```bash
K8SRCA_ARCHIVE_DIR=/mnt/cluster-data/k8srca-runs
K8SRCA_ARCHIVE_GROUP=cluster
```

Log in again after being added to the group. `uv run k8srca archive status` says whether you
can push, and what each host has archived.

## Reading it

The commands that read run files take their paths, so an archived run is read in place:

```bash
uv run k8srca scenario regrade /mnt/cluster-data/k8srca-runs/<host>/runs/<file>.jsonl
```

Reading an archived run still writes on this machine:

- `scenario rescore` overwrites `.k8srca/scenario/last-run.json`, the default comparison point
  for `scenario compare` and what `scenario baseline` promotes. Rescoring another machine's run
  replaces your own last run there, and the old file is not kept anywhere. Copy it aside first
  if you still need it.
- `scenario regrade`, `rescore` and `checklist` each write a new run file to
  `.k8srca/scenario/runs/`, and the next `archive push` copies it under this host's name. Delete
  it before pushing if it was only a look at someone else's run.

Code that needs a run's session workspace finds it with `k8srca.archive.find_workspace`, which
looks on this machine first and then under every host in the archive; `run_files` lists the
local and archived run files with where each came from.
