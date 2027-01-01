#!/usr/bin/env bash
# Check that every Mermaid diagram in the repository's Markdown parses, as
# GitHub would render it (docs/writing.md, "Use diagrams generously").
#
#   scripts/check_mermaid.sh                 every tracked *.md file
#   scripts/check_mermaid.sh designs/017-*.md   only the files named
#
# It runs the official Mermaid CLI (mmdc) in Docker, so it needs Docker and
# pulls the image on first use. It is a manual check, not part of
# `uv run pytest`: tests stay hermetic. GitHub's Mermaid version can lag the
# image's, so a diagram that parses here almost always renders there, not
# always. Set MERMAID_IMAGE to pin another image.
set -euo pipefail

image="${MERMAID_IMAGE:-ghcr.io/mermaid-js/mermaid-cli/mermaid-cli:latest}"
root="$(git rev-parse --show-toplevel)"
cd "$root"

if [ "$#" -gt 0 ]; then
    files=("$@")
else
    mapfile -t files < <(git ls-files '*.md')
fi

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

# One .mmd file per block, named after its file and its place in it.
count=0
for f in "${files[@]}"; do
    awk -v out="$work" -v name="$(echo "$f" | tr '/' '_')" '
        # A fence may be indented, as in a list item; the indent is removed.
        !inblock && /^[ ]*```mermaid[[:space:]]*$/ {
            n++; inblock = 1; match($0, /^[ ]*/); indent = RLENGTH
            file = sprintf("%s/%s__%d.mmd", out, name, n); next
        }
        inblock && /^[ ]*```[[:space:]]*$/ { inblock = 0; close(file); next }
        inblock { print substr($0, indent + 1) > file }
    ' "$f"
done
count=$(find "$work" -name '*.mmd' | wc -l)
if [ "$count" -eq 0 ]; then
    echo "no Mermaid diagrams found"
    exit 0
fi

# One container for all of them; each block's result on its own line.
docker run --rm -u "$(id -u):$(id -g)" -v "$work":/data --entrypoint sh "$image" -c '
    for f in /data/*.mmd; do
        if out=$(/home/mermaidcli/node_modules/.bin/mmdc -p /puppeteer-config.json \
                    -i "$f" -o "$f.svg" 2>&1); then
            echo "ok   $(basename "$f" .mmd)"
        else
            echo "FAIL $(basename "$f" .mmd): $(echo "$out" | grep -m1 Error)"
        fi
    done' > "$work/results.txt"

failed=$(grep -c '^FAIL' "$work/results.txt" || true)
grep '^FAIL' "$work/results.txt" || true
echo "$count diagrams checked, $failed failed"
[ "$failed" -eq 0 ]
