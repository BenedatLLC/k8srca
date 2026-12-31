# The current baseline

What the agent scores on the targeted scenario suite (`tests/scenarios/`), as
recorded in `tests/scenarios/baseline.json`. Update this page when a new
baseline is taken.

**Taken:** 2026-12-29, commit `80ff823`: `main` after design 016 merged
(#88). The previous baseline, of 2026-11-01 (commit `601e70d`), had gone
stale: `main` itself regressed against it on itbench-80 and
jvm-oom-with-metrics (design 016's step 4, `docs/journal/2026-12-28-016-step4.md`).

**How:** sandbox image `80ff823b1da9`, k8stools 4.8.0, the working tree's
`k8s-rca` skill. n=3 for all 15 scenarios; the previous baseline ran
itbench-31 and itbench-80 five times each, so their spread is measured less
precisely here. Each answer was graded on its `checklist.yaml` (010 §7)
during the run; the figures below are those gradings. A separate three-way
grading of the same answers (`scenario checklist --grades 3`) agreed on
598 of 606 answer items (98.7%, 1,818 gradings); the 8 split items are each
on one answer, at most two in one scenario (itbench-80).

| scenario | n | diagnosis | checklist (mean) | cause | ruled out | traps | gaps | next | tool calls | $/run |
|---|---|---|---|---|---|---|---|---|---|---|
| pvc-pending-no-storageclass | 3 | 3/3 | 10.0/10 | 9/9 | 3/3 | 9/9 | 6/6 | 3/3 | 5–8 | 0.10 |
| liveness-probe-wrong-port | 3 | 3/3 | 8.7/9 | 11/12 | 3/3 | 6/6 | 3/3 | 3/3 | 14–26 | 0.27 |
| nothing-is-wrong | 3 | 3/3 | 8.0/8 | 6/6 | 3/3 | 9/9 | 3/3 | 3/3 | 16–24 | 0.35 |
| deploy-regression | 3 | 3/3 | 14.0/14 | 12/12 | 6/6 | 15/15 | 6/6 | 3/3 | 16–30 | 0.36 |
| jvm-oom-on-startup | 3 | 3/3 | 12.0/14 | 6/9 | 9/9 | 15/18 | 3/3 | 3/3 | 16–21 | 0.31 |
| jvm-oom-with-metrics | 3 | 3/3 | 12.0/14 | 10/12 | 8/9 | 12/15 | 3/3 | 3/3 | 11–15 | 0.22 |
| image-pull-typo | 3 | 3/3 | 9.0/9 | 9/9 | 3/3 | 9/9 | 3/3 | 3/3 | 5–6 | 0.09 |
| itbench-33-invalid-node-selector | 3 | 3/3 | 11.3/12 | 9/9 | 9/9 | 9/9 | 5/6 | 2/3 | 10–17 | 0.21 |
| downstream-latency | 3 | 3/3 | 10.0/11 | 9/9 | 0/3 | 12/12 | 6/6 | 3/3 | 38–60 | 0.56 |
| itbench-105-invalid-command | 3 | 3/3 | 17.7/20 | 12/18 | 8/9 | 24/24 | 6/6 | 3/3 | 16–23 | 0.23 |
| itbench-24-kafka-port-change | 3 | 3/3 | 14.0/16 | 12/15 | 6/9 | 15/15 | 6/6 | 3/3 | 20–27 | 0.48 |
| checkout-gc-pressure | 3 | 3/3 | 12.3/13 | 10/12 | 3/3 | 15/15 | 6/6 | 3/3 | 44–62 | 0.68 |
| itbench-31-network-policy-decoy | 3 | 3/3 | 13.3/14 | 7/9 | 6/6 | 15/15 | 9/9 | 3/3 | 18–29 | 0.43 |
| itbench-102-memory-quota | 3 | 3/3 | 15.0/17 | 12/12 | 3/9 | 18/18 | 9/9 | 3/3 | 17–30 | 0.32 |
| itbench-80-kafka-two-brokers | 3 | 0/3 | 13.7/21 | 11/21 | 6/12 | 13/15 | 9/9 | 2/6 | 37–63 | 0.89 |
| **total** | **45** | **42/45** | **90% of items** | | | | | | | **$16.54** |

**Reading it:**
- **diagnosis** is the scenario's gate: runs that met every checklist item
  marked `diagnosis: true`.
- **checklist** is the mean number of items met per run, out of the
  checklist's size.
- **The group columns** sum the items met over all runs. For example, 3 runs
  × 3 ruled-out items = 9.
- **At n=3, one item missed in one run** moves a scenario's mean by 0.3. A
  difference of that size from the previous baseline is noise.

**Where it is weakest:**
- **itbench-80** meets the diagnosis in none of 3 runs (1 of 5 before) and
  65% of its items; its next steps in 2 of 6: the two-brokers miss (#14).
- **Ruling things out:** downstream-latency 0/3, itbench-102 3/9,
  itbench-80 6/12, itbench-24 6/9.
- **Onset dating:** both JVM scenarios' `no-onset-date` item is missed or
  split, and jvm-oom-on-startup meets 6 of 9 cause items.
- **Agent-recorded facts:** the revision turn drops a figure no cited fact
  states (#87); itbench-24's `kafka:9999` survives only when the agent
  records it as a fact of its own.

To compare a new run against this baseline: `uv run k8srca scenario compare F`.
