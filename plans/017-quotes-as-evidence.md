---
id: "017"
title: Quotes from tool results as evidence
design: designs/017-quotes-as-evidence.md
owner: Jeff Fischer
issue: 87             # the design's parent issue; the implementation issue #95 and its step sub-issues sit under it
status: in progress
last_updated: 2027-01-02
---

# Plan 017 — Quotes from tool results as evidence

Design: [017 — Quotes from tool results as evidence](../designs/017-quotes-as-evidence.md).
Issues: the design's issue is [#87](https://github.com/BenedatLLC/k8srca/issues/87). The
implementation issue is [#95](https://github.com/BenedatLLC/k8srca/issues/95), a sub-issue of #87; each step is a sub-issue of [#95](https://github.com/BenedatLLC/k8srca/issues/95) and
is blocked by the one before it: step 1 [#96](https://github.com/BenedatLLC/k8srca/issues/96), step 2 [#97](https://github.com/BenedatLLC/k8srca/issues/97), step 3 [#98](https://github.com/BenedatLLC/k8srca/issues/98).

This plan builds design 017 on one branch and measures it in three steps, following
[design §6](../designs/017-quotes-as-evidence.md#6-how-we-will-know-it-worked). Step 1 builds everything and checks it offline
against the archive, at no cost. Step 2 runs three small paid checks: the baseline's first drafts
graded, the derivation-marker pilot, and one end-to-end run for follow-up turns. Step 3 runs the
scenario suite at n=3 against the 2026-12-29 baseline. Nothing merges to `main` before step 3
passes, and constitution A5 changes in the same pull request
([design §3.7](../designs/017-quotes-as-evidence.md#37-how-it-keeps-the-constitution)). When step 1 starts, 017 becomes the
measured design ([constitution P5](../docs/constitution.md#p5-one-measured-design-at-a-time)).

The diagram shows the order of the steps. All of them are planned.

```mermaid
flowchart LR
    S1["Step 1: build, unit tests,<br/>run over the archive"] --> S2["Step 2: drafts graded,<br/>marker pilot, one e2e run"]
    S2 --> D2{"marker used<br/>and checkable?"}
    D2 -. "yes: keep it" .-> S3["Step 3: scenario suite<br/>at n=3"]
    D2 -. "no: take it out" .-> S3
    S3 -.-> M["Merge to main with A5,<br/>k8srca sync"]

    classDef planned stroke-dasharray: 5 5
    class S1,S2,D2,S3,M planned
```

## Delivery

All the steps are delivered as one pull request, as for 016 (owner, 2026-12-27): a branch named
for the implementation issue, from `main` once this plan has merged, with `Fixes` for the
implementation issue and its sub-issues. Each step is its own commit or commits, and the results
table is filled in on the branch as each step ends. A part a step drops, such as the derivation
marker if step 2's pilot takes it out, is removed from the branch before the pull request merges.
The pull request also amends constitution A5 with the text in
[design §3.7](../designs/017-quotes-as-evidence.md#37-how-it-keeps-the-constitution), and records both developers' agreement on
it, as the constitution requires.

## Budget and calendar

| Step | Model spend | Work |
| --- | --- | --- |
| 1 | $0 | about a week |
| 2 | at most $12: about $3 to grade the baseline's drafts, $3–5 for the pilot, at most $3 for the end-to-end run | a day |
| 3 | about $23, at most $35: $17 of sessions, $3 to grade the answers, $3 to grade their drafts | a day |
| **Total** | **at most $47** | **about 2 weeks** |

Step 3's figures use the 2026-12-29 baseline: 45 runs cost $16.54 of sessions
([baseline.md](../docs/baseline.md)). The end-to-end test prints its cost, so step 2 stops if its
one run passes $3.

## Warning signs for this design

These add to [process.md §2](../docs/process.md#2-tripwires)'s; any one stops work for a
checkpoint.

1. **A rule, limit or bound changed after the run it governs began.** Everything under "Fixed
   before step 1" is fixed here so the runs cannot choose it; changing one afterwards is the
   instrument moving.
2. **A prompt or skill line beyond the design's.** The agent is told what
   [design §3.6](../designs/017-quotes-as-evidence.md#36-what-the-agent-is-told) gives, and the derivation marker's sentence if step 2
   keeps it. A further line written from one session is process.md's warning sign 3.
3. **Fact recording falls.** Fewer sessions recording a fact of their own than the bound below
   stops step 3, as in [plan 016's step 4](016-citation-coverage.md#step-4--the-scenario-suite-at-n3-as-a-regression-guard), before anything else changes.

## Fixed before step 1

The values the design leaves to the plan, fixed here:

- **Quote marker:** `[R<n>: "<quote>"]`, 4 to 200 characters after whitespace is made single;
  it ends at the first `"]`, and a `"` before that is part of the quote
  ([design §3.1](../designs/017-quotes-as-evidence.md#31-a-quote-marker)).
- **Figures read in another format** ([design §3.3](../designs/017-quotes-as-evidence.md#33-figures-read-whole-in-another-format-or-worked-out), rule 2): Kubernetes quantities
  (`Ki`, `Mi`, `Gi`, `m`, with decimal and binary prefixes), ISO 8601 durations, milliseconds
  and seconds; equal after rounding to the figure's stated precision; within 5% when the figure
  is marked "~", "about", "roughly" or "nearly"; at least the stated value when it ends in "+".
- **Figures worked out in their sentence** (rule 3): a share, ratio, span between two times,
  sum, difference or product of two inputs in the same sentence that pass themselves; compared
  as in rule 2.
- **Lookup** ([design §3.4](../designs/017-quotes-as-evidence.md#34-revision-findings-that-say-where-the-figure-is)): the result line sharing the most words with the
  figure's sentence, then the shortest span of it covering the figure and those words; a figure
  with a unit never looked up by its number alone; one- and two-digit numbers looked up in facts
  only.
- **Masking** ([design §3.2](../designs/017-quotes-as-evidence.md#32-what-the-reader-sees-and-where-each-note-says-it-came-from)): values of keys and labels named `password`, `passwd`,
  `secret`, `token`, `apikey`, `api_key`, `auth`, `credential` or `private_key` (any case, as
  a whole word or a suffix such as `db_password`); `Bearer` and `Basic` authorization values;
  unbroken runs of 32 or more base64 or hex characters. Each printed as `***`.
- **Derivation marker** ([design §3.5](../designs/017-quotes-as-evidence.md#35-figures-no-check-can-source), choice e):
  `[= <expression>]` with `+`, `−` or `-`, `×` or `*`, `/` and parentheses; operands are fact
  ids, quote markers' figures, or numbers the expression states; the result compared as in
  rule 2.
- **Samples,** each drawn with a seed recorded in the results table: 30 quotes from step 3's
  final answers, labelled for whether each backs its sentence; every quote in a step 3 answer
  whose draft and final differ on a cause item or the diagnosis.
- **Pilot keep rule** (step 2): the marker stays if, in the six runs with its instruction, it is
  written in at least half the answers that state a figure worked out beyond its sentence, and
  the host can evaluate at least 80% of the markers written.
- **Side-effect bounds** for step 3, from the baseline's 45 runs (mean, with the standard
  deviation of one run):
  - sessions recording a fact of their own: at least 13 of 45 (baseline 19; 13 is two standard
    errors below it);
  - answer length: mean at most 4,490 characters (baseline 3,590, sd 860), 25% above, since
    quote notes are longer than fact notes;
  - tool calls per session: mean between 18 and 30 (baseline 24.1, sd 15);
  - cost per session: mean at most $0.46 (baseline $0.37, sd $0.23).

## Step 1 — Build everything and run it over the archive

**Issue:** [#96](https://github.com/BenedatLLC/k8srca/issues/96).

| | |
| --- | --- |
| **Hypothesis** | The quote check, the figures check's three rules, the lookup, the source descriptions and the masking can be built as the design describes, and the built code finds a source for the same dropped figures the simulation did |
| **Expected effect** | Over the archive's 564 checkable dropped figures, the built code names a source for 363 (64%), within 10 figures; on the baseline, for 42 of 68 |
| **Can we see it?** | Deterministic: the same code over the same archive. No live run |
| **Budget** | $0; about a week |
| **Done and stop** | Done when everything below is built on the branch, the hermetic suite passes, and the archive run is in the results table. Stop for a checkpoint if the built code differs from the simulation by more than 10 figures and the difference is not explained by a deliberate difference the journal records |

Builds the host code and the agent's lines, with unit tests on synthetic results and facts; none
of it is seen by an agent until step 2.

- [x] Quote markers parsed and checked word for word against the result they name, in its text
  and structured content, with the closing-`"]` rule
- [x] The figures check reads a cited quote; times, dates and durations read whole; rules 2 and 3
- [x] The revision turn's findings name the fact, or offer the line, that states a flagged figure
- [x] Each note's source described from the saved call: the common tools' descriptions, the
  generic form for any other tool, arguments as written with secrets masked, the time in UTC
- [x] The derivation marker, evaluated by the host
- [x] The skill's and the investigator's lines ([design §3.6](../designs/017-quotes-as-evidence.md#36-what-the-agent-is-told)), and the marker's
  sentence behind a switch for step 2's pilot
- [x] Tests: each marker form, the closing-`"]` rule, rules 2 and 3 on figures the simulation
  found, masking with a secret of each kind planted in a Prometheus query and a search pattern,
  a follow-up turn citing a result from an earlier turn
- [x] The archive run, with the built code, in the journal

## Step 2 — Small paid checks before the full run

**Issue:** [#97](https://github.com/BenedatLLC/k8srca/issues/97).

| | |
| --- | --- |
| **Hypothesis** | The agent writes the derivation marker where it states a figure worked out beyond its sentence, in a form the host can evaluate; a quote on a follow-up turn resolves like a fact marker |
| **Expected effect** | The pilot's keep rule above met; the end-to-end run's follow-up answers pass the checks with any quotes they cite resolved |
| **Can we see it?** | The pilot is a check of use and form at two runs per arm and three scenarios; it cannot show a side effect is absent, and no side effect is judged here ([design §6](../designs/017-quotes-as-evidence.md#6-how-we-will-know-it-worked)). The end-to-end run is an operational check. The drafts' grading is the baseline for step 3's target |
| **Budget** | At most $12; a day |
| **Done and stop** | Done when the baseline's 45 drafts are graded, the pilot's six runs with and six without the marker are counted, and the end-to-end run is read. The marker comes out before step 3 if the keep rule is not met. Stop if a follow-up quote fails to resolve, or the budget is reached |

The pilot runs itbench-24, itbench-31 and itbench-80, twice each with the marker's sentence and
twice without. Fact recording and revision turns are counted and recorded, and judged in step 3.

- [x] The baseline's 45 first drafts graded once each against their checklists, as the
  [retro](../docs/journal/2026-12-30-016-retro.md#the-revision-turn-measured-offline) did: cause items and diagnoses lost between draft and final
- [x] The pilot: 12 runs, the markers written, malformed and evaluated, in the journal
- [x] One run of the end-to-end test (`K8SRCA_TEST_LIVE=1 uv run pytest tests/test_e2e_slack.py`),
  its follow-up answers read for quotes ([design §7](../designs/017-quotes-as-evidence.md#7-open-questions)'s open question)
- [x] The marker kept or removed, recorded in the results table

## Step 3 — The scenario suite at n=3, against the 2026-12-29 baseline

**Issue:** [#98](https://github.com/BenedatLLC/k8srca/issues/98).

| | |
| --- | --- |
| **Hypothesis** | With quotes and the extended figures check, the revision turn keeps the evidence the diagnosis rests on, without the side effects 016's citation lines had |
| **Expected effect** | Cause items lost between draft and final at most half of step 2's baseline count, and no more diagnoses lost than on the baseline; of the flagged figures a fact, a quote or a rule can source, at least 80% kept; of all flagged figures, at most 45% dropped (84% on the baseline) |
| **Can we see it?** | The figures are counts over 45 answers: on the baseline 68 of 81 flagged figures were dropped, so a fall to 45% is about 30 figures, well beyond run-to-run noise. The cause-item target rests on step 2's count; if that count is under 6, a halving cannot be told from chance and the checkpoint reads it as a judgment, saying so. The guard is the regression rule of [004 §6.4](../designs/004-scenario-testing.md#64-sampling-and-the-regression-rule) at n=3 |
| **Budget** | About $23, at most $35; a day |
| **Done and stop** | Done when all 15 scenarios have run 3 times, the targets are read, and no scenario regresses. Stop for a checkpoint on: a scenario that regresses; a side effect outside its bound above (the derivation marker is the first thing taken out); more than 3 of the 30 sampled quotes not backing their sentence |
| **Also counted** | The flagged figures still without a source, with a labelled sample of 30, for choice (d) in [design §3.5](../designs/017-quotes-as-evidence.md#35-figures-no-check-can-source). Every quote in an answer whose draft and final differ on a cause item or the diagnosis, labelled for whether it backs its sentence, so a lost cause item can be traced to an unsupported quote (the final design review's point, [PR #92](https://github.com/BenedatLLC/k8srca/pull/92#pullrequestreview-6586443578)) |

Runs every scenario: `uv run k8srca scenario run <all 15> --n 3 --local-skill k8s-rca --save F`,
then `uv run k8srca scenario compare F`, read with the regression rule
([process.md §6](../docs/process.md#6-two-loops)); grades each run's first draft as step 2 did.

- [ ] The 15 scenarios listed in the issue before the run
- [ ] The run, its comparison, the drafts graded, the counts, the two labelled samples and a
  journal entry
- [ ] Documents updated before merge: [010 §5.2](../designs/010-facts-and-short-answers.md#52-footnotes-and-the-host-checks),
  [001 §7.2](../designs/001-architecture.md#72-a-turn), the glossary's Fact marker and Quote
  marker entries, and constitution A5 ([design §5](../designs/017-quotes-as-evidence.md#5-what-it-changes))
- [ ] After merge: `k8srca sync`, and the scenarios' archived runs pushed with
  `k8srca archive push`

## Results

| Step | Plan | Outcome | Decision |
| --- | --- | --- | --- |
| 1 | Built code names a source for 363 of 564 dropped figures, within 10 | 370 of 564, and 46 of 68 on the baseline (42 planned); the remaining differences from the simulation are deliberate ([journal](../docs/journal/2027-01-02-017-step1.md)) | |
| 2 | Drafts graded; marker kept if used and checkable; follow-up quotes resolve | Drafts: the retro's grading reused; 1 cause item and 1 diagnosis lost at revision, under 6, so step 3's primary target is a judgment. Marker written in about 1 of 4 answers that needed it (rule: half), so removed. End-to-end: 13 passed; no follow-up quoted a result, so the open question is answered only by the unit test. About $8.50 ([journal](../docs/journal/2027-01-02-017-step2.md)) | Marker removed; `closed_world` skips quote notes; the knowledge-base sentence added (checkpoint below) |
| 3 | Fewer cause items lost at revision; figures targets; no regression; side effects within bounds | | |

### Checkpoints

**Step 2, after the pilot (owner, 2027-01-02).** The pilot found two things outside step 2's
questions ([journal](../docs/journal/2027-01-02-017-step2.md)):
- quotes of access-log lines carry request ids that the `closed_world` check failed as invented
  (4 of 12 runs). **Decided:** the check no longer reads the text of quote notes, which the host
  has checked word for word; an instrument change made before step 3, with a test.
- no session recorded a fact of its own (0 of 12; the bound for step 3 is 13 of 45). **Decided:**
  check offline whether those facts matter before changing the bound. They do: without them
  `kb_query.py open`'s leader changes in 98 of 109 archived sessions (15 of 17 on the baseline).
  The bound stands. **Decided:** add to the skill that a quote does not reach the knowledge base
  (design §3.6), piloted on jvm-oom-with-metrics, liveness-probe-wrong-port and itbench-24 twice
  each: 3 of 6 sessions recorded a fact of their own (7 of 9 on the baseline), 6 of 6 diagnosed.
