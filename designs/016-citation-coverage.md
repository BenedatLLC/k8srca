---
id: "016"
title: How much of an answer its citations must cover
type: change
status: draft
measured: false
owner: Jeff Fischer
issue: 70
plan: none
built: []
not_built:
  - comparison facts derived across results
  - marker lists and claims in brackets normalised
  - check for comparison and status words
  - offline count over saved answers
waits_on: []
replaces: []
related: ["010", "011", "014"]
last_updated: 2026-12-15
---

# 016 — How much of an answer its citations must cover

The agent answers with short prose in which each finding carries a fact marker such as `[F7]`,
and the host prints the cited facts under the answer as numbered notes
([design 010 §5.2](010-facts-and-short-answers.md#52-footnotes-and-the-host-checks)). A fact is
a sentence that code states from a tool result ([glossary](../docs/glossary.md)). The host checks
an answer before posting it, but the only check on what a citation covers is that every number
in the prose appears in a fact the answer cites. So an answer can look fully cited while part of
it rests on nothing it cites. This design decides which parts of an answer need a citation, what
states the claims no single fact states, and what checks the rest. It replaces the run of
one-off fixes that [process.md §2](../docs/process.md#2-tripwires) stopped after the third
([#49](https://github.com/BenedatLLC/k8srca/issues/49),
[#50](https://github.com/BenedatLLC/k8srca/issues/50),
[#57](https://github.com/BenedatLLC/k8srca/issues/57)). Read 010 §3 (the facts layer) and §5.2
(the markers and the host checks) first.

## 1. Problem

Each fix since #49 closed one way an answer could look cited without being so, and each
end-to-end run then found the next:
- a reply with nothing to cite was asked to cite, and invented markers (#49);
- a marker that names no fact was posted as if cited (#49);
- an inventory answer cited an unrelated fact, because no fact stated the inventory (#57).

Each fix worked in its own runs. The cases below remain. The checks pass all of them, because
they read only numbers and marker forms. Evidence is from
[#69](https://github.com/BenedatLLC/k8srca/pull/69)'s five end-to-end runs and from #57's
offline pass over 457 saved scenario answers; the session ids are in
[#70](https://github.com/BenedatLLC/k8srca/issues/70).

1. **A comparison backed by one item's fact.** "kube-system has the most running pods, with
   16 [1]", where [1] is "kube-system has 16 pods, 16 with every container ready". "The most"
   compares seven namespaces, and the answer cites one. The record held the other six, but in
   2 of 5 sessions the investigator read them in seven calls, one per namespace, so no single
   result or fact covers the comparison.
2. **A word the fact does not state.** The answer says "running"; the fact says "ready". A
   completed Job's pod, or a running pod whose readiness probe fails, makes the two differ. From
   k8stools 4.8.0 a fact states each namespace's pods by phase (`pods_phase`,
   [#74](https://github.com/BenedatLLC/k8srca/issues/74)), so the word can now be cited; nothing
   requires that it is.
3. **A claim no recorded fact covers.** The checks still ask such a reply to cite something.
   Nothing measures how often this happens.
4. **Markers in a form the checks cannot read,** in 33 of 457 saved scenario answers (about 7%):
   - about 14 are citations meant as real ones, written as ranges (`[F5-F14]`, `[F28–F34]`),
     slash lists (`[F17/F23]`) or mixes (`[F1,F7-F9]`);
   - about 19 put a claim inside the brackets: `[F6 — exit reason is "Error", not OOM]`,
     `[F21 shows its last restart was 12 days ago]`.

   Since #69 the checks flag them, so the revision turn asks for a rewrite. One that survives
   the revision is posted as written, looking cited.

The checks also cost turns. In #69's runs every one of the five "which namespace has the most
running pods?" sessions needed a revision turn, 8 in all, and one of five "what did you just
tell me?" follow-ups needed one. At least one of those revisions was a real catch: a first draft
cited the namespace list for "16 pods", and the revision cited kube-system's pod fact.

## 2. Goal

When this is done:
- a comparison or aggregate over several subjects ("the most", "the only", "all", "none") is
  stated by a fact that covers every subject compared, and the answer cites that fact;
- a status word from a short list ("running", "failed", "pending" and the comparison words) in
  the claim part of an answer appears in a fact it cites, or the host flags it;
- a list or range of markers is read as the citations it names, and a claim written inside a
  marker's brackets is posted as prose beside a real note, never as an unread bracket;
- the offline count over the saved scenario answers says how often each of these happens before
  and after, and how often the word check flags a sentence that a reader finds correct.

Out of scope:
- **Claims no fact covers (case 3), beyond counting them.** No check can tell what a sentence
  claims without a model reading it, and the light reviewer that did that is off for cause
  ([010 §6](010-facts-and-short-answers.md#6-the-knowledge-base-and-the-light-reviewer)). This
  design counts unmarked finding sentences in saved answers, so a later design knows the size
  of the problem. What the reviewer should become is
  [design 011](011-decision-models.md)'s question.
- **Different checks for answers that are not diagnoses.** Inventory answers and follow-ups keep
  the same checks (§4 says why).
- **The grader.** Nothing here changes the checklists or the grader
  ([constitution P3](../docs/constitution.md#p3-the-measuring-instrument-is-frozen-for-the-length-of-a-design)).

## 3. Approach

Three changes, each where 010 already does the same kind of work: code states what a single
result cannot (§3.1), the host reads the marker forms the agent actually writes (§3.2), and one
deterministic check is added beside the figure check (§3.3). The diagram shows one answer from
the agent to Slack; the dashed parts are not built.

```mermaid
flowchart LR
    R["tool results"] --> D["facts layer: derive()<br/>(010 §3.3)"]
    D --> L[("facts.jsonl")]
    L -.->|"all facts so far"| X["comparison facts<br/>across results (planned)"]
    X -.-> L
    A["agent's answer"] -.-> N["normalise markers:<br/>lists, ranges, claims<br/>in brackets (planned)"]
    N -.-> C["host checks (010 §5.2)<br/>+ comparison and status<br/>words (planned)"]
    L --> C
    C -->|"any finding"| V["one revision turn"]
    V --> C2["render: notes + Evidence"]
    C -->|"none"| C2
    C2 --> S["Slack"]
```

### 3.1 Comparison facts, derived across results

> **Not built.**

Today each fact comes from one result (010 §3.1). A comparison needs every subject compared,
which may arrive in several results, so the worker derives comparison facts from the session's
recorded facts after each append to `facts.jsonl`, not from a result.

The first comparison is over `pods_ready` and `pods_phase`, the only facts behind case 1. One
fact, subject `cluster/namespaces`, key `pods_by_namespace`, states each recorded namespace's pod
count and Running count, highest first, and names the leader on each: "Of the 7 namespaces
whose pods are recorded, kube-system has the most pods (16) and the most Running (16); then
default, 12 (11 Running); …". Its scope says what it covers, against the namespace list where
one was read: "7 of the 7 namespaces the cluster lists", or "no namespace list was read, so
there may be others". A namespace with no phase recorded (a recording before k8stools 4.8.0) is
named as such and never counted as Running.

A new `pods_ready` fact changes the comparison, so a new comparison fact is appended with a new
id. The earlier one stays citable and stays true, because its scope names the namespaces it
covers. Further comparisons (restart counts across workloads, memory against limit across
containers) are added the same way when an answer shows the need, not in advance.

This keeps 010's rule that code, not the agent, states aggregates: 010 already has code state
`killed_in_every_retained_life` across a container's lives. The facts layer still reads only
recorded results, never the cluster (constitution
[A1](../docs/constitution.md#a1-k8srca-never-touches-the-kubernetes-api-directly)).

### 3.2 Reading the marker forms the agent writes

> **Not built.**

Before the checks run, the host normalises the answer, and the checks and rendering both read
the normalised text, so what is checked is what is posted:
- **Lists** (`[F17/F23]`, `[F1,F7-F9]` after expanding its range, `[F14, F15]`) become the
  marker form `MARKER` reads today, `[F17, F23]`.
- **Short ranges** (`[F5-F14]`, with an en dash too) expand to each id they name, up to a limit
  the offline step sets. A range past the limit stays off-form and is flagged as today: a range
  such as `[F23-F74]` names 52 facts, most of which the agent did not mean, and would print a
  note for each.
- **A claim inside the brackets** (`[F21 shows its last restart was 12 days ago]`) becomes the
  claim as prose followed by the marker: "shows its last restart was 12 days ago [F21]". The
  words then face the figure check like any other prose. A bracket whose words cannot be split
  this way stays as written and flagged, as today.

#69 first dropped off-form markers when rendering, and that deleted both the citations and the
agent's claims, so nothing here deletes text.

### 3.3 A check for comparison and status words

> **Not built.**

The figure check (`uncited_numbers` in
[src/k8srca/facts/render.py](../src/k8srca/facts/render.py)) asks that every number in the claim
lines appears in a fact the answer cites. A second check asks the same of a short list of words:
- comparison words: "most", "fewest", "least", "only", "all", "every", "none", "no other";
- status words: "running", "pending", "failed", "succeeded", "completed".

The check reads the same lines as the figure check: claim lines, up to a "Next steps" heading.
"Most likely", the answer's own heading (010 §5.1), is not a comparison. A word that appears in
the statement or scope of a fact the answer cites passes. A flagged word goes back in the same
revision turn as the other findings, with the instruction to cite the fact that states it (a
comparison fact where one exists) or to reword the claim to what the cited facts state.

This is crude, and the offline step decides whether it ships. It passes a word that a cited fact
uses about something else ("every container ready" lets "all namespaces" through), and it may
flag an ordinary sentence. It is in the design because it is deterministic and costs nothing at
run time, and because the comparison facts of §3.1 give a flagged claim something true to cite.
If the offline step finds it flags too many correct sentences, it stays off and §3.1 and §3.2
ship alone.

### 3.4 Configuration and constitution

Each part has its own switch under `review:` in `k8srca.yaml`, off by default until its step's
done criterion is met. Nothing here adds a credential, a process or a data flow: the comparison
facts are derived in the worker from facts already in the workspace, and the normalising and the
word check run in the host, where the checks of 010 §5.2 run. Tests stay hermetic: each part is
unit-tested on recorded results and on saved answers, with no cluster or model.

## 4. Alternatives considered

- **The agent states comparisons, and a check makes it cite every subject's fact.** The check
  would have to know which facts a comparison spans, which is the relevance heuristic #57
  rejected as fragile ([its decision comment](https://github.com/BenedatLLC/k8srca/issues/57#issuecomment-7662215500)).
  And an answer citing seven namespace facts for one sentence prints seven notes.
- **Turn the light reviewer on** (010 §6). It reads each sentence against its cited facts, which
  is the general answer to cases 1 to 3. Live, it mostly flagged true statements whose source it
  had not been shown, and its one measurement showed no gain beyond the noise
  ([010 §9.8](010-facts-and-short-answers.md#98-step-4-result-2026-10-22)). Changing what it is
  belongs to design 011.
- **A "no recorded fact" marker** for a claim nothing covers: an easy way out of citing
  anything. Rejected for #57.
- **Lighter checks for inventory answers and follow-ups,** to save their revision turns. The
  revisions on #69's runs include at least one real catch (§1), and an inventory answer is as
  checkable as a diagnosis once the comparison facts exist. With §3.1 and §3.2, the revisions
  should fall without relaxing anything; the live step measures whether they do.
- **Expand every range.** A range names every id between its ends, and the agent's ranges span
  up to 52 facts it did not all mean (§3.2).
- **Drop off-form markers when rendering.** Tried in #69; it deleted claims and intended
  citations.
- **State the rule only in the answer format** (SKILL.md: "a comparison needs a fact that
  compares"), with no check. Kept as part of §3.1's change, since the agent should know the
  comparison facts exist, but on its own it is an instruction with nothing that shows whether it
  is followed.

## 5. What it changes

- **Design 010 §5.2** (the host checks): gains the marker normalisation and, if it ships, the
  word check. §3.3's table gains the comparison fact. 010 stays done; these sections are edited
  in place to describe the system once each part ships, with a link here.
- **[001 §7.2](001-architecture.md#72-a-turn)** (a turn), which lists the host checks, and the
  [glossary](../docs/glossary.md)'s "Host checks" and "Fact marker" entries, once built.
- **SKILL.md and the coordinator's prompt:** one line on comparison facts and the marker forms,
  so the agent writes what the host reads.
- **The measuring instrument:** unchanged. The checklists and grader are not touched.
- **Upstream:** nothing. Pod phase, the one k8stools need, is in 4.8.0 and adopted (#74).
- **Other work:** #70 blocks [#19](https://github.com/BenedatLLC/k8srca/issues/19) (design 011's
  first pass) and [#22](https://github.com/BenedatLLC/k8srca/issues/22) (the release tag).

## 6. How we will know it worked

In outline; the plan states each step's five fields
([process.md §1](../docs/process.md#1-plan-the-measurement-before-building)).

1. **Offline, no cost.** Over the 457 saved scenario answers and #69's end-to-end answers:
   - how many answers the normalising changes, and how many off-form markers remain;
   - how many answers the word check flags, with a hand reading of a sample of flags as right or
     wrong. Stop: the word check stays off if more than about one flag in four is a correct
     sentence (the plan fixes the number before the count runs);
   - how many finding sentences ("Why" and "Ruled out") carry no marker, as the size of case 3.
2. **Unit tests** for the comparison fact on the recorded results of the scenarios that call
   `k8s_get_pod_summaries`, one per namespace and all namespaces at once, with and without a
   namespace list, and with a recording that has no phase.
3. **Live, small.** The end-to-end test's thread 3.3 ("which namespace has the most running
   pods?") and thread 1.1's follow-up, five runs each, read by hand. Success: the most-pods
   answer cites the comparison fact in at least four of five, and the revision turns on those
   threads fall below #69's 8 in 5. Stop: an answer the checks pass that cites a comparison fact
   for a claim the fact does not make.
4. **A regression guard on the scenario suite,** one run of the suite against the baseline, since
   the word check and the normalising change what diagnosis answers are asked to revise. A drop
   beyond the known noise ([process.md §6](../docs/process.md#6-two-loops)) stops the step for a checkpoint.

Steps 3 and 4 spend the live-evaluation budget, so they need this design to be the measured one
([constitution P5](../docs/constitution.md#p5-one-measured-design-at-a-time)). None is measured
now.

## 7. Open questions

- [ ] Whether 016 becomes the measured design for steps 3 and 4, and its budget. Owner.
- [ ] The word lists of §3.3, and the flag rate past which the word check stays off. Set in the
      plan, before the offline count. Owner.
- [ ] The range limit of §3.2. Set from the offline count.
- [ ] Whether case 3 needs its own design once its size is known, or goes to design 011's
      reviewer work. Owner, after step 1.
