---
id: "017"
title: Quotes from tool results as evidence
type: change
status: draft
measured: false
owner: Jeff Fischer
issue: 87
plan: plans/017-quotes-as-evidence.md
built: []
not_built:
  - quote markers, checked against the result they name
  - revision findings that point at the fact or result stating a figure
  - each note's source described in words a reader can check, for facts and quotes
  - the skill's and the investigator's lines on quoting
  - constitution A5 amended to count a checked quote as evidence
waits_on: []
replaces: []
related: ["001", "010", "016"]
last_updated: 2027-01-01
---

# 017 — Quotes from tool results as evidence

An answer today may state a figure only if a [fact](../docs/glossary.md) it cites states it
([design 010 §5.2](010-facts-and-short-answers.md#52-footnotes-and-the-host-checks)). Facts are
written by code for the results it knows how to read, or recorded by the agent with a key from the
knowledge base's vocabulary. Everything else the agent reads, such as a port in a log line or the
HTTP statuses in an access log, cannot be cited, and the host's check asks for it to be dropped.
This design lets an answer cite a short quote from a numbered tool result, which the host checks
word for word against that result, as it checks fact markers against the facts. Read [design 010
§5](010-facts-and-short-answers.md#5-the-answer) first; the [016 retro](../docs/journal/2026-12-30-016-retro.md) says why this comes next.

## Contents

- [1. Problem](#1-problem)
- [2. Goal](#2-goal)
- [3. Approach](#3-approach)
- [4. Alternatives considered](#4-alternatives-considered)
- [5. What it changes](#5-what-it-changes)
- [6. How we will know it worked](#6-how-we-will-know-it-worked)
- [7. Open questions](#7-open-questions)

## 1. Problem

When an answer states a figure that no cited fact states, the host's check flags it and the
revision turn asks the agent to "cite the fact that states each, or drop the figure". Where no fact
states it, the only way to keep it is to record a fact of its own first. Mostly the agent drops it.

**First seen** in [plan 016's step 4](../plans/016-citation-coverage.md#step-4--the-scenario-suite-at-n3-as-a-regression-guard) (itbench-24, where the cause `kafka:9999` was dropped and a
diagnosis lost) and in the 2026-12-29 baseline (itbench-80, where the first diagnosis of the
scenario's cause was lost on a dropped "504 after 15s"). Both are in
[#87](https://github.com/BenedatLLC/k8srca/issues/87).

**Counted** offline across all 910 scenario run records in the run archive
([journal, 2026-12-31](../docs/journal/2026-12-31-87-count.md)):
- the check flagged 848 figures in 266 runs, and **649 (77%) were dropped** from the final answer;
- in the 2026-12-29 baseline, every one of the 45 answers had a revision turn, and 68 of 81
  flagged figures were dropped;
- dropped figures occur in all 15 scenarios, most in the log-heavy ones.

Of the 564 dropped figures whose session workspace is archived:

| Where it came from | Share |
| --- | --- |
| Word for word in a tool result the session read | 24% |
| The number in a result, with another unit or suffix | 15% |
| A 1–2 digit number found in a result (too short to be sure) | 21% |
| Stated by a fact the answer did not cite | 16% |
| In no result and no fact (mostly worked out by the agent) | 25% |

Only what the agent saw is searched: each result's text and structured content, not the call's
arguments. In a hand-labelled sample, all 20 word-for-word matches were the data the answer
reported, and none of 30 figures in no result looked wrong: 23 were worked out by the agent, 4
were general knowledge, and 3 were fragments of comma-grouped numbers from older versions of the
check.

**The lookup, tested before review.** The revision findings of
[§3.3](#33-revision-findings-that-say-where-the-figure-is) were simulated over the same 564
figures, as the host would run them: a fact that states the figure, else a line of a result with
the figure in it, cut to at most 160 characters. It names a source for **254 (45%)**: a fact for
88, a quote for 166. The other 310 keep today's finding: 141 are in no result, 118 are one or two
digits, and 51 are short numbers with a unit (`15s`, `3d`) that appear in results only in
another form.

**What it costs:** in the retro's offline comparison of 90 revised answers, the revision turn
gained no diagnoses and lost two, both on a dropped figure; 7 of its 12 lost checklist items were
cause items ([retro](../docs/journal/2026-12-30-016-retro.md#the-revision-turn-measured-offline)).

## 2. Goal

- An answer can cite what a tool returned, as a short quote from a numbered result, and the host
  checks the quote as mechanically as it checks a fact marker.
- The reader sees each quote in the Evidence block, and every note, for a quote or a fact, ends
  with a source they can check themselves: the object read, what was read and when, never the
  agent's own result number.
- A figure that a cited fact or a cited quote states passes the figures check.
- The revision turn stops asking for correct figures to be dropped when the fact or result that
  states them is in the session: it names them.
- Nothing else changes: facts, their derivers, the knowledge base's ranking and the other checks
  stay as they are.

**Out of scope:**
- figures the agent works out (ages, conversions, durations, percentages): a quarter of the
  dropped figures. They stay flagged for now
  ([§3.4](#34-figures-the-agent-works-out));
- claims with no figure in them ([#85](https://github.com/BenedatLLC/k8srca/issues/85) covers
  leader words);
- the architecture wiki as evidence ([#86](https://github.com/BenedatLLC/k8srca/issues/86)).

## 3. Approach

### 3.1 A quote marker

The agent already sees every result numbered (`result 12` above it,
[src/k8srca/tools.py](../src/k8srca/tools.py)), and the host saves every result in the
[evidence record](../src/k8srca/evidence.py). A quote marker names a result and quotes it:

```
checkout cannot reach its broker: it connects to kafka:9999 [R12: "dial tcp kafka:9999: connect: connection refused"].
```

- **Form:** `[R<n>: "<quote>"]`, next to or instead of fact markers. One quote per marker.
- **Check:** the quote, with runs of whitespace made single, appears in result n as the agent saw
  it: the text content, and the structured content as JSON. A quote that is not there, or names a
  result that does not exist, is a finding like a fact marker that names no fact.
- **Length:** at least 4 and at most 160 characters, so a quote is a line or part of one, not a
  page, and not a bare figure that could match anywhere. The limits are fixed in the plan before
  the first measurement.
- **Figures check:** a figure passes if a cited fact or a cited quote states it. The quote does not
  count toward the 300 words, as markers do not today.

Which cases it serves: any result, of any tool, with no code written for it in advance. That is
the class [#87](https://github.com/BenedatLLC/k8srca/issues/87) names, not one scenario; the count puts it at 39% to about 59% of the dropped figures.

### 3.2 What the reader sees, and where each note says it came from

**The host** is the k8srca process between the agent and the person: the orchestrator (the Slack
bot, `k8srca slack run`) in production, the scenario runner in tests. The agent never posts; the
host reads the session's workspace on the same machine (`facts.jsonl` and the saved results),
runs the checks and the revision turn, renders the answer and posts it
([design 010 §5.2](010-facts-and-short-answers.md#52-footnotes-and-the-host-checks)).

**What the agent sees.** Each tool result arrives with its number and the facts code read from it
above it:

```
result 12
facts (cite as [F<n>]):
[F14] checkout: 0 of 1 pods ready

<the result: here, the last 100 lines of checkout's log>
```

**What the agent writes.** Markers in its prose; it writes no notes, and no Evidence or Sources
section (the skill says so today, and 017 keeps it):

```
**Most likely (very likely):** checkout's new config points it at the wrong Kafka port, so every order fails [F3][R12: "dial tcp kafka:9999: connect: connection refused"].
```

**What the host posts** (illustrative). Each marker becomes a number in order of first use, and the notes go in
an Evidence block at the bottom of the same message. A fact's note is its statement, from
`facts.jsonl`; a quote's note is the quote. Each note ends with where it came from:

> **Most likely (very likely):** checkout's new config points it at the wrong Kafka port, so every
> order fails [1][2].
>
> *Evidence*
> [1] checkout: pod template changed 14m ago, revision 2 (workload report for default/checkout, read 16:50 UTC)
> [2] "dial tcp kafka:9999: connect: connection refused" (logs of default/checkout-546dd7dbd9-6vbdp, container checkout, last 100 lines, read 16:50 UTC)

**The source in words a reader can check.** Today a fact's note ends with the tool's name
(`get_workload_report`), and a fact the agent recorded ends with "the agent's reading of result
6". Neither lets a reader go and look: "result 6" is the agent's own numbering, and a tool name
does not say what it was asked. 017 replaces both with the object read, what was read, and when,
so a reader can read the same thing again with their own tools:
- **Where it comes from:** the saved result holds the tool, its arguments and the time of the call
  (`evidence/<session>/<n>-<tool>.json`), and since 016 a fact records the call it was first read
  from. The host builds the description from those; the agent writes none of it.
- **The common tools get a description written for each:** logs (namespace/pod, container, lines
  or window), a log pattern summary, a workload report, events (namespace, object), namespace
  health, pod and node summaries, and a Prometheus query (the query itself, and its range). In 40
  archived sessions these were 275 of 350 calls.
- **Any other tool** gets a generic description: its name with its arguments, such as
  `get_service_summaries(namespace=default)`. Nothing is left as a bare number, and a new tool
  needs no code to be described, only to be described well.
- **The time** is in UTC, to the minute, so a reader comparing with a later read knows what may
  have changed since.
- **A fact the agent recorded** reads "the agent's reading of" followed by the same description
  of the result it read.

### 3.3 Revision findings that say where the figure is

When a figure is flagged, the host looks for it before writing the finding, and names what it
finds:
- **in a fact the answer did not cite:** "9999 is stated by F14: cite it" (16% of dropped figures);
- **in a result:** "9999 is in result 12: quote the line, as [R12: "..."]", with the line it found,
  shortened to the quote limit (29% of dropped figures in the simulation of [§1](#1-problem));
- **in neither:** today's finding.

A figure of one or two digits is looked up in facts only: in results it matches too much to point
at. This part changes only the text of a finding the agent already receives; it serves every
scenario. The findings go to the agent, so they keep its numbering; only what the reader sees
changes ([§3.2](#32-what-the-reader-sees-and-where-each-note-says-it-came-from)).

### 3.4 Figures the agent works out

A figure the agent works out from what it read (a 7.5-minute window from two timestamps, 1433Mi
written as 1.4Gi, a share of requests) is in no fact or result, so the figures check flags it. In
the count these were about a quarter of the dropped figures, and none in the sample of 30 looked
wrong. The check exists for them all the same: in [design 010's measurements](010-facts-and-short-answers.md#1-why-what-the-measurements-showed), 55% of the agent's
unsupported claims were counts and time spans derived by hand, and some were wrong. The choices:

- **(a) Leave them flagged,** as today. The agent rewords ("about eight minutes") or drops the
  figure. No new code; worked-out figures keep getting lost.
- **(b) Check common kinds of derivation in code,** when the sentence cites its inputs: a duration
  between two cited timestamps, a unit conversion, a ratio or share of cited counts. These are
  generic arithmetic, not any scenario's, so they fit
  [P11](../docs/constitution.md#p11-fix-the-class-of-failure-not-the-instance), and the sample
  suggests they cover most worked-out figures. But it is code written in advance, with its own
  rules about rounding and which inputs count.
- **(c) Let a figure pass when its sentence cites evidence,** and leave whether it is right to the
  light reviewer model, which is built but off ([010 §6](010-facts-and-short-answers.md#6-the-knowledge-base-and-the-light-reviewer)). The most flexible; it gives up the
  mechanical guarantee 010 wanted.

**Decision (owner, 2027-01-01):** start with (a). Build the rest of 017, measure it, and count and
sample the worked-out figures that remain flagged in step 2 ([§6](#6-how-we-will-know-it-worked)); then decide whether (b) is worth a
design of its own.

### 3.5 What the agent is told

- **The skill** (`skills/k8s-rca/SKILL.md`), in the Facts section: a result can be quoted, with
  the form and one example. In the answer section, "a figure in the prose must be in a fact it
  cites" becomes "in a fact or a quote it cites".
- **The investigator** (`agents/k8s-investigator.system.md`) already quotes log lines exactly;
  it is asked to give the result number with each quote, so the coordinator can cite it.

That is two short passages and one sentence. 016 showed that lines about how to cite can change
how the agent collects evidence: in [plan 016's step 4](../plans/016-citation-coverage.md#step-4--the-scenario-suite-at-n3-as-a-regression-guard), its two citation paragraphs cut the sessions that recorded a fact
of their own from 8 of 9 to 3 of 9. Quotes could do the same, since a quote is easier than
recording a fact, and the knowledge base's ranking (`kb_query.py open`) reads facts, not quotes.
The plan measures that ([§6](#6-how-we-will-know-it-worked)).

### 3.6 How it keeps the constitution

- **[A5](../docs/constitution.md#a5-code-states-the-facts-the-model-judges)** says code states the facts and the model judges, enforced by "every figure in the prose
  appears in a cited fact". A quote is not a fact: code does not interpret it, it only checks that
  the text is in the result. A5 is amended to say an answer may also cite a quote from a tool
  result, checked word for word, and that interpretations of text (what a log means) are still
  facts the agent records. Both developers have agreed to the change (owner, 2027-01-01), as the
  constitution's change rule requires; [P11](../docs/constitution.md#p11-fix-the-class-of-failure-not-the-instance) pointed at
  this design as the place for it. The proposed text:

> ### A5. Code states the facts; the model judges
>
> Observations from tool results become numbered facts in code
> ([design 010](../designs/010-facts-and-short-answers.md)). The model chooses what to check,
> weighs the evidence and writes the answer, citing what it relies on: facts, and short quotes
> from the tool results it read, which the host checks word for word against the result they name
> ([design 017](../designs/017-quotes-as-evidence.md)). A quote shows what a tool returned; what
> it means is the model's judgement or, where the answer rests on it, a fact the agent or a
> decision model records and marks as such.
>
> - **Why:** in the measurements behind design 010, 55% of the agent's unsupported claims were
>   counts, time spans and generalizations it derived by hand; facts alone left 77% of the
>   figures the check flagged dropped, many of them correct text the tools had returned
>   ([017 §1](../designs/017-quotes-as-evidence.md#1-problem)).
> - **Enforced by:** the host's answer checks (every marker resolves to a fact or to text in the
>   result it names, every figure in the prose appears in a cited fact or quote), and review.

  The constitution is changed in the pull request that builds the quote check, so that A5 never
  names a check the code does not make.
- **Read-only, credentials, what leaves:** unchanged. Quotes come from results the session already
  received, after the MCP server's redaction; the note posts to the same thread as today's answer.
- **Tests:** hermetic, on synthetic results and facts, as render's tests are today.

### 3.7 Data flow

```mermaid
sequenceDiagram
    participant A as Session (coordinator)
    participant O as Host (orchestrator or scenario runner)
    participant W as Workspace (facts.jsonl, evidence/)
    A-->>O: answer with [F7] and [R12: "..."]
    O->>W: read facts and the results named
    O->>O: markers resolve, each quote is in its result,<br/>every figure is in a cited fact or quote
    alt a finding
        O->>W: look up each flagged figure in facts and results
        O->>A: one revision turn, naming where each figure is
        A-->>O: revised answer
    end
    O->>O: render: notes for facts and quotes
```

## 4. Alternatives considered

[#87](https://github.com/BenedatLLC/k8srca/issues/87) listed four options under "Options to compare". Its option 1, a quote from a tool
result, is this design's approach ([§3.1](#31-a-quote-marker)). The alternatives below are its
other three options, then two that came up while writing this design.

1. **Accept a figure found in any result the session read, with no quote**
   ([#87](https://github.com/BenedatLLC/k8srca/issues/87)'s option 2). No prompt change at all. Not chosen: the reader sees no source, and
   a figure can appear in a result with another meaning (21% of dropped figures are one or two
   digits). [§3.3](#33-revision-findings-that-say-where-the-figure-is) keeps its useful part: the
   host looks the figure up, and asks for a quote.
2. **Free-form facts of the agent's own** ([#87](https://github.com/BenedatLLC/k8srca/issues/87)'s option 3), with the knowledge-base key
   optional. Keeps one kind of evidence, but it is a separate step before the answer, and how often
   the agent takes it has proved fragile ([plan 016's step 4](../plans/016-citation-coverage.md#step-4--the-scenario-suite-at-n3-as-a-regression-guard)). A quote is written where
   the claim is.
3. **More code facts** ([#87](https://github.com/BenedatLLC/k8srca/issues/87)'s option 4). Still worth doing for common, well-understood
   cases, but each covers one kind of result, and the long tail is never covered
   ([P11](../docs/constitution.md#p11-fix-the-class-of-failure-not-the-instance)).
4. **Notes the agent writes as footnote definitions,** `[R12]` in the prose and `[R12]: "..."` at
   the end. Checking would be no harder: the host would parse the definitions and run the same
   test, and the reader sees the same Evidence block. Not chosen: a marker and its definition can
   come apart, which adds two findings (a marker with no definition, a definition no marker uses),
   and asking for a block of notes at the end cuts across the skill's rule to write no Evidence or
   Sources section, which exists because the agent used to write its own. Written in the marker,
   the quote sits next to the claim it backs.
5. **Drop the figures check.** Loses design 010's guard against counts and time spans derived by
   hand, which were 55% of the unsupported claims behind it
   ([010 §1](010-facts-and-short-answers.md#1-why-what-the-measurements-showed)).

## 5. What it changes

- **[Design 010 §5.2](010-facts-and-short-answers.md#52-footnotes-and-the-host-checks):** the host checks gain the quote check, the figures check reads cited
  quotes, and each note ends with the source described in [§3.2](#32-what-the-reader-sees-and-where-each-note-says-it-came-from) instead of a tool name or "result
  n". **[Design 001 §7.2](001-architecture.md#72-a-turn)** and the **[glossary](../docs/glossary.md)** ("Fact marker", and a new "Quote marker") to
  match.
- **Constitution [A5](../docs/constitution.md#a5-code-states-the-facts-the-model-judges):** amended as in [§3.6](#36-how-it-keeps-the-constitution).
- **The measuring instrument:** unchanged. The checklist grader reads the rendered answer, in which
  quotes appear as notes, as fact notes do; its separate list of cited facts is left as it is.
- **Upstream:** nothing.

## 6. How we will know it worked

In outline; the plan gives each step's five fields.

1. **Offline, no cost.** Build the check, the rendering and the lookup, with unit tests. Run the
   built lookup over the archive's flagged figures: it should name a source for the same 45% the
   simulation did ([§1](#1-problem)), within a few figures. A large gap means the built lookup
   differs from the one this design was sized on, and stops the step until it is explained.
2. **Live, the scenario suite at n=3** (about $17 of sessions and $3 of grading), against the
   2026-12-29 baseline:
   - **Target:** the share of flagged figures dropped falls from 84% in the baseline to at most
     half that; no diagnosis is lost to a dropped figure that a result states.
   - **Guard:** no scenario regresses under the usual rule.
   - **Worked-out figures:** count the flagged figures that remain and are in no fact or result,
     and label a sample, to decide on choice (b) in [§3.4](#34-figures-the-agent-works-out).
   - **Side effects:** sessions that record a fact of their own (19 of 45 in the baseline), answer
     length, tool calls and cost per session stay within the baseline's spread.
   - **Stop:** a side effect outside its bound, as in [plan 016's step 4](../plans/016-citation-coverage.md#step-4--the-scenario-suite-at-n3-as-a-regression-guard), stops the step for the owner's
     decision before anything else changes.

## 7. Open questions

- [ ] **[A5](../docs/constitution.md#a5-code-states-the-facts-the-model-judges)'s amendment:** both developers agreed to change A5 (owner, 2027-01-01). Its wording,
  proposed in [§3.6](#36-how-it-keeps-the-constitution), is for the owner to confirm.
- [ ] **The quote limits** (4 to 160 characters): fixed in the plan before step 1 ([§6](#6-how-we-will-know-it-worked)). Owner.
- [x] **Figures the agent works out:** start with choice (a), leaving them flagged; decide on (b)
  after step 2 (owner, 2027-01-01; [§3.4](#34-figures-the-agent-works-out)).
- [ ] **Follow-up turns:** the orchestrator checks every turn's answer; a quote on a follow-up names
  a result from an earlier turn. Results are numbered across turns, so it should work as facts do;
  the plan's e2e check confirms it. Author.
