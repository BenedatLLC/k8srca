---
name: design-review
description: Review of a k8srca pull request that adds a design (designs/NNN-*.md) or a plan (plans/NNN-*.md), or changes what one proposes or records, posted to the PR as a comment for the person who approves it. Adds the design checklist, consistency with the other designs and the constitution, and the plan's measurement fields to the pr-review procedure. Use when asked to review a design or plan PR. Never approves or requests changes.
---

# Review a design or plan pull request

A design says what a change is and why; its plan holds the steps, each step's measurement and the
results ([designs/README.md](../../../designs/README.md#design-plan-and-results)). Designs are
reviewed in a pull request before the plan's first step starts, and once approved they bind the
code, so a weak design costs more than a weak patch.

**Follow [pr-review](../pr-review/SKILL.md) for everything it covers:** what you may and may not
do, gathering the context, saying what the change does, scope, tests, the PR description, and
writing and posting the review. This skill adds what is particular to a design or a plan. The
criteria live in:
- [designs/README.md](../../../designs/README.md): when a design is needed, the statuses, the
  index, and ["Reviewing a design"](../../../designs/README.md#reviewing-a-design), the checklist.
- [plans/README.md](../../../plans/README.md) and
  [process.md §1](../../../docs/process.md#1-plan-the-measurement-before-building): what a plan
  holds, and the five fields every step states before it is built.
- [writing.md](../../../docs/writing.md): how designs and plans are written, their structure and
  their front matter.
- [constitution.md](../../../docs/constitution.md): the rules a design keeps, or proposes to change
  explicitly.

## 1. Read before judging

- The issue the design answers, and the evidence it cites: measurements, journal entries
  (`docs/journal/`), incidents, other issues. A design's account of its evidence is a set of
  claims like a PR's ([pr-review §2](../pr-review/SKILL.md#2-say-what-the-change-does-and-check-what-it-claims)):
  open each source it cites, check that it says what the design says it does, and put each in the
  review's Claims checked table. A number quoted from a run must match the run.
- The reference designs it touches ([001](../../../designs/001-architecture.md) to
  [003](../../../designs/003-operations.md)) and every design in its `related`, `replaces` and
  `waits_on` front matter.
- The code it describes as existing. A design that misstates the current system builds on sand.
- Do not read hold-out material, even if the design is about the hold-out suite
  ([constitution P4](../../../docs/constitution.md#p4-hold-out-tests-stay-unread)).

## 2. The design

Go through [the checklist](../../../designs/README.md#reviewing-a-design) item by item. The review
says for each whether it holds, with the reason; a short line is enough when it plainly does.
Where the checklist asks for judgment, argue it rather than asserting it:
- **The problem is real:** the evidence is cited, and it shows the problem at the size claimed.
- **The justification is enough** ([process.md](../../../docs/process.md#before-a-design-size-the-problem-and-the-fix)):
  - Where did the problem come from? If from one run, one answer or one end-to-end thread, the
    design must count it offline across the run archive (`/mnt/cluster-data/k8srca-runs`,
    [run-archive.md](../../../docs/run-archive.md)) and the scenario suite: how often, in which
    scenarios, at what cost. No count is Required.
  - Check the count yourself where you can: a short script over the archive is cheap, and a
    problem that occurs in a handful of diagnoses does not need a design.
  - Is the cheapest test that could kill the idea run before approval, not after?
- **The approach is broad enough:**
  - Would it help on a failure nobody has recorded? For each part, name the cases it serves.
    A part that serves only the question or scenario that prompted it is a finding unless the
    design shows it recurs.
  - Does it code in advance what the agent could work out from what the tools return (a fact,
    a check, a ranking rule, a prompt line for one case)? We use an LLM agent to handle
    failures nobody foresaw; a design that narrows what counts as evidence must say what it
    costs the agent on the long tail.
  - What else could it disturb? A prompt line or check aimed at one behaviour can change
    others (016's citation paragraphs cut how often the agent recorded its own facts). The
    design names it and the plan measures it; if neither does, that is Required.
- **The goal can be checked:** name how someone would tell it was met. If you cannot, say what is
  missing.
- **The alternatives are real:** is there an approach the design did not consider that you would
  try first? Say what it is and why it might win. A rejection without a reason is a finding.
- **It aims high enough:** what would the highest-impact version be, and does the design say why
  it is or is not that? A plan that predicts "can't tell" has not answered this.
- **It fits the other designs and the code:** a reference document it contradicts without saying
  so, a section of another design it replaces without that design saying so
  ([designs/README.md](../../../designs/README.md#index)'s rules), a term used without definition
  or a glossary entry.

Then the parts that differ from code review:
- **Constitution.** A design that touches a rule either keeps it or proposes the change openly.
  Look hardest at the architecture rules (A1 to A8) and at P5: only the one design marked `*` in
  the [index](../../../designs/README.md#index) may spend the live-evaluation budget or change the
  measured agent.
- **Is a design needed at all?** If the change is a bug fix, tooling inside the architecture or
  documentation, an issue was enough
  ([when to write a design](../../../designs/README.md#when-to-write-a-design)); say so.
- **Front matter and index.** The front matter has every property
  ([writing.md](../../../docs/writing.md#front-matter-for-designs-and-plans)), `last_updated` is
  today's change, and a status change updates the index row in the same PR. Anything not built is
  labelled where it appears ([writing.md, "Accuracy"](../../../docs/writing.md#accuracy)).
- **The adversarial review before approval.** A design moving from draft to approved needs one
  review that argues against it, posted as an issue labelled `design-input` and linked from the
  design ([designs/README.md](../../../designs/README.md#an-adversarial-review-before-approval)).
  This PR review is not that review. If the PR approves a design and no such issue is linked, that
  is Required. If the user asked you for that review itself, follow that section instead: a fresh
  reading that argues the strongest case against the design, posted as the `design-input` issue
  the section describes, not as a PR comment.

## 3. The plan

For each step:
- **The five fields** are filled in before the step is built: hypothesis, expected effect, whether
  the measurement can see the effect at the planned number of runs, budget, and what finishes or
  stops the step ([process.md §1](../../../docs/process.md#1-plan-the-measurement-before-building)).
  A step whose expected effect is inside the noise at an affordable number of runs gets an offline
  evaluation or a judgment call, not a live run; check the arithmetic against the noise the
  regression rule uses
  ([004 §6.4](../../../designs/004-scenario-testing.md#64-sampling-and-the-regression-rule)).
- **A step that changes no agent behaviour** needs only what it delivers and how it is tested.
- **Each step has an issue,** a sub-issue of the design's issue.
- **Side effects are measured:** a step that changes prompts, skills or host checks measures
  the behaviour the design says it could disturb, not only its target.
- **The instrument stays frozen:** no step changes the grader, a truth file or a checklist while
  the design is measured ([constitution P3](../../../docs/constitution.md#p3-the-measuring-instrument-is-frozen-for-the-length-of-a-design)).

For a plan that records results rather than proposing steps:
- The results table has the outcome and the decision for each step, and a checkpoint where one is
  due ([process.md §3](../../../docs/process.md#3-the-checkpoint)).
- If one of [process.md's warning signs](../../../docs/process.md#2-tripwires) has fired and no
  checkpoint answers it, that is the first finding in the review
  ([constitution P2](../../../docs/constitution.md#p2-warning-signs-stop-work-and-a-stop-ends-in-a-decision)).
- Results that cite a run link the journal entry or the run file, and the numbers in the plan
  match it.

## 4. Scope, tests and evaluations

Scope works as in [pr-review §6](../pr-review/SKILL.md#6-scope-required-follow-on-or-a-decision).
For a design, "unrelated" means outside the problem the design's issue states. An idea for a
different design is follow-on work, not a reason to widen this one.

A PR with only a design or plan in it calls for no tests and no evaluations. Say so under Tests
and evaluations. If the PR also changes code, review that code as pr-review says. If it records
results, check that the runs it cites happened as the plan said.

## 5. Write and post the review

As in [pr-review §7](../pr-review/SKILL.md#7-write-and-post-the-review), with one more section
after the summary:

```markdown
### Design checklist
- **Problem is real:** holds / does not hold: <reason>
- **Justification is enough:** ...
- **Approach is broad enough:** ...
- **Goal can be checked:** ...
- **Keeps the constitution:** ...
- **Fits the other designs and the code:** ...
- **Alternatives are real:** ...
- **Aims high enough:** ...
- **Plan's first steps are measurable:** ...
- **A newcomer could read it:** ...
```

Put each item that does not hold under Required or Needs a human decision too, with the context
the approver needs. The checklist line says only where it stands.
