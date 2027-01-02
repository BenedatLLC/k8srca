---
id: "017"
title: Quotes from tool results as evidence
type: change
status: in progress
measured: true
owner: Jeff Fischer
issue: 87
plan: plans/017-quotes-as-evidence.md
built:  # on branch 95-quotes-as-evidence, plan step 1 (2027-01-02); not merged
  - quote markers, checked against the result they name
  - the figures check reading times whole, values in other formats, and figures worked out in their sentence
  - a derivation marker, evaluated by the host; its sentence for the agent awaits step 2's pilot
  - revision findings that point at the fact or result stating a figure
  - each note's source described in words a reader can check, for facts and quotes
  - secret-looking values masked in the arguments a note prints
  - the skill's and the investigator's lines on quoting
not_built:
  - constitution A5 amended to count a checked quote as evidence
waits_on: []
replaces: []
related: ["001", "010", "011", "016"]
last_updated: 2027-01-02
---

# 017 — Quotes from tool results as evidence

An answer today may state a figure only if a [fact](../docs/glossary.md) it cites states it
([design 010 §5.2](010-facts-and-short-answers.md#52-footnotes-and-the-host-checks)). Facts are
written by code for the results it knows how to read, or recorded by the agent with a key from the
knowledge base's vocabulary. Everything else the agent reads, such as a port in a log line or the
HTTP statuses in an access log, cannot be cited, and the host's check asks for it to be dropped.
This design lets an answer cite a short quote from a numbered tool result, which the host checks
word for word against that result, as it checks fact markers against the facts. Read [design 010
§5](010-facts-and-short-answers.md#5-the-answer) first; the [016 retro](../docs/journal/2026-12-30-016-retro.md) says why this comes next. Its adversarial review is
[#93](https://github.com/BenedatLLC/k8srca/issues/93), answered in the
[appendix](#appendix-answers-to-the-adversarial-review).

## Contents

- [1. Problem](#1-problem)
- [2. Goal](#2-goal)
- [3. Approach](#3-approach)
- [4. Alternatives considered](#4-alternatives-considered)
- [5. What it changes](#5-what-it-changes)
- [6. How we will know it worked](#6-how-we-will-know-it-worked)
- [7. Open questions](#7-open-questions)
- [Appendix: answers to the adversarial review](#appendix-answers-to-the-adversarial-review)
  - [Changes since the review](#changes-since-the-review)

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

**The lookup, tested before review.** The checks and revision findings of
[§3.3](#33-figures-read-whole-in-another-format-or-worked-out) and
[§3.4](#34-revision-findings-that-say-where-the-figure-is) were simulated over the same 564
figures, as the host would run them. They would name a source for **363 (64%)**:

| What the host would do | Figures | Share |
| --- | --- | --- |
| Name a fact that states it | 88 | 16% |
| Offer a quote from a result | 152 | 27% |
| Find the whole timestamp, date or duration it is a piece of, in a fact or result | 50 | 9% |
| Find the same value in another unit or format (`10m53s` as "~11 minutes", `1503238553600m` as "1.4Gi") | 61 | 11% |
| Find it worked out from two sourced figures in its own sentence (513 of 517 as 99.2%) | 12 | 2% |
| Nothing: today's finding | 201 | 36% |

On the 2026-12-29 baseline alone, 42 of its 68 dropped figures have a source; if the agent kept
all of them, 32% of flagged figures would still be dropped, against 84% today.

Checked by hand: of 30 quotes the lookup would offer, 27 back the sentence they would be cited
in; the other 3 were the same digits with another meaning (`100%` matched an IP address), and
the rules of [§3.4](#34-revision-findings-that-say-where-the-figure-is) now exclude them. As a
control, the 61 figures matched in another format were tested against another session's results:
3 matched there too, so about 1 in 20 such matches may be coincidence. Of the 23 worked-out
figures in the count's hand-labelled sample, 16 were right when checked against the session's
results, 5 could not be confirmed quickly, and 2 were one wrong conversion: a node's
`65701196Ki` written as "65GB", which is 67.3 GB. The format rule rejects that one.

**What it costs:** in the retro's offline comparison of 90 revised answers, the revision turn
gained no diagnoses and lost two, both on a dropped figure; 7 of its 12 lost checklist items were
cause items ([retro](../docs/journal/2026-12-30-016-retro.md#the-revision-turn-measured-offline)).

## 2. Goal

- An answer can cite what a tool returned, as a short quote from a numbered result, and the host
  checks the quote as mechanically as it checks a fact marker.
- The reader sees each quote in the Evidence block, and every note, for a quote or a fact, ends
  with a source they can check themselves: the object read, what was read and when, never the
  agent's own result number.
- A figure passes the figures check when a cited fact or quote states it, whole (a timestamp is one
  figure, not three), or in another unit or format, or when it is worked out from figures in its
  own sentence that pass.
- The revision turn stops asking for correct figures to be dropped when the session holds their
  source: it names the fact, or offers the line to quote.
- Nothing else changes: facts, their derivers, the knowledge base's ranking and the other checks
  stay as they are.

**Out of scope:**
- figures no session result or fact can source: worked out from the agent's own scripts,
  general knowledge, or approximations with no stated inputs
  ([§3.5](#35-figures-no-check-can-source));
- claims with no figure in them ([#85](https://github.com/BenedatLLC/k8srca/issues/85) covers
  leader words);
- the architecture wiki as evidence ([#86](https://github.com/BenedatLLC/k8srca/issues/86)), and the knowledge base as
  evidence ([#94](https://github.com/BenedatLLC/k8srca/issues/94));
- judging reasoning that is not arithmetic, which needs a decision model ([design 011](011-decision-models.md)).

## 3. Approach

### 3.1 A quote marker

The agent already sees every result numbered (`result 12` above it,
[src/k8srca/tools.py](../src/k8srca/tools.py)), and the host saves every result in the
[evidence record](../src/k8srca/evidence.py). A quote marker names a result and quotes it:

```
checkout cannot reach its broker: it connects to kafka:9999 [R12: "dial tcp kafka:9999: connect: connection refused"].
```

- **Form:** `[R<n>: "<quote>"]`, next to or instead of fact markers. One quote per marker.
  The marker ends at the first `"]`; a `"` before that is part of the quote, written as it
  appears in the result, with no escaping. So an access-log line quotes as it reads:
  `[R12: "POST /api/checkout HTTP/1.1" 504 UT response_timeout"]`. Only a quote that itself
  contains `"]` has to be cut shorter, and the word-for-word check applies either way. Of the 152
  quotes the lookup would offer in [§1](#1-problem)'s simulation, 88 contain a `"` and none
  contains `"]`.
- **Check:** the quote, with runs of whitespace made single, appears in result n as the agent saw
  it: the text content, and the structured content as JSON. A quote that is not there, or names a
  result that does not exist, is a finding like a fact marker that names no fact.
- **Length:** at least 4 and at most 200 characters, so a quote is a line or part of one, not a
  page, and stays about two lines in a Slack note (owner, 2027-01-01). Measured on the 152 quotes
  the lookup would offer in [§1](#1-problem)'s simulation:
  - the result line holding the figure is typically about 320 characters (mostly access-log
    lines), and 102 of the 152 are longer than 160;
  - choosing the line by its shared words and then the shortest span of it covering the figure
    and every word it shares with its sentence, as [§3.4](#34-revision-findings-that-say-where-the-figure-is) does, the span fits within 80
    characters for 74 of 152, 120 for 85, 160 for 114, **200 for 148 (97%)** and 240 for 150. A
    160-character limit would cut 38 of the 152 short of the words their sentence relies on (such
    as the request path), 200 would cut 4. Some shared words are incidental, so a good quote is
    often shorter;
  - the text the agent already puts in backticks in its answers is short: across the 910 archived
    answers, a median of 15 characters, 41 at the 90th percentile and 202 at the 99th.

  The minimum of 4 has no measurement behind it, and needs none to be safe: a quote is checked only
  against the result it names, so even `9999` is pinned to its source.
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
above it. This is how results are shown today (`src/k8srca/tools.py`), and 017 keeps it: the
agent sees each fact next to the result it came from, which is what lets one rule cover both kinds
of marker ([§3.6](#36-what-the-agent-is-told)).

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
  health, pod and node summaries, and a Prometheus query (the query itself, and its range). Across
  the archive these were 3,968 of 4,911 calls (81%; `87-tool-share.py` in the run archive).
- **Any other tool** gets a generic description: its name with its arguments, such as
  `get_service_summaries(namespace=default)`. Nothing is left as a bare number, and a new tool
  needs no code to be described, only to be described well.
- **Arguments are printed as the agent wrote them, with anything that looks like a secret
  masked,** search patterns and Prometheus queries included. Across 4,911 archived calls, 21%
  carry free text (`grep`, `pattern`, `promql`, `match`), and those are the calls a reader
  cannot rerun without it. Before a note is rendered, the host masks, in every argument value:
  the value of any key or label named like a credential (`password`, `passwd`, `secret`,
  `token`, `apikey`, `api_key`, `auth`, `credential`, `private_key`, in `key=value`,
  `key: value` or `key="value"` form), bearer and basic authorization values, and any unbroken run
  of 32 or more base64 or hex characters (a key, a token, a certificate body). Each is printed as
  `***`, so the note shows a value was there. Object names, namespaces, metric names and ordinary
  search words are untouched. A hermetic test plants secrets of each kind in a query and a
  search pattern and checks that none reaches the rendered note. Why
  ([§3.7](#37-how-it-keeps-the-constitution)).
- **The time** is in UTC, to the minute, so a reader comparing with a later read knows what may
  have changed since.
- **A fact the agent recorded** reads "the agent's reading of" followed by the same description
  of the result it read.

### 3.3 Figures read whole, in another format, or worked out

Today's check splits numbers: `23:13:57` is checked as `23`, `13` and `57`, and `3d20h` as `3d`
and `20h`. In the simulation, reading them whole gives a source to 50 of the 564 dropped figures
([§1](#1-problem)). And a figure the agent
restates in a reader's units, such as `PT10M53S` as "about 11 minutes", is in no fact as written.
The check gains three rules, each general to every tool:

1. **A timestamp, date or duration is one figure.** It passes when a cited fact or quote contains
   it, as the same time (`23:13:57` matches `2026-10-31T23:13:57.893Z`) or, for a duration, as
   the same length to its smallest unit.
2. **The same value in another unit or format passes.** Values in cited facts and quotes are read
   in their standard forms: Kubernetes quantities (`Ki`, `Mi`, `Gi`, `m`), ISO 8601 durations,
   milliseconds. A figure with a unit passes when it equals one of them, rounded to the figure's
   own precision; with a word such as "about" or "~" before it, within 5%; with "+" after it
   ("7900+"), when the value is at least the figure.
3. **A figure worked out in its own sentence passes,** when its inputs are in the sentence and
   pass themselves: a share or ratio ("513 of 517 (99.2%)"), a span between two times ("from
   23:12:52 to 23:20:25, about 7.5 minutes"), or a sum, difference or product ("a 20Mi limit with
   GOMEMLIMIT at 16MiB leaves ~4MiB"). The host recomputes it, rounded to the figure's precision.
   It stays within the sentence on purpose: searched across the whole answer, pairs of sourced
   numbers "explained" 77 of the 204 figures still without a source, but also 39 of them using
   numbers from an unrelated answer, so about half such matches would be chance. Within the
   sentence the same search found 10, against 1 by chance.

Rules 1 and 2 read the tools' standard formats; rule 3 is arithmetic. None interprets what a
result means, so they fit [P11](../docs/constitution.md#p11-fix-the-class-of-failure-not-the-instance).
Rule 3 also makes the agent show its inputs, which a reader can check.

### 3.4 Revision findings that say where the figure is

When a figure is still flagged, the host looks for its source before writing the finding, and names
what it finds:
- **a fact the answer did not cite:** "9999 is stated by F14: cite it";
- **a line in a result:** "9999 is in result 12: quote the line, as [R12: "..."]", with the line,
  as the shortest span of it that covers the figure and the words it shares with the figure's
  sentence, up to the quote limit (for an access log, `"POST /api/checkout HTTP/1.1" 504 UT
  response_timeout` rather than a cut in mid-line);
- **a value in another format, or a whole timestamp,** in a fact or result: the finding names it
  the same way, so the agent can cite it;
- **nothing:** today's finding.

Two rules keep the lookup from pointing at the wrong line, both from the hand check in
[§1](#1-problem):
- among lines that contain the figure, the one sharing most words with the figure's sentence is
  offered, so a `200` in a sentence about `POST /api/checkout` is matched to a checkout line;
- a figure with a unit is not looked up by its number alone, so `100%` is never matched to an
  address starting `100.`; a plural such as `500s` is looked up as `500`.

A figure of one or two digits with no unit is looked up in facts only: in results it matches too
much. This part changes only the text of a finding the agent already receives. The findings go to
the agent, so they keep its numbering; only what the reader sees changes
([§3.2](#32-what-the-reader-sees-and-where-each-note-says-it-came-from)).

### 3.5 Figures no check can source

In the simulation, 36% of the dropped figures still have no source. Most were worked out from
inputs no result holds: counts from the agent's own scripts over a log ("~9,183 requests logged
by frontend-proxy", in an itbench-31 session, `sesn_01X8qqhyZdomiNNqW9WsFH9v`), general
knowledge (exit 137, the port range), and approximations whose inputs the sentence does not state.
The choices that were weighed:

- **(a) Leave all worked-out figures flagged.** No new code; the figures keep getting lost.
- **(b) Check the common derivations in code:** read values in other formats, and recompute
  shares, ratios and spans from their inputs. Now [§3.3](#33-figures-read-whole-in-another-format-or-worked-out)'s rules 2 and 3.
- **(c) Let a figure pass when its sentence cites evidence,** and leave whether it is right to the
  light reviewer model, which is built but off ([010 §6](010-facts-and-short-answers.md#6-the-knowledge-base-and-the-light-reviewer)).
  It gives up the mechanical guarantee 010 wanted. Not chosen.
- **(d) Save the agent's own script output as numbered results,** so a count it computed can be
  quoted. It would show what the script printed, not that the script was right. Not in this design;
  step 3's count of what remains says whether it is worth one.
- **(e) A derivation marker,** in which the agent writes the working it did, such as
  `~4MiB of headroom [= F6 − F14]` or `[= 10s + 3 × 10s]`, and the host evaluates it from the
  cited facts, quotes and stated numbers. It reaches arithmetic whose inputs are not in the
  sentence, which rule 3 cannot check without guessing. It is a third kind of marker for the agent
  to learn, and whether that helps or confuses the agent cannot be measured offline. **Piloted
  before step 3's full run** ([§6](#6-how-we-will-know-it-worked)) as a check of use and form
  only: built, and kept for step 3 if the agent writes it, and writes it well enough to check. A
  pilot that small cannot show a side effect is absent, so side effects are measured in step 3,
  where the marker is the first thing taken out if they exceed their bounds.

What the host cannot check, and where it goes:
- **General knowledge** (exit 137, the port range 0–65535, the CFS period): 6 of 40 in a
  hand-labelled sample of the figures still without a source. Whether an answer may cite the
  knowledge base for it is [#94](https://github.com/BenedatLLC/k8srca/issues/94), the analogue of [#86](https://github.com/BenedatLLC/k8srca/issues/86) for the
  architecture wiki.
- **Reasoning that is not arithmetic** ("essentially 100% of checkout attempts", "so it is not a
  node-wide event"): 4 of the 40. Judging it needs a model, not a rule; reading text where code
  cannot is what decision models are for ([design 011](011-decision-models.md), on hold). Until then such a
  figure is reworded or dropped, as today.

**Decision (owner, 2027-01-01):** build (b) in this design, not after it: the count shows it
raises the figures with a source from 45% to 64%, and a second design, review and evaluation for
it would cost more than doing it now. This replaces the earlier decision of the same day to start
with (a).

### 3.6 What the agent is told

- **The derivation marker,** only if the pilot keeps it: one sentence and one example in the
  answer section.
- **The skill** (`skills/k8s-rca/SKILL.md`), in the Facts section, one rule for both markers:
  "Each result's facts are listed above it. Cite the fact that states what you claim, `[F<n>]`;
  when none does, quote the line from that result, `[R<n>: "..."]`. Never cite a result without
  a quote." With the form and one example. The agent learns two prefixes under one rule, not two
  kinds of evidence (decision (owner, 2027-01-01); the alternatives weighed are
  [§4](#4-alternatives-considered)'s 6 and 7). In the answer section, "a figure in the prose must be in a fact it
  cites" becomes "in a fact or a quote it cites, or worked out in the same sentence from figures
  that are", with one example ("513 of 517 requests (99.2%)").
- **A quote does not feed the knowledge base** (added after step 2's pilot, owner, 2027-01-02):
  after the rule, "A quote does not reach the knowledge base: a reading that `open` or a cause's
  claim turns on still needs recording with `fact`, below, even when you also quote its line."
  In the pilot without it, no session recorded a fact of its own (0 of 12), and offline, without
  the agent's facts `open`'s leading cause changes in 98 of 109 archived sessions
  ([step 2 journal](../docs/journal/2027-01-02-017-step2.md)).
- **The investigator** (`agents/k8s-investigator.system.md`) already quotes log lines exactly;
  it is asked to give the result number with each quote, so the coordinator can cite it.

That is two short passages and four sentences. 016 showed that lines about how to cite can change
how the agent collects evidence: in [plan 016's step 4](../plans/016-citation-coverage.md#step-4--the-scenario-suite-at-n3-as-a-regression-guard), its two citation paragraphs cut the sessions that recorded a fact
of their own from 8 of 9 to 3 of 9. Quotes could do the same, since a quote is easier than
recording a fact, and the knowledge base's ranking (`kb_query.py open`) reads facts, not quotes.
The plan measures that ([§6](#6-how-we-will-know-it-worked)).

### 3.7 How it keeps the constitution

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
  A source description prints the call's arguments, which the MCP servers do not redact, since
  the agent writes them. The host masks anything in them that looks like a secret before
  rendering ([§3.2](#32-what-the-reader-sees-and-where-each-note-says-it-came-from)), so that
  text the host copies into a note mechanically gets the same treatment
  [A6](../docs/constitution.md#a6-optional-services-are-off-by-default-and-text-is-redacted-before-it-leaves)
  asks for text leaving for other services: A6's reason, that an operator decides what leaves
  their network, applies to the Slack thread as well (owner, 2027-01-01). The prose the agent
  writes is still posted as written; whether every posted answer should be redacted before it is
  sent is a question for all answers, recorded on [#66](https://github.com/BenedatLLC/k8srca/issues/66). The masking here is a first piece of
  it, and #66's design can take it over.
- **Tests:** hermetic, on synthetic results and facts, as render's tests are today.

### 3.8 Data flow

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
other three options, then four that came up while writing this design.

1. **Accept a figure found in any result the session read, with no quote**
   ([#87](https://github.com/BenedatLLC/k8srca/issues/87)'s option 2). No prompt change at all. Not chosen: the reader sees no source, and
   a figure can appear in a result with another meaning (21% of dropped figures are one or two
   digits). [§3.4](#34-revision-findings-that-say-where-the-figure-is) keeps its useful part: the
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
6. **Cite results only, with no facts in answers:** `[R12]` in place of every `[F<n>]`, the host
   checking figures against the result's text and every fact code derived from it. Tested offline
   on 289 archived sessions ([journal](../docs/journal/2026-12-31-87-count.md#citing-the-result-instead-of-the-fact-2027-01-01)): the swap is mechanical (2,545 of 2,548 cited facts
   come from one result) and no figure that passes today would fail, but the check gets much
   looser and the notes lose their precision. Figures from an unrelated answer pass 21% of the
   time today and would pass 50% of the time, since a cited result is a median of 9,057
   characters; and a result yields a median of 7 facts, of which the host could pick the one the
   agent meant, alone, for only 43% of citations. Not chosen: an answer has to point at a part of
   a result, which is what a fact or a quote does. About half the facts cited in the archive also
   say what no line can be quoted for: an absence ("no probes configured"), a reading, or a
   figure code worked out.
7. **One form for both, `[R12.3]` for fact 3 of result 12** and `[R12: "..."]` for a quote. It
   gives the agent one prefix, but the host gains nothing: it already maps each `[F<n>]` to its
   result. And it adds risks `[F<n>]` does not have: `12.3` reads as a decimal to the figures
   check wherever it escapes its brackets, lists and ranges (the agent writes `[F4-F14]` today)
   get more forms, and the agent has to keep two numbers together. Today's flat ids are
   reliable: of 3,712 fact ids written in 325 archived answers, none named a fact its session did
   not have. Not chosen (owner, 2027-01-01): the `F` and `R` prefixes stay, under the one rule
   in [§3.6](#36-what-the-agent-is-told).

## 5. What it changes

- **[Design 010 §5.2](010-facts-and-short-answers.md#52-footnotes-and-the-host-checks):** the host checks gain the quote check, the figures check reads cited
  quotes, and each note ends with the source described in [§3.2](#32-what-the-reader-sees-and-where-each-note-says-it-came-from) instead of a tool name or "result
  n". **[Design 001 §7.2](001-architecture.md#72-a-turn)** and the **[glossary](../docs/glossary.md)** ("Fact marker", and a new "Quote marker") to
  match.
- **Constitution [A5](../docs/constitution.md#a5-code-states-the-facts-the-model-judges):** amended as in [§3.7](#37-how-it-keeps-the-constitution).
- **The measuring instrument:** unchanged. The checklist grader reads the rendered answer, in which
  quotes appear as notes, as fact notes do; its separate list of cited facts is left as it is.
- **Upstream:** nothing.

## 6. How we will know it worked

In outline; the plan gives each step's five fields.

1. **Offline, no cost.** Build the quote check, the three rules of
   [§3.3](#33-figures-read-whole-in-another-format-or-worked-out), the rendering and the lookup,
   with unit tests. Run the built code over the archive's flagged figures: it should find a source
   for the same 64% the simulation did ([§1](#1-problem)), within a few figures. A large gap means
   the built code differs from what this design was sized on, and stops the step until it is
   explained.
2. **Small paid checks, before the full run** (about $6 to $8 in all, with their own budget in
   the plan):
   - **The baseline's drafts graded:** the first drafts of the 2026-12-29 baseline's 45 answers,
     graded as the [retro](../docs/journal/2026-12-30-016-retro.md#the-revision-turn-measured-offline) did, so the revision turn's losses on the baseline are known
     (about $3).
   - **Pilot of the derivation marker** ([§3.5](#35-figures-no-check-can-source), choice e): three
     log-heavy scenarios (itbench-24, itbench-31, itbench-80), twice each with the marker's
     instruction and twice without (about $3 to $5). A check of use and form, not of side
     effects: at two runs per arm it cannot show that a side effect is absent. Counted: how often
     the agent writes the marker where it states a worked-out figure, and how often the host can
     check what it wrote. The marker stays for step 3 if it is used and checkable in most such
     answers; otherwise it comes out before step 3. Fact recording and revision turns are counted
     here too, and recorded, but judged in step 3; if step 3's side effects exceed their bounds,
     the marker is the first thing taken out.
3. **Live, the scenario suite at n=3** (about $17 of sessions and $3 of grading, plus about $3 to
   grade the new drafts), against the 2026-12-29 baseline:
   - **Target, what the reader gets:** the revision turn loses fewer cause items and diagnoses
     than on the baseline, measured by grading each first draft and its final answer; at most half
     the baseline's cause items lost.
   - **Target, figures:** of the flagged figures that a fact, a quote or a rule of §3.3 can source,
     at least 80% are kept; across all flagged figures, the share dropped falls from 84% to at most
     45% (if every sourceable figure were kept it would be 32%).
   - **Guard:** no scenario regresses under the usual rule.
   - **What remains:** count the flagged figures that still have no source and label a sample, to
     decide on choice (d) in [§3.5](#35-figures-no-check-can-source).
   - **Side effects:** sessions that record a fact of their own (19 of 45 in the baseline), answer
     length, tool calls and cost per session stay within the baseline's spread; the plan fixes the
     bounds before the step.
   - **Stop:** a side effect outside its bound, as in [plan 016's step 4](../plans/016-citation-coverage.md#step-4--the-scenario-suite-at-n3-as-a-regression-guard), stops the step for the owner's
     decision before anything else changes.

## 7. Open questions

- [x] **[A5](../docs/constitution.md#a5-code-states-the-facts-the-model-judges)'s amendment:** both developers agreed to change A5, and the owner
  confirmed the wording proposed in [§3.7](#37-how-it-keeps-the-constitution) (owner, 2027-01-01).
- [x] **The quote limits:** 4 to 200 characters, on the measurement in
  [§3.1](#31-a-quote-marker) (owner, 2027-01-01).
- [x] **Figures the agent works out:** checked in this design, as [§3.3](#33-figures-read-whole-in-another-format-or-worked-out)'s rules 2 and 3
  (owner, 2027-01-01; [§3.5](#35-figures-no-check-can-source)).
- [ ] **Follow-up turns:** the orchestrator checks every turn's answer; a quote on a follow-up names
  a result from an earlier turn. Results are numbered across turns, so it should work as facts do;
  the plan's e2e check confirms it. Author.

---

## Appendix: answers to the adversarial review

The adversarial review is [#93](https://github.com/BenedatLLC/k8srca/issues/93), by a fresh Codex
session that read the evidence before the design. The owner's answers (2027-01-01):

1. **Source descriptions create an unredacted outbound path.** First rejected, then taken in
   part after the second design review (see [Changes since the review](#changes-since-the-review),
   item 5): the host masks anything in an argument that looks like a secret before it prints the
   note ([§3.2](#32-what-the-reader-sees-and-where-each-note-says-it-came-from),
   [§3.7](#37-how-it-keeps-the-constitution)). A fixed list of safe fields stays rejected: 21% of
   archived calls carry free text (a search pattern or a Prometheus query), and those are the
   calls a reader cannot rerun without it. Whether every posted answer should be redacted is
   recorded on [#66](https://github.com/BenedatLLC/k8srca/issues/66).
2. **The success target is above the lookup's ceiling.** Taken. The ceiling was measured on the
   baseline itself, and §3.3's rules raised it: 42 of the baseline's 68 dropped figures now have a
   source, so the target is set against what can be sourced (80% of it kept), with the overall
   drop share at most 45% ([§6](#6-how-we-will-know-it-worked)).
3. **A source found is not a source that supports the claim.** Taken. Thirty offered quotes were
   labelled by hand against their sentences: 27 backed them, and two rules now exclude the other
   three ([§3.4](#34-revision-findings-that-say-where-the-figure-is)). The primary target is now
   cause items and diagnoses kept through the revision turn, with the figures secondary.
4. **The design leaves a large measured class for later.** Taken, in larger form than the review
   asked: the owner chose to check the common derivations in this design
   ([§3.3](#33-figures-read-whole-in-another-format-or-worked-out), [§3.5](#35-figures-no-check-can-source)).
   What still has no source is counted in step 3.

### Changes since the review

Made after the answers above, on the owner's decisions of 2027-01-01. Each bears on a point of the review as noted.

1. **Quote limit 4 to 200 characters, from a measurement** (point 3), commit `44e2175`,
   corrected after the second review. The 160-character limit had none behind it: on the 152
   quotes the lookup would offer, result lines are typically about 320 characters, and the
   shortest span covering the figure and the words it shares with its sentence fits 200
   characters for 148 of 152 and 160 characters for 114. The lookup now offers that span
   ([§3.1](#31-a-quote-marker), [§3.4](#34-revision-findings-that-say-where-the-figure-is)).
2. **Rule 3 widened, and a derivation marker piloted** (point 4), commit `08ec557`. Sums,
   differences and products worked out within a figure's sentence now pass, as shares, ratios
   and spans did. Inferring arithmetic across the whole answer was tested and rejected: it
   matched 77 of the figures still without a source, and 39 using numbers from an unrelated
   answer. For arithmetic beyond the sentence, a derivation marker (`[= F6 − F14]`) is built but
   kept only if a pilot before step 3 shows the agent uses it without 016's side effects
   ([§3.3](#33-figures-read-whole-in-another-format-or-worked-out), [§3.5](#35-figures-no-check-can-source), [§6](#6-how-we-will-know-it-worked)).
3. **Where the rest of the class goes** (point 4), commit `08ec557`. General knowledge (exit 137,
   the port range) goes to [#94](https://github.com/BenedatLLC/k8srca/issues/94), citing the knowledge base; reasoning that is not
   arithmetic, to design 011's decision models ([§3.5](#35-figures-no-check-can-source)).
4. **One rule for both markers** (what a reviewer checks in §3.6), commit `654a5aa`. The skill
   says: cite the fact that states a claim, and when none does, quote the line from the result it
   came from. Citing results alone, with no facts, was tested offline and rejected: figures from an
   unrelated answer would pass 50% of the time instead of 21%, and the host would pick the fact
   the agent meant for only 43% of citations ([§3.6](#36-what-the-agent-is-told), [§4](#4-alternatives-considered) alternatives 6 and 7).

5. **Secret-looking values masked in the arguments a note prints** (point 1), after the
   [second design review](https://github.com/BenedatLLC/k8srca/pull/92#pullrequestreview-6586208472). The host masks credential-named keys and labels, authorization values
   and long base64 or hex runs before rendering, with a hermetic test
   ([§3.2](#32-what-the-reader-sees-and-where-each-note-says-it-came-from), [§3.7](#37-how-it-keeps-the-constitution)).
   The same review's other changes: the quote-length figures above recomputed with the selector
   §3.4 specifies, the derivation-marker pilot narrowed to a check of use and form with side
   effects judged in step 3 ([§3.5](#35-figures-no-check-can-source), [§6](#6-how-we-will-know-it-worked)), and three figures given a reproducible source.
6. **After the [final design review](https://github.com/BenedatLLC/k8srca/pull/92#pullrequestreview-6586443578):** a quote marker ends at the first `"]`, so a
   quote keeps its own double quotes with no escaping (88 of 152 offered quotes contain one; none
   contains `"]`) ([§3.1](#31-a-quote-marker)); and the measurement's paid checks, grading the
   baseline's drafts and the derivation-marker pilot, are their own step, so the live suite is now
   step 3 ([§6](#6-how-we-will-know-it-worked)).
