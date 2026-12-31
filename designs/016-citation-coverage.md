---
id: "016"
title: How much of an answer its citations must cover
type: change
status: done in part
measured: false
owner: Jeff Fischer
issue: 70
plan: plans/016-citation-coverage.md
built:
  - offline count over saved answers (step 1, 2026-12-27)
  - marker lists and ranges read as citations; a surviving claim in brackets marked unchecked (step 2)
  - the time and arguments of a fact's first read (step 2)
  - the end-to-end test builds its agents from the working tree (#81)
not_built:
  - "dropped: development.md's rules for a new fact, tool, knowledge-base entry or skill (§7)"
  - "dropped: comparison facts across results (appendix, §3.1)"
  - "dropped: check for comparison and status words (appendix, §3.3; a leader-word check is #85)"
  - "dropped: prompt lines for listing pods in one call (appendix, §3.6)"
  - "dropped: SKILL.md lines on marker form and leader words (appendix)"
waits_on: []
replaces: []
related: ["010", "011", "014"]
last_updated: 2026-12-29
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
[#57](https://github.com/BenedatLLC/k8srca/issues/57)). Read [010 §3](010-facts-and-short-answers.md#3-the-facts-layer) (the facts layer) and [§5.2](010-facts-and-short-answers.md#52-footnotes-and-the-host-checks)
(the markers and the host checks) first.

Its adversarial review ([designs/README.md](README.md#an-adversarial-review-before-approval))
is [#77](https://github.com/BenedatLLC/k8srca/issues/77), run by Codex from the goal and the evidence before the design. The owner's answers
to its points are at the end of [§4](#4-alternatives-considered).

What it built: the host reads the lists and ranges of markers the agent writes, and posts a claim
written inside brackets as unchecked ([§3.2](#32-reading-the-marker-forms-the-agent-writes)); each fact records when and with which arguments it
was first read ([§3.7](#37-when-a-fact-was-read)); and the end-to-end test builds its agents from the branch, so a
change to the prompts is measured before it merges ([§3.4](#34-when-it-is-merged-and-the-constitution)). The rest of what it proposed was
measured and dropped: a fact that compares namespaces, a check for comparison and status words,
and prompt lines for both. [The appendix](#appendix-what-was-proposed-and-dropped) keeps them, with the measurements and the decisions.
Claims that no recorded fact states, the larger problem the measurements found, are [#87](https://github.com/BenedatLLC/k8srca/issues/87).

**Contents**

- [1. Problem](#1-problem)
- [2. Goal](#2-goal)
- [3. Approach](#3-approach)
  - [3.2 Reading the marker forms the agent writes](#32-reading-the-marker-forms-the-agent-writes)
  - [3.4 When it is merged, and the constitution](#34-when-it-is-merged-and-the-constitution)
  - [3.5 Worked examples](#35-worked-examples)
    - [Example 2: a claim written inside a marker (case 4: markers the checks cannot read)](#example-2-a-claim-written-inside-a-marker-case-4-markers-the-checks-cannot-read)
    - [Example 3: a list of markers that reads as cited (case 4: markers the checks cannot read, and the limit of §3.2)](#example-3-a-list-of-markers-that-reads-as-cited-case-4-markers-the-checks-cannot-read-and-the-limit-of-32)
  - [3.7 When a fact was read](#37-when-a-fact-was-read)
- [4. Alternatives considered](#4-alternatives-considered)
- [5. What it changes](#5-what-it-changes)
- [6. How we know it worked](#6-how-we-will-know-it-worked)
- [7. Open questions](#7-open-questions)
- [Appendix: what was proposed and dropped](#appendix-what-was-proposed-and-dropped)
  - [3.1 Comparison facts, derived across results](#31-comparison-facts-derived-across-results)
  - [3.3 A check for comparison and status words](#33-a-check-for-comparison-and-status-words)
  - [3.6 Which tool calls the agent makes](#36-which-tool-calls-the-agent-makes)
  - [Example 1: "the most running pods" (cases 1 and 2: a comparison and a status word)](#example-1-the-most-running-pods-cases-1-and-2-a-comparison-and-a-status-word)
  - [The prompt and SKILL.md lines](#the-prompt-and-skillmd-lines)

## 1. Problem

Each fix since [#49](https://github.com/BenedatLLC/k8srca/issues/49) closed one way an answer could look cited without being so, and each
end-to-end run then found the next:
- a reply with nothing to cite was asked to cite, and invented markers ([#49](https://github.com/BenedatLLC/k8srca/issues/49));
- a marker that names no fact was posted as if cited ([#49](https://github.com/BenedatLLC/k8srca/issues/49));
- an inventory answer cited an unrelated fact, because no fact stated the inventory ([#57](https://github.com/BenedatLLC/k8srca/issues/57)).

Each fix worked in its own runs. The cases below remain. The checks pass all of them, because
they read only numbers and marker forms. Evidence is from
[#69](https://github.com/BenedatLLC/k8srca/pull/69)'s five end-to-end runs and from [#57](https://github.com/BenedatLLC/k8srca/issues/57)'s
offline pass over 457 saved scenario answers; the session ids are in
[#70](https://github.com/BenedatLLC/k8srca/issues/70).

1. **A comparison backed by one item's fact.** "kube-system has the most running pods, with
   16 [1]", where [1] is "kube-system has 16 pods, 16 with every container ready". "The most"
   compares seven namespaces, and the answer cites one. The record held the other six, but in
   3 of the 8 end-to-end sessions that listed pods ([§3.6](#36-which-tool-calls-the-agent-makes)) the investigator read them in seven
   calls, one per namespace, so no single result or fact covers the comparison.
2. **A word the fact does not state.** The answer says "running"; the fact says "ready". A
   completed Job's pod, or a running pod whose readiness probe fails, makes the two differ. From
   k8stools 4.8.0 a fact states each namespace's pods by phase (`pods_phase`,
   [#74](https://github.com/BenedatLLC/k8srca/issues/74)), so the word can now be cited; nothing
   requires that it is.
3. **A claim no cited fact states.** With no marker, the checks ask the reply to cite
   something. With markers naming facts that state something else, they pass it as long as its
   figures appear in those facts ([§3.5](#35-worked-examples), example 3). Nothing measures how often either happens.
4. **Markers in a form the checks cannot read,** in 33 of 457 saved scenario answers (about 7%):
   - about 14 are citations meant as real ones, written as ranges (`[F5-F14]`, `[F28–F34]`),
     slash lists (`[F17/F23]`) or mixes (`[F1,F7-F9]`);
   - about 19 put a claim inside the brackets: `[F6 — exit reason is "Error", not OOM]`,
     `[F21 shows its last restart was 12 days ago]`.

   Since [#69](https://github.com/BenedatLLC/k8srca/pull/69) the checks flag them, so the revision turn asks for a rewrite. One that survives
   the revision is posted as written, looking cited.

The checks also cost turns. In [#69](https://github.com/BenedatLLC/k8srca/pull/69)'s runs every one of the five "which namespace has the most
running pods?" sessions needed a revision turn, 8 in all, each time because the first draft cited
nothing, and one of five "what did you just
tell me?" follow-ups needed one. At least one of those revisions was a real catch: a first draft
cited the namespace list for "16 pods", and the revision cited kube-system's pod fact.

## 2. Goal

When this is done:
- a list or range of markers is read as the citations it names; a claim written inside a
  marker's brackets is sent back for a rewrite, and one that survives the revision is posted
  visibly unresolved, with no note for the facts it names ([§3.2](#32-reading-the-marker-forms-the-agent-writes));
- the offline count over the saved scenario answers says how often each case of [§1](#1-problem) happens,
  so a later design knows the size of each ([§6](#6-how-we-will-know-it-worked));
- a change to the agent's prompts is measured by the end-to-end test before it merges
  ([§3.4](#34-when-it-is-merged-and-the-constitution)).

Cases 1 and 2 of [§1](#1-problem), a comparison or status word that no cited fact states, had goals of
their own. The parts built for them were measured and dropped
([appendix](#appendix-what-was-proposed-and-dropped)), so this design leaves those cases as they were.

Out of scope:
- **Claims no fact covers (case 3 of [§1](#1-problem)), beyond counting them.** No check can tell what a sentence
  claims without a model reading it, and the light reviewer that did that is off for cause
  ([010 §6](010-facts-and-short-answers.md#6-the-knowledge-base-and-the-light-reviewer)). This
  design counted it offline ([§6](#6-how-we-will-know-it-worked)); the count showed most such claims rest on tool
  results that no fact states, which is [#87](https://github.com/BenedatLLC/k8srca/issues/87).
- **Different checks for answers that are not diagnoses.** Inventory answers and follow-ups keep
  the same checks ([§4](#4-alternatives-considered) says why).
- **The grader.** Nothing here changes the checklists or the grader
  ([constitution P3](../docs/constitution.md#p3-the-measuring-instrument-is-frozen-for-the-length-of-a-design)).

## 3. Approach

Three changes. The host reads the marker forms the agent actually writes ([§3.2](#32-reading-the-marker-forms-the-agent-writes)); each fact
records when it was first read ([§3.7](#37-when-a-fact-was-read)); and the end-to-end test builds its own agents from the
working tree ([§3.4](#34-when-it-is-merged-and-the-constitution)). Sections 3.1, 3.3 and 3.6 were proposed and dropped; they are in the
[appendix](#appendix-what-was-proposed-and-dropped) under their original numbers, so links to them still work. The diagram shows one answer
from the agent to Slack.

```mermaid
flowchart LR
    R["tool results"] --> D["facts layer: derive()<br/>(010 §3.3)"]
    D -->|"with the first read's<br/>time and arguments"| L[("facts.jsonl")]
    A["agent's answer"] --> N["normalise markers:<br/>lists and ranges"]
    N --> C["host checks (010 §5.2)"]
    L --> C
    C -->|"any finding"| V["one revision turn"]
    V --> C2["render: notes + Evidence;<br/>a surviving claim in brackets<br/>marked unchecked"]
    C -->|"none"| C2
    C2 --> S["Slack"]
```

### 3.2 Reading the marker forms the agent writes

Before the checks run, the host normalises the lists and ranges in the answer, and the checks
and rendering both read the normalised text, so what is checked is what is posted:
- **Lists** (`[F17/F23]`, `[F1,F7-F9]` after expanding its range, `[F14, F15]`) become the
  marker form `MARKER` reads today, `[F17, F23]`.
- **Short ranges** (`[F5-F14]`, with an en dash too) expand to each id they name, up to 10 ids
  (`RANGE_LIMIT`), a limit set before the offline count over saved answers and kept after it
  ([§6](#6-how-we-will-know-it-worked)). A range past the limit stays
  off-form and is flagged as today: a range such as `[F23-F74]` names 52 facts, most of which
  the agent did not mean, and would print a note for each.
- **A claim inside the brackets** (`[F21 shows its last restart was 12 days ago]`) is not
  rewritten before the checks. It stays flagged as off-form, as today, so the revision turn asks
  the agent to name every fact and move its words into the sentence ([#69](https://github.com/BenedatLLC/k8srca/pull/69)'s instruction).
  Rewritten by the host before the checks, most such claims would pass unread:
  `[F13: Service/payment 0 ready endpoints]` would become prose with a single-digit figure,
  which the figure check skips, so it would be posted cited to F13
  where today it is sent back.
- **A claim inside the brackets that survives the revision is posted visibly unresolved**
  (owner, 2026-12-18, [#77](https://github.com/BenedatLLC/k8srca/issues/77), finding 4). The bracket stays as the agent wrote it, no note is
  printed for the facts it names, and a line under the notes says so: "*Not checked:* a claim
  above is written inside brackets, and no check has compared it with the facts it names." The
  revised reply is not checked again
  ([010 §5.2](010-facts-and-short-answers.md#52-footnotes-and-the-host-checks)), so a real note
  beside the claim would present it as cited when nothing has checked that the fact states it.
  In example 2, F21 says nothing about 12 days.

[#69](https://github.com/BenedatLLC/k8srca/pull/69) first dropped off-form markers when rendering, and that deleted both the citations and the
agent's claims, so nothing here deletes text.

### 3.4 When it is merged, and the constitution

**No switches.** Each part was built and measured on this design's branch, and merged only after
the steps of [§6](#6-how-we-will-know-it-worked) that measure it. Once merged, it is always on; `k8srca.yaml` gains no
setting for it. A part a step stopped was taken out of the branch before the merge, not merged and
reverted, so `main` holds only what the measurements passed, as
[development.md](../docs/development.md#making-a-change-step-by-step) requires of a change to the agent.

Measuring on the branch needs each live run to use the branch's code, prompts and skill:
- **The scenario suite** does. It builds the coordinator and the investigator from the working
  tree for each scenario (`sync_agent` in [scenario/runner.py](../src/k8srca/scenario/runner.py)), takes the working
  tree's `k8s-rca` skill with `--local-skill k8s-rca`, and runs the host checks and the worker
  from the working tree.
- **The end-to-end test** ([tests/test_e2e_slack.py](../tests/test_e2e_slack.py)) now does too ([#81](https://github.com/BenedatLLC/k8srca/issues/81)). It used
  production's agents and skills, so a prompt change reached it only through a sync to
  production after a merge. It now builds its own coordinator, investigator and `k8s-rca` skill
  from the working tree before its first question (`branch_state` and `rebuild_agents` in
  [scenario/runner.py](../src/k8srca/scenario/runner.py)), and keeps their ids in `.k8srca/e2e/state.json` so each run updates
  its own objects. It keeps production's cluster-architecture skill, since it asks the live
  cluster. It never updates production's agents: a stored agent whose id is one of production's is
  dropped before the rebuild, and the test asserts the ids differ.

**The constitution.** Nothing here adds a credential, a process or a data flow: the normalising
runs in the host, where the checks of
[010 §5.2](010-facts-and-short-answers.md#52-footnotes-and-the-host-checks) run, and the read times come from the evidence entries the
worker already writes. Tests stay hermetic
([constitution A7](../docs/constitution.md#a7-tests-are-hermetic)): each part is unit-tested on
recorded results and saved answers, with no cluster or model.

### 3.5 Worked examples

Two real sessions from scenario-suite runs kept in the run archive
([docs/run-archive.md](../docs/run-archive.md)), each followed from the question through the tool calls and facts
to the posted answer, then through what this design changes. Quoted text is as the session wrote
it. The case numbers in the headings are the four ways an answer can look cited without being so,
listed in [§1](#1-problem). Example 1, about a comparison, is in the [appendix](#appendix-what-was-proposed-and-dropped) with the parts it illustrated.

#### Example 2: a claim written inside a marker (case 4: markers the checks cannot read)

Session `sesn_01RdmcZBSmDMtusPE7AoK3aC`, scenario `deploy-regression`, run 2026-10-31. The
question and follow-up:

> payment is crash-looping in the default namespace. What happened?
>
> Is anything else affected by this?

The first answer found the bad `PAYMENT_PORT` value correctly. The follow-up answer, about
`checkout`, said:

> Checkout's own pod stays "ready" and isn't crash-looping itself [F21 shows its last restart
> was 12 days ago] — it has no probe tied to payment's availability — …

F21 came from result 6, `k8s_get_workload_report` on `checkout`:

| Fact | Statement |
| --- | --- |
| F21 | checkout's last termination: exit 255 (application-defined), reason Error, after running 3d21m; the next start came 49s later |

F21 says nothing about 12 days. The bracket is not in the marker form, so rendering found no
marker, printed no note, and posted the bracket as written, ids and all. No check read the "12".
This run predates [#69](https://github.com/BenedatLLC/k8srca/pull/69), so the off-form check did not exist. The scenario runner also checks only
the first answer of a scenario, not its follow-up ([010 §5.2](010-facts-and-short-answers.md#52-footnotes-and-the-host-checks)). In production today the
orchestrator checks every turn, and [#69](https://github.com/BenedatLLC/k8srca/pull/69)'s check would flag the bracket and ask for a rewrite;
if the revision kept it, it would still be posted as written.

**What changes.** With [§3.2](#32-reading-the-marker-forms-the-agent-writes), the bracket is still flagged before posting, as
[#69](https://github.com/BenedatLLC/k8srca/pull/69)'s check does today, and the revision turn asks for the words moved into the sentence
and for the fact the claim rests on. Had the revision kept the bracket, it is posted as
written, with no note for F21, and under the notes:

> *Not checked:* a claim above is written inside brackets, and no check has compared it with the
> facts it names.

A reader is told the claim is unchecked rather than shown a note that looks like support for it.
Rendering it as prose beside a note for F21, the earlier draft of [§3.2](#32-reading-the-marker-forms-the-agent-writes), would have shown "12 days
ago [1]" with a note that says 3d21m.

#### Example 3: a list of markers that reads as cited (case 4: markers the checks cannot read, and the limit of §3.2)

Session `sesn_01LvyTwWxPnzjXKAG8HoARrj`, scenario `checkout-gc-pressure`, run 2026-10-31:

> Users are telling us checkout on the shop is slow. What's causing it?

The agent made 43 tool calls, among them a `k8s_get_workload_report` for each of cart, email,
payment and shipping. Under "Ruled out" it wrote:

> A failing downstream call — cart, email, payment and shipping show no errors/timeouts and no
> recent restarts; … [F19/F22/F37/F48/F61].

The slash list is not in the marker form, so it was posted as written. The five facts it names:

| Fact | Statement |
| --- | --- |
| F19 | cart used 99Mi of its memory limit (61.7%) in a sample 55s ago |
| F22 | cart's logs are kept for the current instance and the previous one only |
| F37 | email used 83Mi of its memory limit (83.4%) in a sample 55s ago |
| F48 | payment's logs are kept for the current instance and the previous one only |
| F61 | shipping used 17Mi of its memory limit (84.3%) in a sample 55s ago |

**What changes.** With [§3.2](#32-reading-the-marker-forms-the-agent-writes), the list becomes `[F19, F22, F37, F48, F61]`, and the
reader gets five numbered notes in place of five ids they cannot look up. That is what the
citations are for: the reader can now see what the claim rests on. It also shows the limit of
this design. None of the five facts says that the services show no errors or no restarts, and no
check here reads that. That is case 3, a claim no cited fact covers, which this design only
counted ([§2](#2-goal)) and leaves to [#87](https://github.com/BenedatLLC/k8srca/issues/87).

### 3.7 When a fact was read

Each fact the facts layer derives records, in its `source`, the tool, the result's number (`n`),
when the result was read (`at`, the time of the evidence entry the worker wrote) and the call's
arguments (`args`) (`FactLog.observe` in [src/k8srca/facts/log.py](../src/k8srca/facts/log.py)). Before, a fact named only its tool
and result number, so neither a reader nor code could tell how old a fact was or which call, over
which namespace, produced it.

It is the **first** read. A later result that yields the same fact does not add a second copy
(010's facts are unique by statement and subject), so the fact keeps its first read's time,
number and arguments. A fact the agent records itself (`kb_query.py fact`) records only the result
number it names. The per-read history the comparison fact needed went with it
([appendix, §3.1](#31-comparison-facts-derived-across-results)); nothing now needs the time of a later read, and [#87](https://github.com/BenedatLLC/k8srca/issues/87) and
[#86](https://github.com/BenedatLLC/k8srca/issues/86), which may, would add it when they do.

## 4. Alternatives considered

Most of the alternatives below were weighed against the parts in the [appendix](#appendix-what-was-proposed-and-dropped), which were
later dropped; they are kept as the reasons for what was proposed.

- **The agent states comparisons, and a check makes it cite every subject's fact.** The check
  would have to know which facts a comparison spans, which is the relevance heuristic [#57](https://github.com/BenedatLLC/k8srca/issues/57)
  rejected as fragile ([its decision comment](https://github.com/BenedatLLC/k8srca/issues/57#issuecomment-7662215500)).
  And an answer citing seven namespace facts for one sentence prints seven notes.
- **Turn the light reviewer on**
  ([010 §6](010-facts-and-short-answers.md#6-the-knowledge-base-and-the-light-reviewer)). It
  reads each sentence against its cited facts, which is the general answer to cases 1 to 3 of
  [§1](#1-problem): a comparison backed by one item's fact, a status word no cited fact states,
  and a claim no fact covers. Live, it mostly flagged true statements whose source it had not
  been shown, and its one measurement showed no gain beyond the noise
  ([010 §9.8](010-facts-and-short-answers.md#98-step-4-result-2026-10-22)). Changing what it is
  belongs to [design 011](011-decision-models.md).
- **A "no recorded fact" marker** for a claim nothing covers: an easy way out of citing
  anything. Rejected for [#57](https://github.com/BenedatLLC/k8srca/issues/57).
- **Lighter checks for inventory answers and follow-ups,** to save their revision turns. The
  revisions on [#69](https://github.com/BenedatLLC/k8srca/pull/69)'s runs include at least one real catch ([§1](#1-problem)), and an inventory answer is as
  checkable as a diagnosis once the comparison facts exist. The revisions on thread 3.3 came
  from first drafts that cited nothing ([#69](https://github.com/BenedatLLC/k8srca/pull/69)), which lighter checks would hide rather than fix.
  [§6](#6-how-we-will-know-it-worked)'s small live run (step 3) records the revision turns on each thread against its count in
  [#69](https://github.com/BenedatLLC/k8srca/pull/69)'s runs, as a cost to watch.
- **Expand every range.** A range names every id between its ends, and the agent's ranges span
  up to 52 facts it did not all mean ([§3.2](#32-reading-the-marker-forms-the-agent-writes)).
- **Drop off-form markers when rendering.** Tried in [#69](https://github.com/BenedatLLC/k8srca/pull/69); it deleted claims and intended
  citations.
- **Give the coordinator `get_pod_summaries`** (add it to its `triage` toolset), so it lists pods
  across namespaces itself in one call. It would also save the delegation round trip. Not
  chosen (owner, 2026-12-17): it puts a listing that grows with the cluster into the
  coordinator's context, which is the reason [#50](https://github.com/BenedatLLC/k8srca/issues/50) kept it out; cluster-wide pod counts are rarely
  part of a diagnosis; and the per-namespace pattern comes largely from the coordinator's brief,
  which a prompt line addresses ([§3.6](#36-which-tool-calls-the-agent-makes)). It stays the next option if the prompt lines fall short.
- **A counts-only tool in k8stools now.** It would keep even a large cluster's listing small, but
  nothing we run on needs it yet, and the investigator, not the coordinator, reads the listing.
- **Leave the choice of calls to the agent** and only measure it. The 8 sessions above show the
  per-namespace pattern in 3, and two prompt lines cost almost nothing.
- **A comparison fact that names a leader over whatever was read.** Simpler, but "kube-system has
  the most pods" over 2 of 7 namespaces would be misread as cluster-wide, and the word check
  would pass an answer that repeats it. Naming what is missing, and no leader, avoids both ([§3.1](#31-comparison-facts-derived-across-results)).
- **Pass a listed word when it appears anywhere in a cited fact** (the first draft of [§3.3](#33-a-check-for-comparison-and-status-words)).
  Simpler, and it needs no key sets, but common words match by accident. In
  `sesn_01YWhiXjQjiikfA5kMdRFwat` every `pods_ready` fact's scope reads "the pods of every
  namespace, as read", so citing any one of them would back "every namespace is healthy"; a
  `pods_ready` statement ("16 with every container ready") backs "every" for any claim; and a
  complete comparison fact ("all 7 read: … the most Running") would back every "all", "most" and
  "running" in the answer. The more facts code states, the more such matches there are. Rejected
  for checking the kind of fact cited (owner, 2026-12-18).
- **Name a leader from separate reads made within a time window,** such as a minute. It keeps
  the per-namespace pattern working with no revision turn, but the window has to be chosen and
  argued for, a count can change inside any window, and it does nothing for a thread whose
  turns are an hour apart. Rejected for naming a leader only from one result (owner,
  2026-12-18, [#77](https://github.com/BenedatLLC/k8srca/issues/77), finding 3); it is the option to reconsider if step 3 shows the prompt lines
  do not bring one call.
- **Read the facts the whole answer cites,** as the figure check does (the second draft of
  [§3.3](#33-a-check-for-comparison-and-status-words)). Then a fact cited for one sentence backs a word in another, and every fact cited
  anywhere widens what passes. Rejected for each sentence's own citations (owner, 2026-12-18,
  [#77](https://github.com/BenedatLLC/k8srca/issues/77), finding 2).
- **Have "running" need a phase fact as well as the comparison fact.** The comparison is counted
  from the phase facts and states the Running counts, so a second note would repeat it. Rejected
  for letting a comparison fact back the phases it counts (owner, 2026-12-18, [#77](https://github.com/BenedatLLC/k8srca/issues/77), finding 1).
- **State the rule only in the answer format** (SKILL.md: "a comparison needs a fact that
  compares"), with no check. Kept as part of [§3.1](#31-comparison-facts-derived-across-results)'s change, since the agent should know the
  comparison facts exist, but on its own it is an instruction with nothing that shows whether it
  is followed.

**The adversarial review, [#77](https://github.com/BenedatLLC/k8srca/issues/77), point by point** (owner, 2026-12-18):
1. *The status-word rule rejects the design's own example answer.* Taken: a comparison fact
   backs a status word when it counts that phase ([§3.3](#33-a-check-for-comparison-and-status-words)), so example 1's posted answer passes
   with its one note. Step 3's criterion now asks that the posted answer pass the checks when
   they are run again, not only that it cite the comparison fact ([§6](#6-how-we-will-know-it-worked)).
2. *The check can accept a fact about the wrong claim.* Taken in part. The check reads each
   sentence's own citations, the namespace list no longer backs a quantifier, and "no other"
   and "the only" need a comparison fact ([§3.3](#33-a-check-for-comparison-and-status-words)). A fact of the right kind about the wrong subject
   still passes; the offline count reads a sample of passes to size that, and structured claims
   are left to a later design if it is common ([§3.3](#33-a-check-for-comparison-and-status-words), "What it still passes").
3. *A complete comparison can combine reads from different times.* Taken. A comparison names a
   leader only from one result that listed every namespace's pods; facts carry the time they
   were read, a re-read records its time, and the newest read of each namespace is used ([§3.1](#31-comparison-facts-derived-across-results)).
   Checked against the saved sessions: the reads of each session fell within a second and saw
   the same counts, but the record spans a thread's turns, a re-read with the same value kept
   no trace of its time, and two values for one subject sat side by side with nothing to choose
   between them.
4. *Claims in brackets rendered as cited prose.* Taken. A claim in brackets that survives the
   revision is posted as written, with no note for the facts it names and a line under the notes
   saying it was not checked ([§3.2](#32-reading-the-marker-forms-the-agent-writes)).
5. *The case-3 count does not measure unsupported claims.* Taken. The count of sentences with
   no marker is reported as that symptom alone, and case 3 is sized by a hand-labelled sample
   of finding sentences, with and without markers, read against their cited facts ([§6 step 1](#6-how-we-will-know-it-worked)).
   Checked: today's checks passed four marked sentences that their facts do not state, on
   `sesn_016wAvNcGHTpZqqHNUUR1qb2`.
6. *The live measurements are too small.* Taken. Step 3 reads the checks as an operational
   check and runs thread 3.3 ten times, with the one-call criterion set at nine of ten against
   the 8 sessions' rate; step 4 runs the suite at n=3 under [004 §6.4](004-scenario-testing.md#64-sampling-and-the-regression-rule)'s rule ([§6](#6-how-we-will-know-it-worked)).

## 5. What it changes

- **[Design 010 §5.2](010-facts-and-short-answers.md#52-footnotes-and-the-host-checks)** (the host checks) describes the marker normalising and the "Not checked"
  line, with a link here. [010](010-facts-and-short-answers.md) stays done.
- **[001 §7.2](001-architecture.md#72-a-turn)** (a turn), which lists the host checks, and the
  [glossary](../docs/glossary.md)'s "Host checks" and "Fact marker" entries describe the same.
- **Prompts and SKILL.md:** unchanged. The lines this design added were measured and taken out
  ([appendix](#the-prompt-and-skillmd-lines)).
- **The end-to-end test** builds its own agents and skill ([§3.4](#34-when-it-is-merged-and-the-constitution)).
- **The measuring instrument:** unchanged. The checklists and grader are not touched.
- **Upstream:** a k8stools request to describe `get_pod_summaries`' all-namespaces form
  ([k8stools#50](https://github.com/BenedatLLC/k8stools/issues/50)), filed for the dropped prompt lines ([appendix, §3.6](#36-which-tool-calls-the-agent-makes)). It stands on its
  own, and is adopted as its own change once released. Pod phase, which case 2 of [§1](#1-problem) needed, is
  in k8stools 4.8.0 and adopted ([#74](https://github.com/BenedatLLC/k8srca/issues/74)).
- **Not built: rules for adding to the agent** in [development.md](../docs/development.md). New knowledge-base
  entries, k8stools tools and fields, and skills will keep arriving, and each can undo part of a
  design like this one without touching its code. The rules proposed (owner, 2026-12-27) were:
  - a knowledge-base entry is not itself cited; when a cause it adds turns on a fact no deriver
    states, a deriver for it is added;
  - a new tool whose description invites one call per item, where one call covers them all, gets
    an upstream request to say so, as k8stools#50 does for `get_pod_summaries`;
  - skill and prompt text that shows an answer uses the marker form the host reads: `[F<n>]`,
    several as a comma list, in the sentence the fact backs, with no words inside the brackets
    ([§3.2](#32-reading-the-marker-forms-the-agent-writes)). A new skill that writes answers links to the k8s-rca skill's answer format rather
    than restating it ([writing.md](../docs/writing.md#one-home-for-each-fact)).

  They are not written into development.md (owner, 2026-12-29; [§7](#7-open-questions)). The review skills
  need no change: they check a change against development.md's criteria
  ([development.md](../docs/development.md#reviews-by-a-coding-agent)).
- **Other work:** [#70](https://github.com/BenedatLLC/k8srca/issues/70), this design's issue, blocked [#19](https://github.com/BenedatLLC/k8srca/issues/19) ([design 011](011-decision-models.md)'s
  first pass) and [#22](https://github.com/BenedatLLC/k8srca/issues/22) (the release tag).

## 6. How we will know it worked

The [plan](../plans/016-citation-coverage.md) holds each step's five measurement fields
([process.md §1](../docs/process.md#1-plan-the-measurement-before-building)), the results and the checkpoints; in outline:

1. **Offline, no cost.** Over the 498 saved scenario answers and the end-to-end answers: the
   normalising cut answers with off-form markers from 36 to 25; the word check of the appendix's
   §3.3 flagged too many correct sentences and was dropped; and a hand-labelled sample of 80
   finding sentences sized case 3 of [§1](#1-problem): about a third of marked finding sentences claim more
   than their facts state, mostly from tool results no fact states.
2. **Unit tests** for the normalising, the "Not checked" line, the read times and the end-to-end
   test's agents, all hermetic.
3. **Live, small:** ten runs of the end-to-end test on the branch, which reached the prompt lines
   of the appendix's §3.6 but not their aim.
4. **A regression guard on the scenario suite** at n=3 against the baseline, by
   [004 §6.4](004-scenario-testing.md#64-sampling-and-the-regression-rule)'s rule. It found that the SKILL.md lines cut how often the
   agent records facts of its own; with them taken out, what merges changes no prompt, so the
   suite's check of it is the run without them.

Steps 3 and 4 spent the live-evaluation budget, which only the measured design may do
([constitution P5](../docs/constitution.md#p5-one-measured-design-at-a-time)); the owner made this the measured design and decided it is
evaluated before it merges (2026-12-27).

## 7. Open questions

- [x] Whether 016 becomes the measured design. Yes (owner, 2026-12-27): it is evaluated before it
      merges to `main`.
- [x] The budget for the two live steps: at most $70, set in the [plan](../plans/016-citation-coverage.md#budget-and-calendar); about $32
      was spent.
- [x] The range limit of [§3.2](#32-reading-the-marker-forms-the-agent-writes): stays 10 (owner, 2026-12-29). Six of 18 ranges in the saved
      answers are longer; they are flagged and sent back for a rewrite.
- [x] An issue for the end-to-end test to build its agents from the working tree: [#81](https://github.com/BenedatLLC/k8srca/issues/81), built.
- [x] Whether case 3 of [§1](#1-problem) needs its own design: it is the subject of [#87](https://github.com/BenedatLLC/k8srca/issues/87), opened 2026-12-28.
- [x] Whether development.md gains the rules of [§5](#5-what-it-changes) for adding to the agent. No (owner,
      2026-12-29): most of the parts they were written for were dropped.

## Appendix: what was proposed and dropped

Each part below was proposed, measured as the [plan](../plans/016-citation-coverage.md) set out, and dropped before the merge. They
are kept under their original numbers so that links to them still work, with the measurements that
dropped them. The sections are as they were proposed, so "would" and "planned" in them describe
what was never merged.

| Part | Measured | Decision |
| --- | --- | --- |
| [§3.3](#33-a-check-for-comparison-and-status-words): a host check for comparison and status words | Step 1: it flagged 2040 words in 412 of 417 answers that cite facts; at least 33 of 60 sampled flags (55%) were correct sentences, against a threshold of 25% ([journal](../docs/journal/2026-12-27-016-step1.md)) | Dropped (owner, 2026-12-27). A check for leader words alone is [#85](https://github.com/BenedatLLC/k8srca/issues/85) |
| [§3.1](#31-comparison-facts-derived-across-results): a fact comparing pods across namespaces | Step 3: cited in 0 of 10 answers. Over the run archive, it would have been made in 5 of 221 sessions with facts, all apparently end-to-end runs | Dropped (owner, 2026-12-29): it served one smoke-test question |
| [§3.6](#36-which-tool-calls-the-agent-makes): prompt lines to list pods in one call | Step 3: one call in 10 of 10 runs, against 4 of 8 before. Step 4: 1 of 45 diagnoses listed every namespace | Dropped (owner, 2026-12-29), with §3.1, whose purpose they served |
| [The SKILL.md lines](#the-prompt-and-skillmd-lines) on marker form and leader words | Step 3: the leader line was ignored in 10 of 10 runs. Step 4: with both lines the agent recorded facts of its own in 3 of 9 sessions, against 8 of 9 without them and on `main`; itbench-24 lost its diagnosis | Dropped (owner, 2026-12-29) |

### 3.1 Comparison facts, derived across results

Today each fact comes from one result ([010 §3.1](010-facts-and-short-answers.md#31-where-it-runs)). A comparison needs every subject compared,
which may arrive in several results, so the worker derives comparison facts from the session's
recorded facts after each append to `facts.jsonl`, not from a result.

The first comparison is over `pods_ready` and `pods_phase`, the only facts behind case 1 of
[§1](#1-problem) (a comparison backed by one namespace's fact). One
fact, subject `cluster/namespaces`, key `pods_by_namespace`, states each recorded namespace's pod
count and Running count, highest first. A namespace with no phase recorded (a recording before
k8stools 4.8.0) is named as such and never counted as Running.

**A comparison fact says what it does not cover.** The facts layer derives only from what the
agent read ([§3.6](#36-which-tool-calls-the-agent-makes)), so a comparison may cover some of the subjects and not others. Stated as if
complete, it would be misread; stated with what is missing, it tells the agent and the reader
that the comparison is partial, and names what the agent would have to read to finish it, if
the question needs it. So:
- **When it is complete,** it names the leader: "Of the 7 namespaces the cluster lists, all 7
  read in one call at 00:01:49: kube-system has the most pods (16) and the most Running (16);
  then openebs, 9 (9 Running); …". Complete means a namespace list was read and one result
  listed every namespace's pods: each namespace on the list is in that result, or absent from it
  and so has no pods (owner, 2026-12-18, [#77](https://github.com/BenedatLLC/k8srca/issues/77), finding 3).
  Complete is always relative to that list, read at a time the fact names ("Of the 7 namespaces
  the cluster listed at 00:01:48"): a namespace created empty after the list was read is in
  neither result, so no read could know of it, and the fact claims nothing about it (owner,
  2026-12-27, [the review of #76](https://github.com/BenedatLLC/k8srca/pull/76#pullrequestreview-6524880193), finding 3).
- **When several share the highest count,** a complete comparison names them all as tied and
  no single leader: "kube-system and openebs have the most pods (9 each)". The fact records
  whether its leader is unique, so a tie is never stated as "the only" (owner,
  2026-12-27, [the review of #76](https://github.com/BenedatLLC/k8srca/pull/76#pullrequestreview-6524880193), finding 4).
- **When the counts come from separate calls,** it gives every count and names no leader, even
  when every namespace was read: "Of the 7 namespaces the cluster lists, all 7 read, in 7
  separate calls between 23:59:46 and 23:59:47: kube-system 16 pods (16 Running), openebs 9
  (9 Running), …". Separate calls read the cluster at separate moments, so a leader worked out
  across them may have led at none of them. One call over every namespace is what [§3.6](#36-which-tool-calls-the-agent-makes) asks
  for.
- **When it is not,** it gives the counts it has, names what is missing, and does not use a
  leader word ("most", "fewest"): "Of the 7 namespaces the cluster lists, 3 read: kube-system
  16 pods (16 Running), openebs 9 (9 Running), sregym 1 (1 Running). Not read: default,
  kube-node-lease, kube-public, local-path-storage." With no namespace list read, it says so:
  "No namespace list was read, so other namespaces may exist."

(As designed; the check was dropped ([§3.3](#33-a-check-for-comparison-and-status-words)), and so was SKILL.md's leader-word line ([§5](#5-what-it-changes)).) Leaving the leader word out of a partial comparison is what lets the word check of [§3.3](#33-a-check-for-comparison-and-status-words) catch an
answer that claims "the most" from it: a leader word passes only from a comparison fact that
states it, so the revision
turn asks the agent either to read what is missing or to say the comparison covers only what
was read. The scope repeats the coverage in words ("3 of the 7 namespaces the cluster lists"),
so a reader of the note sees it too. Every later comparison follows the same rule: a leader word
only over a complete set read in one result, and a list of what is missing, or of the separate
reads, otherwise.

A namespace read with no pods needs a fact too. Today `k8s_get_pod_summaries` on an empty
namespace derives nothing, so a comparison built from the recorded facts could not tell an empty
namespace from one never read ([§3.5](#35-worked-examples), example 1, where three of seven were empty). The derivation
gains a `pods_ready` fact for that case: "default has no pods".

A call with no namespace needs the same care. It lists only the pods that exist, so an empty
namespace is absent from its result rather than stated, and the result alone cannot name the
empty namespaces: it holds no namespace list. So the facts derived from such a call record that
it covered every namespace (their `source` gains the call's arguments; today it holds only the
tool and the result number), and the comparison, which reads the whole record, counts a
namespace that is on the list but absent from that result as having no pods. Without this, the
one call that [§3.6](#36-which-tool-calls-the-agent-makes) asks for would read as partial: in `sesn_01YWhiXjQjiikfA5kMdRFwat`, the
one-call session of example 1, the record holds `pods_ready` facts for four of the seven listed
namespaces, and the other three are empty. When the namespace list and the all-namespaces result
were read in different results, the scope names both, and a namespace in the result but not on
the list is still counted.

A new `pods_ready` fact changes the comparison, so a new comparison fact is appended with a new
id. The earlier one stays citable and stays true, because it names what it covered and what it
did not.

**Facts carry the time they were read, and the newest read wins** (owner, 2026-12-18, [#77](https://github.com/BenedatLLC/k8srca/issues/77),
finding 3). The record holds every turn of a thread, so without times a follow-up that re-reads
one namespace an hour later would be compared with the other namespaces' counts from the first
turn. Today a fact's `source` holds only the tool and the result number, although the evidence
entry it came from records when the call was made (`at` in
[src/k8srca/evidence.py](../src/k8srca/evidence.py)). So:
- `source` gains the entry's `at`;
- a re-read that states the same fact keeps the earlier id, as today (`Fact.same` in
  [src/k8srca/facts/model.py](../src/k8srca/facts/model.py)), but records the later time too, so
  the record shows the value was confirmed and not only first seen;
- where the record holds two different `pods_ready` or `pods_phase` facts for one namespace,
  the comparison uses the newer, and its scope says when each count was read. A comparison
  that mixes an older all-namespaces result with a newer read of one namespace is therefore not
  from one result, and names no leader;
- the namespace list's time is named in the scope, because completeness is relative to it
  (above): a namespace created after the list was read is counted if it has pods, since it is in
  the all-namespaces result, and is not known if it is empty; one deleted since counts as having
  no pods, which is true by then.

In the 8 sessions of [§3.6](#36-which-tool-calls-the-agent-makes) the pod reads of each session fell within about a second of each
other and every session saw the same counts, so within one turn the risk is small; across the
turns of a thread it is not. Further comparisons (restart counts across workloads, memory against limit across
containers) are added the same way when an answer shows the need, not in advance.

This keeps [010](010-facts-and-short-answers.md)'s rule that code, not the agent, states aggregates: [010](010-facts-and-short-answers.md) already has code state
`killed_in_every_retained_life` across a container's lives. The facts layer still reads only
recorded results, never the cluster (constitution
[A1](../docs/constitution.md#a1-k8srca-never-touches-the-kubernetes-api-directly)).

### 3.3 A check for comparison and status words

The figure check (`uncited_numbers` in
[src/k8srca/facts/render.py](../src/k8srca/facts/render.py)) asks that every number in the claim
lines appears in a fact the answer cites. A second check asks that a short list of words is
backed by a fact **of the kind that can state it**, cited in the same sentence, not merely by a
cited fact that contains the word (owner, 2026-12-18; [§4](#4-alternatives-considered) says why). There are three groups of words, and each
group names the kinds of fact that back it. The kinds are sets of fact keys kept beside the
check; the plan fixes the lists before the offline count ([§6 step 1](#6-how-we-will-know-it-worked)):

| Words | Backed by | Kinds today |
| --- | --- | --- |
| **Leader words:** "most", "fewest", "least", "no other", "the only" | a cited **comparison fact** ([§3.1](#31-comparison-facts-derived-across-results)) that names a leader; for "most", "fewest" and "least", one whose statement uses the word | `pods_by_namespace` (planned) |
| **Quantifiers:** "all", "every", "none", "only" | a cited **aggregate fact**: one code states by counting a property over a whole set, such as a namespace's pods, a namespace's workloads, the nodes, or every life a container's record keeps | the comparison facts, `pods_ready`, `workloads_ready`, `nodes_ready`, `killed_in_every_retained_life` |
| **Status words:** "running", "pending", "failed", "succeeded", "completed" | a cited **phase fact**, or a comparison fact counted from phase facts, that names that phase ("completed" is phase Succeeded) | `pods_phase`, `pod_failed`, `pods_succeeded`; `pods_by_namespace` where it states Running counts |

- **A leader word needs a comparison that names a leader,** and "most", "fewest" and "least"
  must also appear in it. "No other" and "the only" also need that leader to be unique: a
  comparison that states a tie ([§3.1](#31-comparison-facts-derived-across-results)) backs "the most" for each tied namespace, never "the
  only" or "no other" (owner, 2026-12-27, [the review of #76](https://github.com/BenedatLLC/k8srca/pull/76#pullrequestreview-6524880193), finding 4). A partial comparison names no leader ([§3.1](#31-comparison-facts-derived-across-results)), so it is a comparison
  fact that still cannot back "the most" or "no other". "No other" and "the only" moved here
  from the quantifiers: they claim a comparison, and a `pods_ready` fact about one namespace
  would otherwise back "no other namespace has as many pods" ([#77](https://github.com/BenedatLLC/k8srca/issues/77), finding 2).
- **A quantifier need not appear in the fact.** Aggregate facts word their quantifiers in
  different ways ("all 3 nodes are Ready", "16 with every container ready", "default has no
  pods"), and what makes them back "all" is that code counted the whole set.
- **The namespace list is not an aggregate fact.** It names a set's members and states nothing
  about each one, so it backs no quantifier: cited for "all namespaces are healthy", it is the
  wrong kind ([#77](https://github.com/BenedatLLC/k8srca/issues/77), finding 2).
- **A comparison fact backs a status word when it counts that phase.** `pods_by_namespace` is
  derived from the `pods_phase` facts and states each namespace's Running count, so it backs
  "running", and the answer of [§3.5](#35-worked-examples)'s example 1 needs no second note for it. A comparison over
  a recording with no phase states no Running count and backs no status word ([#77](https://github.com/BenedatLLC/k8srca/issues/77), finding
  1; owner, 2026-12-18).
- **Facts the agent recorded never back these words** (`by: agent`, [010 §3.4](010-facts-and-short-answers.md#34-what-the-agent-still-writes)). They are the
  agent's reading of one result, not a count code made.
- **A fact of the wrong kind never backs them,** whatever its wording. A `pods_ready` fact never
  backs "running", and a fact whose scope reads "the pods of every namespace, as read" does not
  back "every namespace is healthy".

The check reads the same lines as the figure check: claim lines, up to a "Next steps" heading.
Words match whole and in any case, so "almost" is not "most" and "install" is not "all". "Most
likely", the answer's own heading ([010 §5.1](010-facts-and-short-answers.md#51-shape)), is not a comparison. **It reads each sentence's own citations** (owner, 2026-12-18, [#77](https://github.com/BenedatLLC/k8srca/issues/77), finding 2): a listed word
is backed only by the facts named by markers in the same sentence, and a sentence with a listed
word and no marker is flagged. A sentence ends at ".", "!" or "?" followed by a space, or at the
end of a line, so a list item is a sentence. This is not the relevance heuristic [#57](https://github.com/BenedatLLC/k8srca/issues/57) rejected,
which would match a sentence's subject to a fact's subject to guess which facts a claim rests
on: here the agent says which facts by where it puts the markers, and the check reads only
that. The figure check is unchanged and still reads the facts the whole answer cites ([010
§5.2](010-facts-and-short-answers.md#52-footnotes-and-the-host-checks)). A flagged word goes back in the same revision turn as the other findings, with the
instruction to cite, in that sentence, the fact that states it (a comparison fact where one
exists), or to reword the claim to what its cited facts state.

**When the key sets fall behind.** New facts will keep coming: from a new k8stools tool or
field, from a deriver written for a new knowledge-base entry, and from further comparisons
([§3.1](#31-comparison-facts-derived-across-results)). So the table beside the check classifies **every** key a deriver states, not only the
ones that back a word: aggregate, phase, comparison, or none (owner, 2026-12-27). A unit test
reads the key of every `Fact(...)` the facts layer constructs, from its syntax tree as
[tests/test_no_direct_cluster_access.py](../tests/test_no_direct_cluster_access.py) reads calls
(a key built from a pattern, such as `event_<reason>`, by its prefix), and fails on a key the
table does not list, and on a listed key no deriver states. A new fact therefore cannot merge
until someone decides which words it backs. A fact wrongly classified as none makes its words
flagged, never passed: the cost is a revision turn, not an unbacked claim.

**What it still passes.** It checks the kind of fact, not what the fact is about: "openebs has
the most restarts [F9]" passes when F9 is the pod comparison fact with "most" in it, and "every
pod in kube-system is ready [F4]" passes when F4 is openebs's `pods_ready` fact. Telling those
apart needs the claim read against the fact, which is the light reviewer's question ([design 011](011-decision-models.md)).
The offline count ([§6 step 1](#6-how-we-will-know-it-worked)) reads a sample of the sentences it passes for this. If it is
common, a later design could have the agent write claims in a structured form a check can read,
as [#77](https://github.com/BenedatLLC/k8srca/issues/77) suggests; not now, because it changes the answer format the grader and readers see. And
it may flag an ordinary sentence. The offline count over saved answers ([§6 step 1](#6-how-we-will-know-it-worked)) decides whether it is merged. It is in
the design because it is deterministic, costs nothing at run time, and the comparison facts of
[§3.1](#31-comparison-facts-derived-across-results) give a flagged claim something true to cite. If the offline count finds it flags too many
correct sentences, it is not merged, and [§3.1](#31-comparison-facts-derived-across-results), [§3.2](#32-reading-the-marker-forms-the-agent-writes) and [§3.6](#36-which-tool-calls-the-agent-makes) are merged without it ([§3.4](#34-when-it-is-merged-and-the-constitution)).

### 3.6 Which tool calls the agent makes

**The models choose every tool call; the facts layer makes none.** The worker derives facts from
the results of the calls the agent made, and never calls a tool on its own
([010 §3.1](010-facts-and-short-answers.md#31-where-it-runs)). So a comparison fact covers what
the agent happened to read, which is why [§3.1](#31-comparison-facts-derived-across-results) has it say what it does not cover. Code choosing
the first reads itself is [design 011](011-decision-models.md)'s collector, which is on hold
until [#70](https://github.com/BenedatLLC/k8srca/issues/70), this design's issue, closes.

How the calls are chosen today:
- **The coordinator** (`rca-coordinator`) picks among its own tools, the `triage` toolset in
  [`k8srca.yaml`](../k8srca.yaml), and delegates the rest to the investigator. For a diagnosis,
  SKILL.md's loop guides it: `kb_query.py open` ranks the candidate causes and names the
  cheapest check that would change the ranking
  ([010 §4](010-facts-and-short-answers.md#4-the-agent-the-loop-and-its-instructions)). An
  inventory question has no such loop; the prompts and the tool descriptions are all it has.
- **The investigator** (`k8s-investigator`, Claude Haiku 4.5, every k8stools tool) picks its
  own calls for the task it is given.

**A listing of pods across namespaces should be one call.** Over the 8 end-to-end sessions in
the development workspaces that called `k8s_get_pod_summaries`, all asking "Which namespace has
the most running pods, and how many?" (2026-12-12 and 13):

| Calls | Sessions |
| --- | --- |
| one call over every namespace | 4 |
| one call per namespace, 7 in all | 3 |
| 4 calls, one of them over every namespace | 1 |

The per-namespace pattern costs six extra calls and spreads the comparison over seven results;
one call over every namespace gives every namespace's facts from one result. The coordinator
does not hold `get_pod_summaries`, so in each session it delegated the count to the
investigator. Two things invite the per-namespace pattern:
- **The coordinator's brief.** All eight briefs named the seven namespaces, for example "The
  cluster has these 7 namespaces: default, kube-node-lease, … For each namespace, list the pods
  and count how many are in Running phase". It does not decide the pattern on its own: one
  session given nearly that brief made one call, and the one brief that named no namespaces
  ("For every namespace in the cluster, count…") also got one call.
- **The tool's description.** k8stools describes the argument as "namespace: one, or all", and
  never says that leaving it out lists every namespace in one call. Neither agent's prompt
  mentions the tool.

So this design adds two prompt lines:
- **The coordinator's prompt:** when it delegates a count or listing of pods across namespaces,
  it asks for one `get_pod_summaries` call with no namespace, and does not list the namespaces in
  the brief.
- **The investigator's prompt:** pods across several namespaces are listed with one
  `get_pod_summaries` call with no namespace, not one call per namespace.

These lines are not a rule written from one run
([process.md §2](../docs/process.md#2-tripwires), item 3). The per-namespace pattern recurs
across the end-to-end runs of several issues, [#50](https://github.com/BenedatLLC/k8srca/issues/50)'s and [#69](https://github.com/BenedatLLC/k8srca/pull/69)'s (3 of the 8 sessions above), and
the problem it feeds came up in [#49](https://github.com/BenedatLLC/k8srca/issues/49), [#57](https://github.com/BenedatLLC/k8srca/issues/57) and [#69](https://github.com/BenedatLLC/k8srca/pull/69) (owner, 2026-12-18).

And one upstream request
([constitution A4](../docs/constitution.md#a4-a-missing-capability-goes-upstream)): that
k8stools' description of `get_pod_summaries` say that omitting `namespace` lists every
namespace's pods in one call. It helps any client of the tool, and is adopted with the next
k8stools version between measurements. Filed as [k8stools#50](https://github.com/BenedatLLC/k8stools/issues/50), 2026-12-27; adopted after this design
merges, so step 3 measures the prompt lines alone.

**The coordinator's toolset does not change.**
[#50](https://github.com/BenedatLLC/k8srca/issues/50) kept pod listings with the investigator
because of their size: about 330 characters per pod, so 27 pods and about 9,000 characters on
the clusters we run on, but hundreds of thousands of characters on a cluster of thousands of
pods. That reason still holds, and the counts are rarely what a diagnosis needs: of the 795
archived scenario sessions, 90 called `get_pod_summaries` and 7 made a call over every namespace,
and the pod counts in scenario answers are about one workload ("ad, 1 pod, 0/1 ready"), which
`get_namespace_health` and `get_workload_report` state. The question that needs a count per
namespace comes from the end-to-end test's thread 3.3 ("Which namespace has the most running
pods, and how many?"), which was written to exercise inventory answers. How often people ask such
questions in Slack is not known. If the prompt lines do not bring the one-call pattern to the
criterion of [§6](#6-how-we-will-know-it-worked)'s small live run (step 3: pods listed in one call in at least nine of ten
runs), giving the coordinator the tool is the next option. A form of the tool that returns counts per namespace without the rows would be
a k8stools request once a cluster we run on is large enough to need it.

### Example 1: "the most running pods" (cases 1 and 2: a comparison and a status word)

Session `sesn_011J4AwX4vkGYbeFNR3H16CP`, from the end-to-end test
([tests/test_e2e_slack.py](../tests/test_e2e_slack.py)), which asks a fixed set of questions in
Slack threads keyed by number; this is its thread 3.3. The question:

> Which namespace has the most running pods, and how many? One sentence.

**Tool calls.** The coordinator listed the namespaces itself and delegated the count to the
investigator, which read each namespace in its own call:

| Result | Call | What came back |
| --- | --- | --- |
| 1 | `k8s_get_namespaces()` | 7 namespaces |
| 2 to 4 | `k8s_get_pod_summaries(namespace=...)` for `default`, `kube-node-lease`, `kube-public` | no pods (`[]`) |
| 5 | `k8s_get_pod_summaries(namespace="kube-system")` | 16 pods |
| 6 to 8 | the same for `local-path-storage`, `openebs`, `sregym` | 1, 9 and 1 pods |

Each pod comes back as one row; the first of result 5's sixteen:

```json
{"name": "calico-kube-controllers-79949b87d-mk67n", "namespace": "kube-system",
 "total_containers": 1, "ready_containers": 1, "restarts": 3, "node": "kind-worker3",
 "owner": "ReplicaSet/calico-kube-controllers-79949b87d", ...}
```

**Facts.** `pod_summaries` in [facts/derive.py](../src/k8srca/facts/derive.py) counts the rows
per namespace and the rows whose ready containers equal their total, and states one `pods_ready`
fact per namespace. The worker puts the facts above each result, so the investigator read
result 5 as:

```
result 5
facts (cite as [F<n>]):
[F2] kube-system has 16 pods, 16 with every container ready (the pods of kube-system, as read)

<the 16 rows>
```

The session's whole record, `facts.jsonl`:

| Fact | Statement | From result |
| --- | --- | --- |
| F1 | the cluster has 7 namespaces: default, kube-node-lease, kube-public, kube-system, local-path-storage, openebs, sregym | 1 |
| F2 | kube-system has 16 pods, 16 with every container ready | 5 |
| F3 | local-path-storage has 1 pod, 1 with every container ready | 6 |
| F4 | openebs has 9 pods, 9 with every container ready | 7 |
| F5 | sregym has 1 pod, 1 with every container ready | 8 |

Results 2 to 4 stated nothing, so the record cannot tell three empty namespaces from three never
read. The session ran on k8stools 4.7.0, so there was no phase and no `pods_phase` fact.

**The answer.** The first draft cited nothing:

> **kube-system** has the most running pods, with **16**.

The host checks found that it cites no facts and that 16 is in no cited fact, and sent one
revision turn. The revision added a marker:

> **kube-system** has the most running pods, with **16** [F2].

Posted, after rendering:

> **kube-system** has the most running pods, with **16** [1].
>
> *Evidence*
> [1] kube-system has 16 pods, 16 with every container ready (k8s_get_pod_summaries)

The checks passed it, because 16 is in F2. But F2 is about kube-system alone: nothing cited
compares it with the other six namespaces (case 1), and it says "ready", not "running" (case 2).
The follow-up ("Thanks. In one short sentence, what did you just tell me?") took a second
revision turn for the same reasons, and ended the same way.

A second session, `sesn_01YWhiXjQjiikfA5kMdRFwat`, asked the same question. Its investigator
made one `k8s_get_pod_summaries()` call over every namespace, which gave the same four
`pods_ready` facts from one result. Its first draft cited F1, the namespace list, for "16"; the
figure check caught it, and the revision cited F2. That is the revision turn doing its job, and
it still ends at case 1.

**What would change.** On k8stools 4.8.0, with [§3.1](#31-comparison-facts-derived-across-results) built:
- results 2 to 4 each state a fact: "default has no pods", and likewise for the other two;
- in the one-call session, `sesn_01YWhiXjQjiikfA5kMdRFwat`, the comparison would be complete
  too: its result listed every namespace's pods, so the three namespaces absent from it count as
  having none;
- each non-empty namespace also gets a `pods_phase` fact ("kube-system has 16 pods: 16
  Running");
- after each append, the worker states the comparison. This session read the namespaces in
  seven separate calls, so after result 8 it would give the counts and no leader: "Of the 7
  namespaces the cluster lists, all 7 read, in 7 separate calls between 23:59:46 and 23:59:47:
  kube-system 16 pods (16 Running), openebs 9 (9 Running), local-path-storage and sregym 1
  each (1 Running), default, kube-node-lease and kube-public none";
- in the one-call session it would name the leader: "Of the 7 namespaces the cluster lists, all
  7 read in one call at 00:01:49: kube-system has the most pods (16) and the most Running (16);
  then openebs, 9 (9 Running); local-path-storage and sregym, 1 each; default,
  kube-node-lease and kube-public have none".

The draft citing F2 would then fail the word check of [§3.3](#33-a-check-for-comparison-and-status-words): F2 is a `pods_ready` fact, neither
a comparison fact, which "most" needs, nor a fact that counts phase, which "running" needs. The revision turn would ask for the fact that states them. In this session no fact states
"most", so the agent would have to list the pods in one call or give the counts without a
leader. With one call, as in the one-call session and as [§3.6](#36-which-tool-calls-the-agent-makes)'s prompt lines ask, the posted
answer would read:

> **kube-system** has the most running pods, with **16** [1].
>
> *Evidence*
> [1] Of the 7 namespaces the cluster lists, all 7 read in one call at 00:01:49: kube-system has
> the most pods (16) and the most Running (16); then openebs, 9 (9 Running); … (comparison of k8s_get_pod_summaries
> results)

The one note backs both words: the comparison names the leader with "most", and it counts the
Running pods ([§3.3](#33-a-check-for-comparison-and-status-words)).

Had the investigator stopped after kube-system and openebs, the comparison would have read "Of
the 7 namespaces the cluster lists, 2 read: kube-system 16 pods (16 Running), openebs 9 (9
Running). Not read: default, kube-node-lease, kube-public, local-path-storage, sregym", with no
"most". An answer claiming "the most" from it would fail the word check, and the revision turn
would show the agent which five namespaces to read. With [§3.6](#36-which-tool-calls-the-agent-makes)'s prompt lines, the investigator
would more likely have read all seven in one call and never been in that position.

The small live run of [§6](#6-how-we-will-know-it-worked) (step 3: ten end-to-end runs of this
question, read by hand) checks whether the posted answer cites the comparison fact, and records the
revision turns it took.

### The prompt and SKILL.md lines

Two lines were added to the `k8s-rca` skill (`skills/k8s-rca/SKILL.md`):
- on the marker form: cite several facts as `[F3, F7]`, in the sentence they back, with no words
  inside the brackets, so the agent writes what the host reads;
- on leader words: "Name a leader ("the most", "the fewest", "the only", "no other") only when a
  fact states it, and cite that fact in the sentence. When none does, give the counts the facts
  state, or say what was not read." It was first written for every word of [§3.3](#33-a-check-for-comparison-and-status-words)'s lists, and
  narrowed to leader words when the offline count dropped that check (owner, 2026-12-27).

With both lines, the agent recorded facts of its own in 3 of 9 scenario sessions, against 8 of 9
without them and on `main`. In itbench-24 that lost the diagnosis: the port `kafka:9999` that
carries it is stated by no code fact, only by one the agent records, and the revision turn
dropped it when no fact backed it ([the step 4 journal](../docs/journal/2026-12-28-016-step4.md)). The marker normalising reads lists without
the first line, and the agent ignored the second in all ten step 3 runs, so both went. [§3.6](#36-which-tool-calls-the-agent-makes)'s
lines, in the coordinator's and investigator's prompts, went with [§3.1](#31-comparison-facts-derived-across-results). The development.md
rule that a fact about several subjects is a comparison fact went with it too.
