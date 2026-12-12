## What and why

<What this changes and why. Link the design and plan if there are any.>

Fixes #<issue>

## Kind of change

- [ ] Small fix
- [ ] Tooling or infrastructure
- [ ] Change to the agent (has a plan with the five fields)
- [ ] Change to the instrument (grader, truth file, checklist)
- [ ] Adopting a new k8stools version
- [ ] Design or plan
- [ ] Documents only

## Checked by the author

- [ ] `uv run pytest` passes, with the scenarios fetched: <passed, skipped, on which commit>
- [ ] New behaviour has a test
- [ ] Evaluations or live runs the change calls for ran, and the results are in the plan or
  below; or none is called for; or a person approved skipping them: <which, and the outcome>
- [ ] Documents this change affects are updated ([writing.md](../docs/writing.md))

## For the reviewer

Review to the depth the change needs
([development.md, "Review"](../docs/development.md#review)), and answer the questions below.
A coding agent's first pass follows `.agents/skills/pr-review` (or `design-review`); a person
approves.

1. Does it keep the [constitution](../docs/constitution.md)?
2. Does it match its design and plan, and do no more than its issue asks?
3. Is the code correct, tested and documented?
