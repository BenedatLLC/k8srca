#!/usr/bin/env bash
# Remove one pr-review scratch directory, and nothing else.
#
#   bash .agents/skills/pr-review/cleanup.sh "$R"
#
# $R is the directory SKILL.md §4's setup step made with mktemp and marked
# with a .k8srca-pr-review file. The script refuses anything that is not
# exactly such a directory: given without . or .. components, not a symlink,
# owned by the caller, directly inside $TMPDIR or /tmp, named k8srca-pr-*,
# and holding the marker. The marker is what tells a review's own directory
# from any other that happens to have the name. It exists so that an agent whose sandbox refuses a
# literal `rm -rf` (Codex under `codex exec`) can clean up without a rule
# that lets it run `rm` outside the sandbox: Codex's rules match command
# prefixes, so a rule for `rm -rf <dir>` would also allow `rm -rf <dir> ~`.
set -eu

refuse() { echo "cleanup.sh: not removing ${target:-?}: $1" >&2; exit 1; }

[ "$#" -eq 1 ] || { echo "usage: cleanup.sh <directory mktemp made>" >&2; exit 2; }
target=$1

[ -n "$target" ] || refuse "empty path"
# Only the path mktemp printed: no . or .. component, which could reach a
# sibling (another review's directory) through a name that looks right.
case "/$target/" in
  */../*|*/./*) refuse "it has a . or .. component" ;;
esac
[ ! -L "$target" ] || refuse "it is a symlink"
[ -d "$target" ] || refuse "not a directory"
[ -O "$target" ] || refuse "not owned by $(id -un)"

name=$(basename -- "$target")
case "$name" in
  k8srca-pr-*) ;;
  *) refuse "its name is not k8srca-pr-*" ;;
esac

# Its parent, with symlinks and .. resolved, must be $TMPDIR or /tmp itself.
parent=$(cd -P -- "$(dirname -- "$target")" && pwd)
ok=no
for base in "${TMPDIR:-}" /tmp; do
  [ -n "$base" ] && [ -d "$base" ] || continue
  if [ "$parent" = "$(cd -P -- "$base" && pwd)" ]; then ok=yes; fi
done
[ "$ok" = yes ] || refuse "it is not directly inside \$TMPDIR or /tmp"

marker="$parent/$name/.k8srca-pr-review"
[ -f "$marker" ] && [ ! -L "$marker" ] || refuse "it has no .k8srca-pr-review marker, so pr-review's setup did not make it"

rm -rf -- "$parent/$name"
echo "removed $parent/$name"
