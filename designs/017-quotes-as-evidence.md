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
  - the skill's and the investigator's lines on quoting
  - constitution A5 amended to count a checked quote as evidence
waits_on: []
replaces: []
related: ["001", "010", "016"]
last_updated: 2026-12-31
---

# 017 — Quotes from tool results as evidence

An answer today may state a figure only if a [fact](../docs/glossary.md) it cites states it
([design 010 §5.2](010-facts-and-short-answers.md#52-footnotes-and-the-host-checks)). Facts are
written by code for the results it knows how to read, or recorded by the agent with a key from the
knowledge base's vocabulary. Everything else the agent reads, such as a port in a log line or the
HTTP statuses in an access log, cannot be cited, and the host's check asks for it to be dropped.
This design lets an answer cite a short quote from a numbered tool result, which the host checks
word for word against that result, as it checks fact markers against the facts. Read design 010
§5 first; the [016 retro](../docs/journal/2026-12-30-016-retro.md) says why this comes next.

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

**First seen** in plan 016's step 4 (itbench-24, where the cause `kafka:9999` was dropped and a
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
| A 1–2 digit number found in a result (too short to be sure) | 22% |
| Stated by a fact the answer did not cite | 16% |
| In no result and no fact (mostly worked out by the agent) | 24% |

In a hand-labelled sample, all 20 word-for-word matches were the data the answer reported, and
none of 30 figures in no result looked wrong.

**What it costs:** in the retro's offline comparison of 90 revised answers, the revision turn
gained no diagnoses and lost two, both on a dropped figure; 7 of its 12 lost checklist items were
cause items ([retro](../docs/journal/2026-12-30-016-retro.md#the-revision-turn-measured-offline)).

## 2. Goal

- An answer can cite what a tool returned, as a short quote from a numbered result, and the host
  checks the quote as mechanically as it checks a fact marker.
- The reader sees each quote, with the result and tool it came from, in the Evidence block.
- A figure that a cited fact or a cited quote states passes the figures check.
- The revision turn stops asking for correct figures to be dropped when the fact or result that
  states them is in the session: it names them.
- Nothing else changes: facts, their derivers, the knowledge base's ranking and the other checks
  stay as they are.

**Out of scope:**
- figures the agent works out (ages, conversions, durations, percentages): a quarter of the
  dropped figures. They stay flagged ([§7](#7-open-questions), question 3);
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
- **Rendering:** the marker becomes a numbered note like a fact's; the note prints the quote and
  its source: `[3] "dial tcp kafka:9999: connect: connection refused" (result 12,
  get_logs_for_pod)`. The quote does not count toward the 300 words, as markers do not today.
- **Figures check:** a figure passes if a cited fact or a cited quote states it.

Which cases it serves: any result, of any tool, with no code written for it in advance. That is
the class #87 names, not one scenario; the count puts it at 39% to about 60% of the dropped figures.

### 3.2 Revision findings that say where the figure is

When a figure is flagged, the host looks for it before writing the finding, and names what it
finds:
- **in a fact the answer did not cite:** "9999 is stated by F14: cite it" (16% of dropped figures);
- **in a result:** "9999 is in result 12: quote the line, as [R12: "..."]", with the line it found,
  shortened to the quote limit;
- **in neither:** today's finding.

A figure of one or two digits is looked up in facts only: in results it matches too much to point
at. This part changes only the text of a finding the agent already receives; it serves every
scenario.

### 3.3 What the agent is told

- **The skill** (`skills/k8s-rca/SKILL.md`), in the Facts section: a result can be quoted, with
  the form and one example. In the answer section, "a figure in the prose must be in a fact it
  cites" becomes "in a fact or a quote it cites".
- **The investigator** (`agents/k8s-investigator.system.md`) already quotes log lines exactly;
  it is asked to give the result number with each quote, so the coordinator can cite it.

That is two short passages and one sentence. 016 showed that lines about how to cite can change
how the agent collects evidence: its two citation paragraphs cut the sessions that recorded a fact
of their own from 8 of 9 to 3 of 9. Quotes could do the same, since a quote is easier than
recording a fact, and the knowledge base's ranking (`kb_query.py open`) reads facts, not quotes.
The plan measures that ([§6](#6-how-we-will-know-it-worked)).

### 3.4 How it keeps the constitution

- **A5** says code states the facts and the model judges, enforced by "every figure in the prose
  appears in a cited fact". A quote is not a fact: code does not interpret it, it only checks that
  the text is in the result. A5 is amended to say an answer may also cite a quote from a tool
  result, checked word for word, and that interpretations of text (what a log means) are still
  facts the agent records. This needs both developers' agreement (the constitution's change
  rule); [P11](../docs/constitution.md#p11-fix-the-class-of-failure-not-the-instance) pointed at
  this design as the place for it.
- **Read-only, credentials, what leaves:** unchanged. Quotes come from results the session already
  received, after the MCP server's redaction; the note posts to the same thread as today's answer.
- **Tests:** hermetic, on synthetic results and facts, as render's tests are today.

### 3.5 Data flow

```mermaid
sequenceDiagram
    participant A as Session (coordinator)
    participant O as Host (orchestrator or scenario runner)
    participant W as Workspace (facts.jsonl, evidence/)
    A-->>O: answer with [F7] and [R12: "..."]
    O->>W: read facts and the results named
    O->>O: markers resolve; each quote is in its result;<br/>every figure in a cited fact or quote
    alt a finding
        O->>W: look up each flagged figure in facts and results
        O->>A: one revision turn, naming where each figure is
        A-->>O: revised answer
    end
    O->>O: render: notes for facts and quotes
```

## 4. Alternatives considered

- **Accept a figure found in any result the session read, with no quote** (#87's option 2). No
  prompt change at all. Not chosen: the reader sees no source, and a figure can appear in a result
  with another meaning (22% of dropped figures are one or two digits). §3.2 keeps its useful part:
  the host looks the figure up, and asks for a quote.
- **Free-form facts of the agent's own** (option 3), with the knowledge-base key optional. Keeps one
  kind of evidence, but it is a separate step before the answer, and how often the agent takes it
  has proved fragile (016's step 4). A quote is written where the claim is.
- **More code facts** (option 4). Still worth doing for common, well-understood cases, but each
  covers one kind of result, and the long tail is never covered
  ([P11](../docs/constitution.md#p11-fix-the-class-of-failure-not-the-instance)).
- **Drop the figures check.** Loses design 010's guard against counts and time spans derived by
  hand, which were 55% of the unsupported claims behind it.

## 5. What it changes

- **Design 010 §5.2:** the host checks gain the quote check, and the figures check reads cited
  quotes. **Design 001 §7.2** and the **glossary** ("Fact marker", and a new "Quote marker") to
  match.
- **Constitution A5:** amended as in [§3.4](#34-how-it-keeps-the-constitution).
- **The measuring instrument:** unchanged. The checklist grader reads the rendered answer, in which
  quotes appear as notes, as fact notes do; its separate list of cited facts is left as it is.
- **Upstream:** nothing.

## 6. How we will know it worked

In outline; the plan gives each step's five fields.

1. **Offline, no cost.** Build the check, the rendering and the lookup, with unit tests. Run the
   lookup over the archive's flagged figures: for how many would the revision finding have named a
   fact or a result line? Expected: at least half of the checkable dropped figures. Stop if it is
   under a third: the revision text alone would not change much, and the design is re-scoped.
2. **Live, the scenario suite at n=3** (about $17 of sessions and $3 of grading), against the
   2026-12-29 baseline:
   - **Target:** the share of flagged figures dropped falls from 84% in the baseline to at most
     half that; no diagnosis is lost to a dropped figure that a result states.
   - **Guard:** no scenario regresses under the usual rule.
   - **Side effects:** sessions that record a fact of their own (19 of 45 in the baseline), answer
     length, tool calls and cost per session stay within the baseline's spread.
   - **Stop:** a side effect outside its bound, as in 016's step 4, stops the step for the owner's
     decision before anything else changes.

## 7. Open questions

- [ ] **A5's amendment:** its wording, and the second developer's agreement. Owner and the
  second developer.
- [ ] **The quote limits** (4 to 160 characters): fixed in the plan before step 1. Owner.
- [ ] **Figures the agent works out:** a quarter of dropped figures. Leave them flagged, or accept
  a figure worked out from cited facts when the answer says how? Not in this design; decided after
  step 2 shows what is left. Owner.
- [ ] **Follow-up turns:** the orchestrator checks every turn's answer; a quote on a follow-up names
  a result from an earlier turn. Results are numbered across turns, so it should work as facts do;
  the plan's e2e check confirms it. Author.
