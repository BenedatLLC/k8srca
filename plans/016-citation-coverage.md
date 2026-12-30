---
id: "016"
title: How much of an answer its citations must cover
design: designs/016-citation-coverage.md
owner: Jeff Fischer
issue: 70             # the design's parent issue; each step is a sub-issue
status: done in part
last_updated: 2026-12-29
---

# Plan 016 — How much of an answer its citations must cover

Design: [016 — How much of an answer its citations must cover](../designs/016-citation-coverage.md).
Issues: the design's issue is [#70](https://github.com/BenedatLLC/k8srca/issues/70); the
implementation work is [#78](https://github.com/BenedatLLC/k8srca/issues/78), a sub-issue of it, and each step below is a sub-issue of
[#78](https://github.com/BenedatLLC/k8srca/issues/78), blocked by the one before it.

This plan builds and measures design 016's four changes on the design's branch, and merges each
only after the steps that measure it pass ([design §3.4](../designs/016-citation-coverage.md#34-when-it-is-merged-and-the-constitution)).
The steps keep the numbers of [design §6](../designs/016-citation-coverage.md#6-how-we-will-know-it-worked). Step 1 settles
offline, at no cost, whether the word check is kept, the range limit, and how large case 3 is.
Step 2 builds the rest and tests it. Steps 3 and 4 are the live runs, which spend the
live-evaluation budget: 016 is the measured design
([constitution P5](../docs/constitution.md#p5-one-measured-design-at-a-time)), and the owner
decided on 2026-12-27 that it is evaluated before any part merges to `main`.

The diagram shows the order of the steps and where one can stop the word check. All of them are
planned.

```mermaid
flowchart LR
    S1["Step 1: offline count<br/>over saved answers"] --> D1{"word check flags<br/>too many correct<br/>sentences?"}
    D1 -. "no" .-> S2["Step 2: build the rest,<br/>unit tests"]
    D1 -. "yes: build without it" .-> S2
    T["E2E test builds agents<br/>from the working tree"] -.-> S3
    S2 -.-> S3["Step 3: end-to-end,<br/>ten runs read by hand"]
    S3 -.-> S4["Step 4: scenario suite<br/>at n=3"]
    S4 -.-> M["Merge to main,<br/>k8srca sync"]

    classDef planned stroke-dasharray: 5 5
    class S1,D1,S2,T,S3,S4,M planned
```

## Delivery

All the steps are delivered as one pull request (owner, 2026-12-27): branch `78-…` from `main`
once this plan has merged, with `Fixes` for [#78](https://github.com/BenedatLLC/k8srca/issues/78)
to [#83](https://github.com/BenedatLLC/k8srca/issues/83). The reason: no part merges before steps 3
and 4 measure it ([design §3.4](../designs/016-citation-coverage.md#34-when-it-is-merged-and-the-constitution)), so the work
reaches `main` together anyway. Each step is its own commit or commits, so the pull request can be
reviewed step by step, and the results table is filled in on the branch as each step ends. A part
a step drops, such as the word check if step 1 stops it, is taken out of the branch before the
pull request merges, not merged and reverted.

## Budget and calendar

| Step | Model spend | Work |
| --- | --- | --- |
| 1 | $0 | about a week, most of it reading samples by hand |
| 2 | $0 | about a week |
| 3 | at most $30 (ten runs of the end-to-end test) | a day |
| 4 | about $12–35, at most $40 (45 scenario runs and their grading) | a day |
| **Total** | **at most $70** | **2 to 3 weeks** |

Step 4's figure uses [development.md](../docs/development.md#evaluations-cheapest-first)'s $0.20–0.70
a scenario run and about $0.07 to grade each answer. Step 3's cost per run is not recorded: one run
of the end-to-end test is three threads of two short turns, and the test prints its cost, so the
first run checks the figure and the step stops if the ten would pass the cap
([process.md §2](../docs/process.md#2-tripwires), warning sign 5).

## Warning signs for this design

These add to [process.md §2](../docs/process.md#2-tripwires)'s; any one stops work for a
checkpoint.

1. **A word list or a threshold changed after its count began.** The word lists, the fact-key
   classification, the flag-rate threshold, the sample sizes and the revision-turn ceilings are
   fixed below before step 1 runs; changing one afterwards is the instrument moving.
2. **A prompt or skill line written from one session.** The prompt lines are the two the design
   gives ([design §3.6](../designs/016-citation-coverage.md#36-which-tool-calls-the-agent-makes)); a further line from a single
   failing run is warning sign 3 of process.md.
3. **A fourth form.** If step 3 turns up a way an answer looks cited that none of the design's
   four cases describe, the step stops for a checkpoint rather than a fix
   ([#70](https://github.com/BenedatLLC/k8srca/issues/70) exists because of that pattern).

## Fixed before step 1

The values the design leaves to the plan ([design §7](../designs/016-citation-coverage.md#7-open-questions)), fixed here so the
count cannot choose them:

- **Word lists**, as in [design §3.3](../designs/016-citation-coverage.md#33-a-check-for-comparison-and-status-words)'s table:
  leader words "most", "fewest", "least", "no other", "the only"; quantifiers "all", "every",
  "none", "only"; status words "running", "pending", "failed", "succeeded", "completed". Whole
  words, any case; "most likely" excluded.
- **Fact-key classification:** comparison: `pods_by_namespace`; aggregate: the comparison facts,
  `pods_ready`, `workloads_ready`, `nodes_ready`, `killed_in_every_retained_life`; phase:
  `pods_phase`, `pod_failed`, `pods_succeeded`, and `pods_by_namespace` where it states Running
  counts; every other key the facts layer states today: none.
- **Flag-rate threshold:** the word check is not merged if more than 25% of the sampled flags are
  sentences a reader finds correct.
- **Range limit:** 10, the longest range read as a real citation in
  [#57](https://github.com/BenedatLLC/k8srca/issues/57)'s pass (`[F5-F14]`). The count reports
  every range; if one read as a real citation is longer, the results table records it and the
  limit stays 10 unless the owner changes it before step 2 builds.
- **Samples,** drawn with a fixed seed recorded in the results table:
  - flags: every flag if there are 60 or fewer, otherwise 60 at random;
  - passes: 40 sentences the word check passes that hold a listed word, read for a fact of the
    right kind about the wrong subject;
  - case 3: 80 finding sentences ("Why" and "Ruled out"), 40 with markers and 40 without, each
    labelled stated, stated in part, or not stated by its cited facts, and separately true,
    false, or cannot tell.
- **Revision-turn ceilings** for step 3: thread 3.3 stops the step if more than 18 of its 20 turns
  need a revision (it was 8 of 10 in [#69](https://github.com/BenedatLLC/k8srca/pull/69)'s
  runs); thread 1.1's follow-up if more than 2 of its 5 do (none of 5 in #69's).

## Step 1 — Count the forms and the word check's flags on saved answers

**Issue:** [#79](https://github.com/BenedatLLC/k8srca/issues/79).

| | |
| --- | --- |
| **Hypothesis** | The marker normalising reads most of the about 14 off-form answers meant as real citations; the word check flags comparisons and status words that no fact of the right kind backs, and few correct sentences |
| **Expected effect** | Off-form markers meant as citations fall from about 14 of 457 answers to near none; the word check's flags are at most 25% correct sentences |
| **Can we see it?** | Deterministic counts over fixed answers, and hand labels on fixed samples. With 60 flags, a 25% rate has a 95% interval of about ±11 points, so a reading between 15% and 35% is a judgment the owner makes and says so |
| **Budget** | $0; about a week |
| **Done and stop** | Done when the counts and the three labelled samples are in the results table. Stop for the word check alone (it is not merged, and steps 2 to 4 go on without it) if more than 25% of the sampled flags are correct sentences |

Builds the marker normalising and the word check as host code with unit tests, not yet wired
into the orchestrator, and a script that runs them over the 457 saved scenario answers and
#69's end-to-end answers.

- [x] Marker normalising: lists, ranges up to the limit, a claim in brackets left flagged
- [x] Word check, with the word lists and the key classification above (dropped by the count;
  kept as the count's instrument in `tests/citation_eval/words_016.py`)
- [x] The count script, its output saved to `docs/journal/`
- [x] Hand labels for the three samples, in the journal entry: the flags and the 80 case-3
  sentences; the passes not needed once the check was dropped
- [x] Tests

## Step 2 — Build the comparison facts and wire everything in

**Issue:** [#80](https://github.com/BenedatLLC/k8srca/issues/80).

| | |
| --- | --- |
| **Hypothesis** | The comparison facts, the normalising, the word check (if step 1 kept it) and the prompt lines can be built as the design describes, each unit-tested on recorded results and saved answers |
| **Expected effect** | On the agent, none measured here: this step changes the agent's behaviour, and steps 3 and 4 measure that change. Here, every unit test of [design §6](../designs/016-citation-coverage.md#6-how-we-will-know-it-worked) step 2 passes |
| **Can we see it?** | Not with a live run in this step; that is steps 3 and 4. The unit tests are deterministic. Nothing from this step merges to `main` before steps 3 and 4 pass ([design §3.4](../designs/016-citation-coverage.md#34-when-it-is-merged-and-the-constitution)) |
| **Budget** | $0; about a week |
| **Done and stop** | Done when everything below is built on the branch and the hermetic suite passes. Stop for a checkpoint if a part cannot be built as the design says without changing the design |


- [ ] Facts carry the time they were read; a re-read records its time
  ([design §3.1](../designs/016-citation-coverage.md#31-comparison-facts-derived-across-results))
- [ ] A fact such as "default has no pods" for an empty namespace; a call with no namespace recorded in
  `source`
- [ ] `pods_by_namespace`, the comparison fact, derived after each append to `facts.jsonl`: a
  leader only from one complete result, complete relative to a namespace list whose read time it
  names, ties named as ties with whether the leader is unique recorded, what it does not cover
  named, the newest read used
- [x] ~~Every fact key classified, and the unit test that fails on an unclassified or stale key~~:
  dropped with the word check, which was its only reader (step 1)
- [x] The host runs the normalising; a claim in brackets that survives the revision posted with
  no note and the "Not checked" line
  ([design §3.2](../designs/016-citation-coverage.md#32-reading-the-marker-forms-the-agent-writes)).
  Step 1 dropped the word check
- [x] The two prompt lines and SKILL.md's line ([design §5](../designs/016-citation-coverage.md#5-what-it-changes)), the
  SKILL.md line narrowed to leader words after step 1 (owner, 2026-12-27)
- [x] The k8stools request on `get_pod_summaries`' description, filed upstream: [k8stools#50](https://github.com/BenedatLLC/k8stools/issues/50)
  (2026-12-27). Its release is adopted in a change of its own after this design merges, not on
  this branch, so step 3 measures the prompt lines alone
  ([development.md](../docs/development.md#upstream-changes-to-k8stools): a new k8stools goes in
  between measurements, never during one)
- [ ] Tests: the unit tests of [design §6](../designs/016-citation-coverage.md#6-how-we-will-know-it-worked) step 2

## Step 3 — Ten end-to-end runs, read by hand

**Issue:** [#82](https://github.com/BenedatLLC/k8srca/issues/82).
**Needs first:** [#81](https://github.com/BenedatLLC/k8srca/issues/81), for the end-to-end test to build its agents and skill from the
working tree, as the scenario runner does ([design §3.4](../designs/016-citation-coverage.md#34-when-it-is-merged-and-the-constitution)).
Tooling, with tests; it changes no agent.

| | |
| --- | --- |
| **Hypothesis** | With the comparison fact and the prompt lines, the investigator lists pods in one call and the posted answer to thread 3.3 cites the comparison fact and passes the checks |
| **Expected effect** | One call over every namespace in at least 9 of 10 runs (4 of 8 today); the comparison fact cited and the checks clean on the posted answer in at least 8 of 10 |
| **Can we see it?** | At the 8 sessions' rate of 4 in 8, nine of ten by chance has a probability of about 1%, so the one-call criterion can tell the prompt lines from no change. The citation criterion is an operational check of built code, not a measured effect ([design §6](../designs/016-citation-coverage.md#6-how-we-will-know-it-worked)) |
| **Budget** | At most $30; a day |
| **Done and stop** | Done when both criteria are met over ten runs of thread 3.3 and thread 1.1's follow-up is read in the first five. Stop: an answer the checks pass that cites a comparison fact for a claim it does not make; revision turns past the ceilings above; the cost cap reached. If the one-call criterion alone fails, the checkpoint decides whether the coordinator is given `get_pod_summaries` ([design §7](../designs/016-citation-coverage.md#7-open-questions)) |

Runs `K8SRCA_TEST_LIVE=1 uv run pytest tests/test_e2e_slack.py` ten times on the branch, and
reads each run's sessions by hand.

- [ ] The end-to-end test builds its agents and skill from the working tree
- [ ] Ten runs, each recorded in a journal entry: calls per session, the posted answers, the
  checks run again on them, and the revision turns per thread

## Step 4 — The scenario suite at n=3, as a regression guard

**Issue:** [#83](https://github.com/BenedatLLC/k8srca/issues/83).

| | |
| --- | --- |
| **Hypothesis** | The changes do not make diagnosis answers worse: the normalising changes what a diagnosis is asked to revise, the comparison fact adds a note, and the prompt lines may change how pods are listed |
| **Expected effect** | No scenario regresses under the regression rule |
| **Can we see it?** | The regression rule of [004 §6.4](../designs/004-scenario-testing.md#64-sampling-and-the-regression-rule) at n=3 is what the suite can tell; an improvement is not expected and is not claimed |
| **Budget** | About $12–35, at most $40; a day |
| **Done and stop** | Done when all 15 scenarios have run 3 times and none regresses. A scenario that regresses stops the step for a checkpoint |
| **Also counted** | For step 3's keep-or-remove decision: per scenario, the sessions with a `get_pod_summaries` call over every namespace, and the size of their tool results, against the archived sessions before 016 (`tests/citation_eval/listings_016.py`). Before: 2 of 309 sessions with saved evidence, both in itbench-33-invalid-node-selector |

Runs every scenario, since every diagnosis answer is reached:
`uv run k8srca scenario run <all 15> --n 3 --local-skill k8s-rca --save F`, then
`uv run k8srca scenario compare F`, read with the regression rule
([process.md §6](../docs/process.md#6-two-loops)).

- [x] The 15 scenarios listed in the issue before the run
- [x] The run, its comparison, the listing count and a journal entry
- [ ] Documents updated once merged: [010 §5.2](../designs/010-facts-and-short-answers.md#52-footnotes-and-the-host-checks),
  [001 §7.2](../designs/001-architecture.md#72-a-turn), the glossary, and
  [development.md](../docs/development.md)'s rules for a new fact, tool, knowledge-base entry or
  skill ([design §5](../designs/016-citation-coverage.md#5-what-it-changes))

## Results

| Step | Plan | Outcome | Decision |
| --- | --- | --- | --- |
| 1 | Offline count; word check kept or not | 498 scenario answers (not 457: runs added since) and 63 end-to-end. Off-form answers 36 → 25, markers 58 → 36; of those left, most are claims in brackets, and 8 are ranges past 10. The word check flagged 2040 words in 412 of the 417 scenario answers that cite facts; of 60 sampled flags, at least 33 (55%) are correct sentences, against a 25% threshold. Case 3: of 40 marked finding sentences, 28 stated by their cited facts, 12 in part, none contradicted; of 40 unmarked, 14 observations (2 stated by an uncited fact), the rest architecture, inference or knowledge. [the journal](../docs/journal/2026-12-27-016-step1.md) | Word check not merged; SKILL.md's line narrowed to leader words; a leader-word check is [#85](https://github.com/BenedatLLC/k8srca/issues/85); range limit stays 10 by the plan's rule |
| 2 | Build and unit tests | Built: marker normalising, read times, the comparison fact, the prompt lines; the word check moved out of host code. 1843 passed, 7 skipped | Done |
| 3 | Ten end-to-end runs | One call over every namespace in 10 of 10 (criterion: 9). The comparison fact cited in 0 of 10 (criterion: 8): no session read the namespace list, so it named no leader, and every answer cited kube-system's own fact for "the most". Revision turns 13 of 20 (ceiling 18); thread 1.1's follow-up 0 revised. $0.86. [The journal](../docs/journal/2026-12-27-016-step3.md) | Closed (owner, 2026-12-28); its comparison fact and one-listing lines taken out before merging (owner, 2026-12-29) |
| 4 | Scenario suite at n=3 | 45 runs, $16.99 in sessions. Three scenarios regress under the rule (itbench-24, itbench-80, jvm-oom-with-metrics), against a baseline from 2026-11-01 that predates more than ten agent changes on main. Listings over every namespace: 1 of 45 (before: 2 of 309). [The journal](../docs/journal/2026-12-28-016-step4.md) | SKILL.md's two paragraphs taken out, then the comparison fact and one-listing lines too (owner, 2026-12-29); step 4 closed |

### Checkpoints

**Step 3, 2026-12-27.** The citation criterion failed: 0 of 10 against 8. The one-call criterion
passed, 10 of 10.

- *Was the hypothesis wrong?* In part. The prompt lines changed the calls as predicted. That the
  answer would then cite the comparison fact rested on the fact naming a leader, which design
  §3.1 allows only with a namespace list; with the namespaces left out of the brief, as §3.6 asks,
  the coordinator stopped reading the list. The two changes work against each other.
- *Was the measurement unable to see the effect?* No: both criteria were read directly from the
  ten sessions' facts and answers.
- *Is the implementation incomplete?* No: it does what §3.1 says. The rule is stricter than it
  needs to be, since one result over every namespace already lists every pod, and a namespace
  absent from it has none.

Also seen: SKILL.md's leader line was ignored in all ten runs; the answers named a leader from a
per-namespace fact. No host check catches that now that the word check is dropped (#85).

Decision (owner, 2026-12-28): step 3 is closed provisionally. Its two narrow parts, the
comparison fact and the two prompt lines asking for one pod listing over every namespace, are kept
for step 4, which also counts how often diagnoses list pods over every namespace. On step 4's
results the owner keeps them or takes them out before the pull request merges. The reason: they
back one kind of question, which diagnoses rarely ask (the comparison fact would have been made in
5 of 221 archived sessions, all on the development cluster), so whether they cost diagnoses
anything decides it, not thread 3.3.

**Step 4, 2026-12-28.** Three scenarios regress under the regression rule: itbench-24 (diagnosis
3/3 → 2/3), itbench-80 (1/5 → 0/3) and jvm-oom-with-metrics (checklist 13.0 → 12.0).

- *Was the hypothesis wrong?* Not shown. None of the nine regressed sessions made a comparison
  fact or listed pods over every namespace; in itbench-24's missed run the revision dropped the
  port after 010's figures check, among others, asked about it.
- *Was the measurement unable to see the effect?* Yes, in part: the baseline is from 2026-11-01,
  and main has changed the agent in more than ten commits since, so the comparison is 016 plus
  all of those.
- *Is the implementation incomplete?* The off-form marker request still says "no ranges".

Worked out after (journal): main without 016 regresses on itbench-80 and jvm-oom-with-metrics
too, so those two are not 016's. itbench-24's comes from the agent recording fewer facts of its
own: main 8 of 9 sessions tried in three scenarios, the branch 3 of 9, the branch without
SKILL.md's two new paragraphs 8 of 9, with itbench-24's diagnosis back to 3/3.

Decision (owner, 2026-12-29): SKILL.md's two new paragraphs, on marker form and leader words,
are taken out, and step 4 is closed. Step 3's provisional decision becomes keep: the comparison
fact and the one-listing prompt lines did nothing measurable to diagnoses (pods listed over every
namespace in 1 of 45 sessions). The regressions in itbench-80 and jvm-oom-with-metrics are main's,
not 016's; the loss of evidence no fact states is [#87](https://github.com/BenedatLLC/k8srca/issues/87).

Then (owner, 2026-12-29): merge only the general parts. The comparison fact, its re-reads file
and "has no pods" fact, and the two one-listing prompt lines are taken out too, since they served
the end-to-end test's thread 3.3 and no diagnosis. What merges: marker normalising with the "Not
checked" line, read times on facts, and #81. The final branch differs from what step 4 measured
only by those removals, which bring the prompts back to main's.

Then (owner, 2026-12-29): steps 3 and 4 are done when they have run and the owner has decided at
their checkpoints, not only when their success criteria are met. Both ran, and both checkpoints
are decided above, so [#82](https://github.com/BenedatLLC/k8srca/issues/82) and [#83](https://github.com/BenedatLLC/k8srca/issues/83) close with the pull request. Their original criteria
and what each showed stay in the results table. The reason: a step whose measurement stopped it
has still done its job once the decision is made; keeping its issue open would track nothing.
Read times are narrowed to a fact's first read (design §3.7), after the review of the pull request.
