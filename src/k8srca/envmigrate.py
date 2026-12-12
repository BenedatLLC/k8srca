"""Rewriting a .env file to the environment names issue #61 introduced.

Two names are renamed in place, keeping their values, comments and order:

    ANTHROPIC_ENVIRONMENT_KEY       -> ANTHROPIC_PROD_ENVIRONMENT_KEY
    K8SRCA_SCENARIO_ENVIRONMENT_ID  -> ANTHROPIC_TEST_ENVIRONMENT_ID

and one is added: `ANTHROPIC_PROD_ENVIRONMENT_ID`. The old layout kept that ID
only in `.k8srca/state.json`, so that is the only place to propose it from,
and it can be wrong: it is whatever environment the last sync used, which is
not always the one the key was generated for. The command therefore asks the
user to confirm it before writing, unless they gave the ID themselves.

Only planning lives here, as pure functions; `k8srca env migrate` prints the
plan and writes it.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .environments import PROD, RENAMED


@dataclass
class Plan:
    text: str                                   # the new file
    changes: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    #: The production ID being added, and where it came from: "state.json",
    #: "--prod-environment-id", or None when nothing is added.
    prod_id: str | None = None
    prod_id_source: str | None = None
    notes: list[str] = field(default_factory=list)

    @property
    def needed(self) -> bool:
        return bool(self.changes)


def _name(line: str) -> str | None:
    stripped = line.strip()
    if not stripped or stripped.startswith("#") or "=" not in stripped:
        return None
    return stripped.partition("=")[0].strip()


def plan(text: str, *, state_environment: str | None = None,
         given_prod_id: str | None = None) -> Plan:
    """What migrating `text` (a .env file's contents) would change.

    `problems` non-empty means nothing should be written.
    """
    lines = text.splitlines(keepends=True)
    names = [n for n in (_name(line) for line in lines) if n]
    result = Plan(text=text)

    for old, new in RENAMED.items():
        if old in names and new in names:
            result.problems.append(
                f"both {old} and {new} are set. Keep the one you mean, delete the other, "
                "and run this again.")
    if result.problems:
        return result

    out: list[str] = []
    for line in lines:
        name = _name(line)
        if name in RENAMED:
            new = RENAMED[name]
            line = line.replace(name, new, 1)
            result.changes.append(f"rename {name} -> {new}")
        out.append(line)

    if PROD.id_var not in names:
        value = (given_prod_id or "").strip() or (state_environment or "").strip()
        if value:
            result.prod_id = value
            result.prod_id_source = ("--prod-environment-id" if (given_prod_id or "").strip()
                                     else "state.json")
            added = f"{PROD.id_var}={value}\n"
            at = next((i for i, line in enumerate(out) if _name(line) == PROD.key_var), None)
            if at is None:
                if out and not out[-1].endswith("\n"):
                    out[-1] += "\n"
                out.append(added)
            else:
                out.insert(at, added)
            result.changes.append(f"add {PROD.id_var}={value} (from {result.prod_id_source})")
        else:
            result.notes.append(
                f"{PROD.id_var} is not set and there is no ID to propose: create a "
                "self-hosted environment in the Anthropic Console (Environments) and add it "
                "by hand, or pass --prod-environment-id.")

    result.text = "".join(out)
    return result
