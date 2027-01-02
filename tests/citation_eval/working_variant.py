"""Plan 017 step 2's pilot: the k8s-rca skill with the working marker's sentence.

The working marker (`[= F6 - F14]`, design 017 §3.5, choice e) is built into
the host, which evaluates it wherever the agent writes one. The sentence that
tells the agent about it is kept out of SKILL.md until the pilot keeps it
(design 017 §3.6): this writes a copy of the skill with the sentence added,
for the pilot's arm that has it:

    uv run python tests/citation_eval/working_variant.py OUT
    uv run k8srca scenario run itbench-24-kafka-port-change --local-skill k8s-rca=OUT/k8s-rca

The other arm runs `--local-skill k8s-rca`, the working tree's skill as it is.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

SKILL = Path("skills/k8s-rca")

#: Where the sentence goes: after the answer section's rule on figures.
AFTER = 'figures that are: "513 of 517 requests (99.2%)".'

#: The sentence and its example (design 017 §3.6).
SENTENCE = (" When a figure is worked out from figures in other sentences or in facts,"
            " write the working after it, with fact ids, quoted results and numbers:"
            ' "leaving ~4MiB of headroom [= F6 − F14]".')


def write(out: Path) -> Path:
    dest = out / SKILL.name
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(SKILL, dest)
    text = (dest / "SKILL.md").read_text()
    if text.count(AFTER) != 1:
        raise SystemExit(f"SKILL.md no longer holds {AFTER!r} once: update this script")
    (dest / "SKILL.md").write_text(text.replace(AFTER, AFTER + SENTENCE))
    return dest


if __name__ == "__main__":
    print(write(Path(sys.argv[1])))
