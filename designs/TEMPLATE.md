---
id: "NNN"
title: <Title>
type: change
status: draft
measured: false
owner: unassigned
issue: <N>
plan: plans/NNN-name.md
built: []
not_built:
  - <what is planned, in a few words each>
waits_on: []
replaces: []
related: ["001"]
last_updated: YYYY-MM-DD
---

# NNN — Title

<A paragraph for someone new to the project: the problem this addresses, and what to know before
reading. Link the [glossary](../docs/glossary.md) for project terms.>

## 1. Problem

What is wrong or missing, with the evidence: a measurement, a scenario, an incident, a ticket.
Say how often it happens and what it costs, counted across the run archive and the scenario
suite, not shown by one answer or one thread
([process.md](../docs/process.md#before-a-design-size-the-problem-and-the-fix)). Say where the
problem was first seen, and how the count was made.

## 2. Goal

What will be true when this is done, stated so someone could check it. Also what is out of
scope.

## 3. Approach

How it works. Cover what is relevant:
- which cases each part serves: the class of failure, not only the one that prompted it; a part
  that serves only that one says so;
- whether it codes in advance what the agent could work out from what the tools return, and
  what that costs on failures nobody has recorded;
- what else it could disturb (a prompt line aimed at one behaviour can change others), and how
  the plan measures that;
- components and data flow, with a diagram;
- what the agent sees or does differently;
- configuration, and its default;
- how it keeps the [constitution](../docs/constitution.md): credentials, read-only, what data
  leaves, tests.

## 4. Alternatives considered

Each alternative and why it was not chosen.

## 5. What it changes

- Other designs and reference documents it replaces or changes, by section.
- The measuring instrument, if at all (it should not change mid-design;
  [constitution P3](../docs/constitution.md#p3-the-measuring-instrument-is-frozen-for-the-length-of-a-design)).
- Upstream requests (k8stools issues).

## 6. How we will know it worked

The measurement in outline: which scenarios or evaluations, what result would count as success,
and what would make us stop. The plan states each step's version of this in full.

## 7. Open questions

- [ ] Question, and who decides it.

---

## Appendix: history and results

Only what a later reader needs: an approach abandoned and why, or a result other documents cite.
Run-by-run logs go in [docs/journal/](../docs/journal/).
