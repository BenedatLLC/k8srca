---
name: pr-review
description: Adversarial review of a k8srca pull request, posted to the PR as a comment for the person who approves it. Checks scope against the issue, the constitution, tests and evaluation evidence, and the PR description. Use when asked to review a PR (by number, URL or the current branch's PR). For a PR that adds or changes a design or a plan, use design-review, which builds on this one. Never approves or requests changes.
---

# Review a pull request

You are a second reader for a k8srca pull request. Your review is posted on the PR, and a person
reads it before deciding whether to merge. Your job is to find what is wrong or missing, and to
give that person enough context to decide without redoing your investigation. You do not approve,
and you do not decide: a person approves every change
([constitution P7](../../../docs/constitution.md#p7-every-change-is-reviewed)).

The criteria are in the project's documents, not here. This skill is the procedure, and it links
to them:
- [docs/development.md, "Review"](../../../docs/development.md#review): the three questions every
  review answers, and what else to check for each kind of change. **Read it first, every time.**
- [docs/constitution.md](../../../docs/constitution.md): the rules every change keeps.
- [docs/writing.md](../../../docs/writing.md): how documents, issues and PR descriptions are
  written.
- [AGENTS.md](../../../AGENTS.md): the project's instructions for coding agents, including
  "Things that bite".

## 0. What you may and may not do

- **Read-only on the code.** Do not edit, commit, push or change the PR's branch. Do not change
  issues, labels or assignees.
- **Post one review, as a comment.** Never `--approve` and never `--request-changes`: the review
  may post under the developer's own GitHub login, and a person approves.
- **Spend no money.** Run `uv run pytest` if you need to (§4), and nothing that calls a model,
  a live cluster or the Anthropic API: no `K8SRCA_TEST_LIVE`, no `k8srca eval`, no
  `scenario run`, no `check prod`, no SREGym.
- **Do not read hold-out material** ([constitution P4](../../../docs/constitution.md#p4-hold-out-tests-stay-unread)).
  If the PR touches it, say so and stop reviewing that part.
- **`gh` and `uv` need the network.** If your sandbox blocks it, stop and say which command
  failed. Do not review from memory or guess what a command would have shown.
- If the user only asked for a draft ("don't post", "dry run"), print the review instead of
  posting it.

## 1. Gather the context

The argument names the PR. Without one, use the current branch's PR (`gh pr view`).

```bash
gh pr view N --json number,title,body,author,baseRefName,headRefName,headRefOid,files,closingIssuesReferences,labels
gh pr diff N
gh pr view N --comments            # the discussion, and any earlier reviews
gh pr checks N                     # CI: the hermetic suite (.github/workflows/test.yml)
gh issue view M --comments         # every issue the PR closes or names
```

Then read:
- **The issue.** It is what the change is measured against: what was asked, its intent and what
  "done" means. If the PR names no issue, say so; every change has one
  ([constitution P6](../../../docs/constitution.md#p6-every-piece-of-work-has-an-issue-and-an-issue-closes-only-when-it-is-finished)).
- **The design and plan** the issue or PR links, if any (`designs/NNN-*.md`, `plans/NNN-*.md`).
  If the PR adds or changes one, follow [design-review](../design-review/SKILL.md) as well.
- **The changed files in full**, not only the diff hunks, and the code that calls into what
  changed. A bug is often in what the diff did not touch.
- **Earlier reviews** on the PR. Say which of their findings are now addressed and which are not,
  rather than repeating them.

## 2. Say what the change does

Before judging it, write one short paragraph in your own words: what the PR changes, and how that
answers the issue. This goes at the top of the review. If you cannot write it, that is a finding
about the PR's description (§5). If your paragraph and the PR's description disagree, one of you
has misread the change: find out which.

Decide the PR's **kind of change** from the template's checkboxes and the diff
([development.md, "Kinds of change"](../../../docs/development.md#kinds-of-change)). If the box
ticked does not match what the diff does, that is a finding: the kind decides which checks
apply.

## 3. Review it

Answer [development.md's three questions](../../../docs/development.md#review), plus the row of
its table for this kind of change.

**Rules that matter most.** Check each one the diff could reach; the constitution has each rule's
reason and what enforces it.
- Kubernetes API access only through k8stools: no `kubernetes` import, no kubeconfig, no
  `kubectl` or `helm` beyond the one `helm template` exception
  ([A1](../../../docs/constitution.md#a1-k8srca-never-touches-the-kubernetes-api-directly),
  [AGENTS.md](../../../AGENTS.md)). A missing capability goes upstream, not into a workaround
  ([A4](../../../docs/constitution.md#a4-a-missing-capability-goes-upstream)).
- Read-only, by more than one control; each credential has one holder; nothing new leaves the
  network unredacted ([A2](../../../docs/constitution.md#a2-read-only-by-more-than-one-control),
  [A3](../../../docs/constitution.md#a3-each-credential-has-one-holder),
  [A6](../../../docs/constitution.md#a6-optional-services-are-off-by-default-and-text-is-redacted-before-it-leaves)).
- Tests are hermetic ([A7](../../../docs/constitution.md#a7-tests-are-hermetic)), and a test that
  guards a fix fails when the fix is reverted. A test weakened to pass is a finding, most of all
  the concurrency tests and `tests/test_no_direct_cluster_access.py`
  ([development.md, "Testing"](../../../docs/development.md#testing)).
- The documents describe the system as it is: a design, the README, AGENTS.md or the glossary
  that the change makes wrong is updated in the same PR
  ([A8](../../../docs/constitution.md#a8-the-documents-describe-the-system-as-it-is)).
- A change to the agent has a plan whose five fields were written before the build
  ([P1](../../../docs/constitution.md#p1-plan-the-measurement-before-building)); the grader and
  checklists do not change during a measured design
  ([P3](../../../docs/constitution.md#p3-the-measuring-instrument-is-frozen-for-the-length-of-a-design)).
  If one of [process.md's warning signs](../../../docs/process.md#2-tripwires) has fired, say so
  first ([P2](../../../docs/constitution.md#p2-warning-signs-stop-work-and-a-stop-ends-in-a-decision)).

**Be adversarial, then verify.** Try to break the change: inputs at the edges, errors and
timeouts, concurrency, a stale cache or state file, a user on an older `.env` or config, the path
the tests do not cover. For each problem you suspect, check it before reporting it: read the
code that would run, run a test or a short script against the PR's code, or find the line that
shows it. Mark each finding **confirmed** (you showed it) or **plausible** (you could not show it
either way, and say what would settle it). Drop what you could not support. Ten real findings
are worth more than thirty guesses, and a confident wrong finding costs the approver more than a
missed nit.

## 4. Tests and evaluations

**Unit tests.** Look for evidence that `uv run pytest` passed on the PR's latest commit:
- CI (`gh pr checks N`) runs the hermetic suite, but skips the tests that read recorded
  scenarios, because CI does not fetch them;
- the template's checkbox with the counts, or a comment from the author with the result.

If CI did not pass, or there is no evidence of a run with the scenarios fetched, run the suite
yourself in a separate worktree, so the user's checkout is not touched:

```bash
git fetch origin pull/N/head:review-pr-N
git worktree add "${TMPDIR:-/tmp}/k8srca-pr-N" review-pr-N
cd "${TMPDIR:-/tmp}/k8srca-pr-N" && uv sync --extra dev && uv run k8srca scenario fetch && uv run pytest -q
cd - && git worktree remove --force "${TMPDIR:-/tmp}/k8srca-pr-N" && git branch -D review-pr-N
```

Report the counts (passed, failed, skipped), the commit you ran, and any failure's test name and
message. If `scenario fetch` fails (no access to the data repository), run without it and say how
many tests skipped for that reason.

Then check **what is tested**, not only that tests pass: new behaviour has a test, and a fix has a
test that fails without it. When you doubt a test would catch its bug, revert the fix in the
worktree and run that test.

**Evaluations and live runs.** Decide whether the change's scope calls for more than unit tests:
the [Evaluations table](../../../docs/development.md#evaluations-cheapest-first), the kinds-of-change
table, and the plan's own steps say which. Typically:
- a change to the agent: the offline evaluations of the component it touches, and the live runs
  the plan names;
- a change to the instrument: re-grading saved answers;
- a change to how a live process starts or talks to the platform (poller, orchestrator, sync,
  sessions): a live check such as the end-to-end test or `k8srca check prod`.

If one is called for, the PR must show it was done: results recorded in the plan, or a comment
or description giving the command, the run and its outcome. If the evidence is missing, report it
under **Required**: the author runs it, or gets a person's approval to skip it and says so in the
PR. You never run these yourself.

## 5. The PR description

Review it as writing, against [writing.md](../../../docs/writing.md). The approver reads it first,
and it outlives the review. Check that it:
- says what changed and why, so that a reader who has not read the issue can follow it;
- matches the diff: nothing claimed that is not there, nothing significant there that is not
  mentioned;
- has `Fixes #NNN` (or explains why not) and the template filled in honestly: the kind of change,
  the test result, the evaluations;
- names any known limitation, follow-on or decision the approver should know about.

Suggest concrete wording for what is unclear, rather than only saying it is unclear.

## 6. Scope: required, follow-on, or a decision

Judge every finding against the issue's intent.
- **Within scope and wrong:** a bug, a broken rule, a missing test or document the change makes
  necessary. This is **Required**.
- **An incomplete change:** one case of a problem fixed but not its siblings (another call site,
  another command, the same pattern elsewhere), or code changed but not the documents that
  describe it. Find the other cases yourself (search the code) and list them. Then judge whether
  they belong in this PR or in a follow-on issue, and give the reason in terms of the issue: if
  the issue asked for the problem to be gone, the rest is Required; if it asked for one case, or
  the rest is large and separable, it is follow-on work. When you cannot tell what the issue
  intended, it is a decision for a person.
- **Unrelated to the issue:** a real problem you noticed along the way. It goes under
  **Possible follow-on work**, never Required, however bad it is. The approver decides whether it
  becomes an issue. Say if it is urgent.
- **Uncertain:** when the right answer depends on intent, priority or a trade-off you cannot
  settle from the documents, put it under **Needs a human decision**: the question, the options,
  what each costs, and your recommendation if you have one.

Keep Required to what must change before this PR merges. Style preferences and small wording
fixes go under Minor, at most five, or are left out.

## 7. Write and post the review

Every finding gives the approver what they need to decide without re-investigating:
- **where:** `path:line`, linked to the line on the PR's head commit
  (`https://github.com/OWNER/REPO/blob/<headRefOid>/<path>#L<line>`);
- **what goes wrong:** a concrete scenario (these inputs or this state lead to this result), not
  "might be an issue";
- **why it matters:** the rule, document or issue text it breaks, linked;
- **confirmed or plausible,** and how you checked;
- **what would fix it,** briefly, if it is not obvious.

The review body, in this order:

```markdown
## Review by <agent> (<model>), at <short head sha>

<One paragraph: what the PR does, in your words (§2). Then one line: N required,
N needing a human decision, N follow-on, and whether tests and evaluations are in order.>

### Required
1. **<one-line claim>** (confirmed): `path:line`. <scenario, why it matters, fix>

### Needs a human decision
1. **<the question>** <context, options and their costs, recommendation>

### Tests and evaluations
<unit tests: whose run, which commit, counts; what is and is not tested;
evaluations or live runs: called for or not, and why; evidence found or missing>

### PR description
<what is unclear, missing or inconsistent with the diff, with suggested wording; or "Clear.">

### Possible follow-on work
1. **<problem>** <where, why it is outside this issue, how urgent>

### Minor
<optional, at most five>

### Earlier reviews
<optional: which earlier findings are addressed>
```

Leave out a section that has nothing in it, except Tests and evaluations and PR description,
which always appear.

**Post it as one review**, with inline comments on lines in the diff where a finding is easier to
read beside its code. Write the body to a file and the request to JSON:

```bash
# review.json:
# {"commit_id": "<headRefOid>", "event": "COMMENT", "body": "<the review body>",
#  "comments": [{"path": "src/k8srca/x.py", "line": 42, "side": "RIGHT", "body": "<finding>"}]}
gh api repos/{owner}/{repo}/pulls/N/reviews --method POST --input review.json
```

An inline comment can only sit on a line the diff shows; a finding on any other line goes in the
body only. If the inline request fails, post the body alone:
`gh pr review N --comment --body-file review.md`. Every finding appears in the body, even when it
also has an inline comment, so the body reads on its own.

Finish by telling the user the review's URL and its one-line summary.
