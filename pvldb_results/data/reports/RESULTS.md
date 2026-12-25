# InvariantGuard research extension — results tables

Generated 2026-12-18 00:38 UTC by `scripts/build_research_report.py`.
Interpretation: `RESEARCH_REPORT.md`.  Raw rows: `results/extensions/raw/`.

Code commit: `unknown`

## Workload `stackexchange-dba` (source: stackexchange, 320 statements)

### E1 correctness (vs. exact oracle)

| ablation | statements | certified_bounds | certified_underestimations | per_relation_underestimations | lower_bound_overestimations | inconsistent_or_invalid_certificates | decisions | incorrect_static_safe | incorrect_static_violation |
|---|---|---|---|---|---|---|---|---|---|
| original | 320 | 320 | 0 | 0 | 0 | 0 | 6600 | 0 | 0 |
| fixed | 320 | 320 | 0 | 0 | 0 | 0 | 6600 | 0 | 0 |
| fixed+atoms | 320 | 320 | 0 | 0 | 0 | 0 | 6600 | 0 | 0 |
| fixed+r6 | 320 | 320 | 0 | 0 | 0 | 0 | 6600 | 0 | 0 |
| fixed+r7 | 320 | 320 | 0 | 0 | 0 | 0 | 6600 | 0 | 0 |
| fixed+r8 | 320 | 320 | 0 | 0 | 0 | 0 | 6600 | 0 | 0 |
| fixed+interval | 320 | 320 | 0 | 0 | 0 | 0 | 6600 | 0 | 0 |
| all | 320 | 320 | 0 | 0 | 0 | 0 | 6600 | 0 | 0 |
| all-minus-atoms | 320 | 320 | 0 | 0 | 0 | 0 | 6600 | 0 | 0 |
| all-minus-r6 | 320 | 320 | 0 | 0 | 0 | 0 | 6600 | 0 | 0 |
| all-minus-r7 | 320 | 320 | 0 | 0 | 0 | 0 | 6600 | 0 | 0 |
| all-minus-r8 | 320 | 320 | 0 | 0 | 0 | 0 | 6600 | 0 | 0 |
| all-minus-interval | 320 | 320 | 0 | 0 | 0 | 0 | 6600 | 0 | 0 |


### E2 precision (certified U / true A, A > 0) and E3 coverage — E8 ablation

| ablation | certified_underestimations | incorrect_static_safe | median_U_over_A | p95_U_over_A | worst_U_over_A | static_safe | static_violation | shadow |
|---|---|---|---|---|---|---|---|---|
| original | 0 | 0 | 1.07e+03 | 2.61e+04 | 4.56e+05 | 0.00606 | 0 | 0.994 |
| fixed | 0 | 0 | 8e+03 | 3.37e+05 | 1.18e+06 | 0.0182 | 0 | 0.982 |
| fixed+atoms | 0 | 0 | 5.51e+03 | 3.37e+05 | 1.18e+06 | 0.0395 | 0 | 0.96 |
| fixed+r6 | 0 | 0 | 7.13e+03 | 3.37e+05 | 1.18e+06 | 0.0456 | 0 | 0.954 |
| fixed+r7 | 0 | 0 | 8e+03 | 3.37e+05 | 1.18e+06 | 0.0182 | 0 | 0.982 |
| fixed+r8 | 0 | 0 | 1.23e+03 | 2.61e+04 | 4.56e+05 | 0.315 | 0 | 0.685 |
| fixed+interval | 0 | 0 | 7.57e+03 | 3.37e+05 | 1.18e+06 | 0.0182 | 0.00606 | 0.976 |
| all | 0 | 0 | 534 | 1.29e+04 | 4.81e+04 | 0.343 | 0.00606 | 0.651 |
| all-minus-atoms | 0 | 0 | 723 | 1.67e+04 | 4.81e+04 | 0.343 | 0.00606 | 0.651 |
| all-minus-r6 | 0 | 0 | 534 | 1.53e+04 | 5.07e+04 | 0.343 | 0.00606 | 0.651 |
| all-minus-r7 | 0 | 0 | 534 | 1.29e+04 | 4.81e+04 | 0.343 | 0.00606 | 0.651 |
| all-minus-r8 | 0 | 0 | 4.98e+03 | 3.37e+05 | 1.18e+06 | 0.0456 | 0.00606 | 0.948 |
| all-minus-interval | 0 | 0 | 534 | 1.29e+04 | 4.81e+04 | 0.343 | 0 | 0.657 |


E2 detail:

| ablation | n | median | mean | p90 | p95 | worst | exact_fraction | zero_truth_n | zero_truth_U0 |
|---|---|---|---|---|---|---|---|---|---|
| original | 244 | 1.07e+03 | 9.73e+03 | 1.74e+04 | 2.61e+04 | 4.56e+05 | 0 | 76 | 0 |
| fixed | 244 | 8e+03 | 6.59e+04 | 2.54e+05 | 3.37e+05 | 1.18e+06 | 0 | 76 | 0 |
| fixed+atoms | 244 | 5.51e+03 | 6.42e+04 | 2.54e+05 | 3.37e+05 | 1.18e+06 | 0.0205 | 76 | 0 |
| fixed+r6 | 244 | 7.13e+03 | 6.02e+04 | 2.09e+05 | 3.37e+05 | 1.18e+06 | 0.0205 | 76 | 0 |
| fixed+r7 | 244 | 8e+03 | 6.59e+04 | 2.54e+05 | 3.37e+05 | 1.18e+06 | 0 | 76 | 0 |
| fixed+r8 | 244 | 1.23e+03 | 1e+04 | 1.77e+04 | 2.61e+04 | 4.56e+05 | 0 | 76 | 0 |
| fixed+interval | 244 | 7.57e+03 | 6.15e+04 | 2.09e+05 | 3.37e+05 | 1.18e+06 | 0 | 76 | 0 |
| all | 244 | 534 | 2.32e+03 | 4.5e+03 | 1.29e+04 | 4.81e+04 | 0.0205 | 76 | 0 |
| all-minus-atoms | 244 | 723 | 4.17e+03 | 1.27e+04 | 1.67e+04 | 4.81e+04 | 0.0205 | 76 | 0 |
| all-minus-r6 | 244 | 534 | 2.49e+03 | 4.5e+03 | 1.53e+04 | 5.07e+04 | 0.0205 | 76 | 0 |
| all-minus-r7 | 244 | 534 | 2.32e+03 | 4.5e+03 | 1.29e+04 | 4.81e+04 | 0.0205 | 76 | 0 |
| all-minus-r8 | 244 | 4.98e+03 | 5.97e+04 | 2.09e+05 | 3.37e+05 | 1.18e+06 | 0.0205 | 76 | 0 |
| all-minus-interval | 244 | 534 | 2.32e+03 | 4.5e+03 | 1.29e+04 | 4.81e+04 | 0.0205 | 76 | 0 |


### E3 statement level (the table above is check level)

Check-level coverage counts (statement, relation, K) checks.  Statement level: for each K the invariants are "at most K rows changed" on the listed relations; the statement is executed statically if every check is certified satisfied, blocked if any is certified violated, otherwise sent to shadow.  Percent of statements:

| ablation | invariants on | K | execute_% | block_% | shadow_% |
|---|---|---|---|---|---|
| original | all-relations | 0 | 0 | 0 | 100 |
| original | all-relations | 1 | 0 | 0 | 100 |
| original | all-relations | 10 | 0 | 0 | 100 |
| original | all-relations | 100 | 6.2 | 0 | 93.8 |
| original | all-relations | 1000 | 6.2 | 0 | 93.8 |
| original | target-only | 0 | 0 | 0 | 100 |
| original | target-only | 1 | 0 | 0 | 100 |
| original | target-only | 10 | 0 | 0 | 100 |
| original | target-only | 100 | 6.2 | 0 | 93.8 |
| original | target-only | 1000 | 6.2 | 0 | 93.8 |
| fixed | all-relations | 0 | 0 | 0 | 100 |
| fixed | all-relations | 1 | 0 | 0 | 100 |
| fixed | all-relations | 10 | 0 | 0 | 100 |
| fixed | all-relations | 100 | 6.2 | 0 | 93.8 |
| fixed | all-relations | 1000 | 6.2 | 0 | 93.8 |
| fixed | target-only | 0 | 0 | 0 | 100 |
| fixed | target-only | 1 | 6.2 | 0 | 93.8 |
| fixed | target-only | 10 | 6.2 | 0 | 93.8 |
| fixed | target-only | 100 | 12.5 | 0 | 87.5 |
| fixed | target-only | 1000 | 12.5 | 0 | 87.5 |
| fixed+r8 | all-relations | 0 | 0 | 0 | 100 |
| fixed+r8 | all-relations | 1 | 0 | 0 | 100 |
| fixed+r8 | all-relations | 10 | 0 | 0 | 100 |
| fixed+r8 | all-relations | 100 | 6.2 | 0 | 93.8 |
| fixed+r8 | all-relations | 1000 | 6.2 | 0 | 93.8 |
| fixed+r8 | target-only | 0 | 0 | 0 | 100 |
| fixed+r8 | target-only | 1 | 6.2 | 0 | 93.8 |
| fixed+r8 | target-only | 10 | 6.2 | 0 | 93.8 |
| fixed+r8 | target-only | 100 | 29.4 | 0 | 70.6 |
| fixed+r8 | target-only | 1000 | 31.2 | 0 | 68.8 |
| all-minus-r8 | all-relations | 0 | 0 | 3.1 | 96.9 |
| all-minus-r8 | all-relations | 1 | 0 | 3.1 | 96.9 |
| all-minus-r8 | all-relations | 10 | 11.2 | 3.1 | 85.6 |
| all-minus-r8 | all-relations | 100 | 27.8 | 3.1 | 69.1 |
| all-minus-r8 | all-relations | 1000 | 30 | 0 | 70 |
| all-minus-r8 | target-only | 0 | 0 | 3.1 | 96.9 |
| all-minus-r8 | target-only | 1 | 6.2 | 3.1 | 90.6 |
| all-minus-r8 | target-only | 10 | 17.5 | 3.1 | 79.4 |
| all-minus-r8 | target-only | 100 | 34.1 | 3.1 | 62.8 |
| all-minus-r8 | target-only | 1000 | 36.2 | 0 | 63.7 |
| all | all-relations | 0 | 0 | 3.1 | 96.9 |
| all | all-relations | 1 | 0 | 3.1 | 96.9 |
| all | all-relations | 10 | 11.2 | 3.1 | 85.6 |
| all | all-relations | 100 | 27.8 | 3.1 | 69.1 |
| all | all-relations | 1000 | 30 | 0 | 70 |
| all | target-only | 0 | 0 | 3.1 | 96.9 |
| all | target-only | 1 | 6.2 | 3.1 | 90.6 |
| all | target-only | 10 | 17.5 | 3.1 | 79.4 |
| all | target-only | 100 | 50.9 | 3.1 | 45.9 |
| all | target-only | 1000 | 55 | 0 | 45 |


Per statement family (median U/A; hard cases are not hidden):

| family | original | all | all_worst |
|---|---|---|---|
| badge-name | 1.44e+03 | 1 | 4.3 |
| comment-pred | 4.38e+03 | 117 | 663 |
| post-and | 346 | 207 | 1.92e+03 |
| post-by-key-answer | 342 | 698 | 2.44e+03 |
| post-by-key-question | 178 | 363 | 698 |
| post-by-owner | 5.38e+03 | 1.35e+03 | 4.58e+03 |
| post-in | 115 | 235 | 438 |
| post-or | 5.58e+03 | 1.43e+03 | 3.17e+03 |
| post-or-overlap | 9.11e+03 | 2.94e+03 | 1.07e+04 |
| post-range-date | 683 | 677 | 2.2e+03 |
| post-update | 429 | 5.4 | 101 |
| user-by-key | 534 | 534 | 1.07e+03 |
| user-pred | 2.42e+04 | 1.55e+04 | 4.81e+04 |
| vote-and | 2.02e+03 | 86 | 86 |
| vote-not | 3.04e+05 | 28.7 | 43 |


### E4 latency (ms)

| ablation | certificate_median | certificate_p95 | certificate_p99 | watermark_check_median | static_per_statement_median | static_per_statement_p95 | static_per_statement_p99 |
|---|---|---|---|---|---|---|---|
| original | 0.14 | 0.385 | 0.454 | 0 | 1.14 | 6.55 | 10.5 |
| fixed | 0.191 | 0.541 | 0.898 | 1.06 | 6.44 | 18 | 21.1 |
| fixed+atoms | 0.171 | 0.46 | 0.649 | 1.1 | 6.14 | 18.4 | 22.9 |
| fixed+r6 | 0.211 | 0.575 | 0.773 | 1.11 | 7 | 20.3 | 24.3 |
| fixed+r7 | 0.219 | 0.586 | 0.803 | 1.23 | 7.41 | 22.3 | 28.4 |
| fixed+r8 | 0.247 | 0.527 | 0.608 | 1.29 | 8.93 | 20.6 | 25.2 |
| fixed+interval | 0.204 | 0.465 | 0.665 | 1.35 | 7.6 | 18.5 | 23.1 |
| all | 0.302 | 0.688 | 0.947 | 1.37 | 9.41 | 23.9 | 32.7 |
| all-minus-atoms | 0.303 | 0.723 | 1.02 | 1.38 | 9.46 | 25.9 | 34.4 |
| all-minus-r6 | 0.285 | 0.72 | 0.883 | 1.42 | 9.55 | 25.5 | 31.1 |
| all-minus-r7 | 0.27 | 0.581 | 0.859 | 1.4 | 9.82 | 22.5 | 27.8 |
| all-minus-r8 | 0.246 | 0.619 | 0.847 | 1.47 | 7.85 | 24.7 | 30.1 |
| all-minus-interval | 0.295 | 0.737 | 1.01 | 1.4 | 9.66 | 27.6 | 32.1 |

Snapshot creation (s): {"stackexchange-dba": {"extended": 24.4646, "original": 12.2114, "extended_breakdown": {"row_counts": 1.5878519000252709, "catalog": 0.03551720001269132, "frequencies": 14.094765899935737, "histograms": 5.1188967999769375, "joint_frequencies": 0.002065700013190508, "foreign_keys": 0.7611545999534428, "residual_certificates": 3.820005804300308e-05, "self_closure_certificates": 2.8381216999841854, "total": 24.456425499985926}}}

Shadow execution (ms, original ShadowExecutor, sample): median 93.50999999999999, p95 231.5594999999999, p99 289.1589, n=30

Oracle execute-and-rollback (ms): median 434.705

### E5 memory / storage

```json
{
 "database_bytes": 2200482275,
 "extended_snapshot_pickled_bytes": 145965,
 "original_snapshot_pickled_bytes": 7471,
 "python_rss_delta_during_snapshot_bytes": -282624,
 "python_peak_rss_bytes": 129994752,
 "postgres_container_memory_before": 137573171,
 "postgres_container_memory_after": 137678028
}
```

## Workload `synthetic-100000` (source: synthetic, 400 statements)

### E1 correctness (vs. exact oracle)

| ablation | statements | certified_bounds | certified_underestimations | per_relation_underestimations | lower_bound_overestimations | inconsistent_or_invalid_certificates | decisions | incorrect_static_safe | incorrect_static_violation |
|---|---|---|---|---|---|---|---|---|---|
| original | 400 | 400 | 41 | 0 | 0 | 0 | 3775 | 7 | 0 |
| fixed | 400 | 400 | 0 | 0 | 0 | 0 | 3775 | 0 | 0 |
| fixed+atoms | 400 | 400 | 0 | 0 | 0 | 0 | 3775 | 0 | 0 |
| fixed+r6 | 400 | 400 | 0 | 0 | 0 | 0 | 3775 | 0 | 0 |
| fixed+r7 | 400 | 400 | 0 | 0 | 0 | 0 | 3775 | 0 | 0 |
| fixed+r8 | 400 | 400 | 0 | 0 | 0 | 0 | 3775 | 0 | 0 |
| fixed+interval | 400 | 400 | 0 | 0 | 0 | 0 | 3775 | 0 | 0 |
| all | 400 | 400 | 0 | 0 | 0 | 0 | 3775 | 0 | 0 |
| all-minus-atoms | 400 | 400 | 0 | 0 | 0 | 0 | 3775 | 0 | 0 |
| all-minus-r6 | 400 | 400 | 0 | 0 | 0 | 0 | 3775 | 0 | 0 |
| all-minus-r7 | 400 | 400 | 0 | 0 | 0 | 0 | 3775 | 0 | 0 |
| all-minus-r8 | 400 | 400 | 0 | 0 | 0 | 0 | 3775 | 0 | 0 |
| all-minus-interval | 400 | 400 | 0 | 0 | 0 | 0 | 3775 | 0 | 0 |


### E2 precision (certified U / true A, A > 0) and E3 coverage — E8 ablation

| ablation | certified_underestimations | incorrect_static_safe | median_U_over_A | p95_U_over_A | worst_U_over_A | static_safe | static_violation | shadow |
|---|---|---|---|---|---|---|---|---|
| original | 41 | 7 | 3 | 1.6e+03 | 1e+05 | 0.0575 | 0 | 0.943 |
| fixed | 0 | 0 | 3.28 | 5e+03 | 1e+05 | 0.0718 | 0 | 0.928 |
| fixed+atoms | 0 | 0 | 2 | 5e+03 | 1e+05 | 0.144 | 0 | 0.856 |
| fixed+r6 | 0 | 0 | 3 | 4.81e+03 | 1e+05 | 0.158 | 0 | 0.842 |
| fixed+r7 | 0 | 0 | 3.28 | 5e+03 | 1e+05 | 0.0718 | 0 | 0.928 |
| fixed+r8 | 0 | 0 | 3.28 | 1.6e+03 | 1e+05 | 0.271 | 0 | 0.729 |
| fixed+interval | 0 | 0 | 3 | 5e+03 | 1e+05 | 0.0718 | 0.21 | 0.719 |
| all | 0 | 0 | 1.21 | 1.6e+03 | 2.4e+04 | 0.363 | 0.289 | 0.348 |
| all-minus-atoms | 0 | 0 | 2.33 | 1.6e+03 | 1e+05 | 0.358 | 0.273 | 0.368 |
| all-minus-r6 | 0 | 0 | 1.72 | 1.6e+03 | 4.01e+04 | 0.346 | 0.279 | 0.375 |
| all-minus-r7 | 0 | 0 | 1.22 | 1.6e+03 | 2.4e+04 | 0.363 | 0.289 | 0.348 |
| all-minus-r8 | 0 | 0 | 1.21 | 3.42e+03 | 3e+04 | 0.163 | 0.251 | 0.586 |
| all-minus-interval | 0 | 0 | 1.29 | 1.6e+03 | 2.4e+04 | 0.363 | 0 | 0.637 |


E2 detail:

| ablation | n | median | mean | p90 | p95 | worst | exact_fraction | zero_truth_n | zero_truth_U0 |
|---|---|---|---|---|---|---|---|---|---|
| original | 330 | 3 | 1.09e+03 | 1.25e+03 | 1.6e+03 | 1e+05 | 0.148 | 70 | 0 |
| fixed | 330 | 3.28 | 1.39e+03 | 2e+03 | 5e+03 | 1e+05 | 0.167 | 70 | 0 |
| fixed+atoms | 330 | 2 | 1.04e+03 | 1.33e+03 | 5e+03 | 1e+05 | 0.221 | 70 | 50 |
| fixed+r6 | 330 | 3 | 899 | 1.33e+03 | 4.81e+03 | 1e+05 | 0.2 | 70 | 59 |
| fixed+r7 | 330 | 3.28 | 1.39e+03 | 2e+03 | 5e+03 | 1e+05 | 0.167 | 70 | 0 |
| fixed+r8 | 330 | 3.28 | 1.09e+03 | 1.25e+03 | 1.6e+03 | 1e+05 | 0.167 | 70 | 0 |
| fixed+interval | 330 | 3 | 1.38e+03 | 2e+03 | 5e+03 | 1e+05 | 0.206 | 70 | 0 |
| all | 330 | 1.21 | 331 | 801 | 1.6e+03 | 2.4e+04 | 0.288 | 70 | 61 |
| all-minus-atoms | 330 | 2.33 | 636 | 846 | 1.6e+03 | 1e+05 | 0.233 | 70 | 59 |
| all-minus-r6 | 330 | 1.72 | 448 | 801 | 1.6e+03 | 4.01e+04 | 0.288 | 70 | 51 |
| all-minus-r7 | 330 | 1.22 | 331 | 801 | 1.6e+03 | 2.4e+04 | 0.288 | 70 | 61 |
| all-minus-r8 | 330 | 1.21 | 595 | 1.25e+03 | 3.42e+03 | 3e+04 | 0.288 | 70 | 61 |
| all-minus-interval | 330 | 1.29 | 331 | 801 | 1.6e+03 | 2.4e+04 | 0.255 | 70 | 61 |


### E3 statement level (the table above is check level)

Check-level coverage counts (statement, relation, K) checks.  Statement level: for each K the invariants are "at most K rows changed" on the listed relations; the statement is executed statically if every check is certified satisfied, blocked if any is certified violated, otherwise sent to shadow.  Percent of statements:

| ablation | invariants on | K | execute_% | block_% | shadow_% |
|---|---|---|---|---|---|
| original | all-relations | 0 | 0 | 0 | 100 |
| original | all-relations | 1 | 5.8 | 0 | 94.2 |
| original | all-relations | 10 | 5.8 | 0 | 94.2 |
| original | all-relations | 100 | 5.8 | 0 | 94.2 |
| original | all-relations | 1000 | 5.8 | 0 | 94.2 |
| original | target-only | 0 | 0 | 0 | 100 |
| original | target-only | 1 | 6.5 | 0 | 93.5 |
| original | target-only | 10 | 14.5 | 0 | 85.5 |
| original | target-only | 100 | 14.5 | 0 | 85.5 |
| original | target-only | 1000 | 18.8 | 0 | 81.2 |
| fixed | all-relations | 0 | 0 | 0 | 100 |
| fixed | all-relations | 1 | 1.2 | 0 | 98.8 |
| fixed | all-relations | 10 | 1.2 | 0 | 98.8 |
| fixed | all-relations | 100 | 1.2 | 0 | 98.8 |
| fixed | all-relations | 1000 | 1.2 | 0 | 98.8 |
| fixed | target-only | 0 | 0 | 0 | 100 |
| fixed | target-only | 1 | 6.5 | 0 | 93.5 |
| fixed | target-only | 10 | 14.5 | 0 | 85.5 |
| fixed | target-only | 100 | 19 | 0 | 81 |
| fixed | target-only | 1000 | 27.8 | 0 | 72.2 |
| fixed+r8 | all-relations | 0 | 0 | 0 | 100 |
| fixed+r8 | all-relations | 1 | 2 | 0 | 98 |
| fixed+r8 | all-relations | 10 | 5.5 | 0 | 94.5 |
| fixed+r8 | all-relations | 100 | 14.5 | 0 | 85.5 |
| fixed+r8 | all-relations | 1000 | 23.2 | 0 | 76.8 |
| fixed+r8 | target-only | 0 | 0 | 0 | 100 |
| fixed+r8 | target-only | 1 | 6.5 | 0 | 93.5 |
| fixed+r8 | target-only | 10 | 14.5 | 0 | 85.5 |
| fixed+r8 | target-only | 100 | 23.5 | 0 | 76.5 |
| fixed+r8 | target-only | 1000 | 32.2 | 0 | 67.8 |
| all-minus-r8 | all-relations | 0 | 15.2 | 57 | 27.8 |
| all-minus-r8 | all-relations | 1 | 17.5 | 54.8 | 27.8 |
| all-minus-r8 | all-relations | 10 | 17.5 | 46.8 | 35.8 |
| all-minus-r8 | all-relations | 100 | 17.5 | 42.2 | 40.2 |
| all-minus-r8 | all-relations | 1000 | 18.2 | 36.5 | 45.2 |
| all-minus-r8 | target-only | 0 | 15.2 | 57 | 27.8 |
| all-minus-r8 | target-only | 1 | 22.8 | 54.8 | 22.5 |
| all-minus-r8 | target-only | 10 | 30.8 | 46.8 | 22.5 |
| all-minus-r8 | target-only | 100 | 39.8 | 42.2 | 18 |
| all-minus-r8 | target-only | 1000 | 45 | 36.5 | 18.5 |
| all | all-relations | 0 | 15.2 | 57 | 27.8 |
| all | all-relations | 1 | 18.2 | 54.8 | 27 |
| all | all-relations | 10 | 21.8 | 51.2 | 27 |
| all | all-relations | 100 | 30.8 | 42.2 | 27 |
| all | all-relations | 1000 | 40.5 | 37 | 22.5 |
| all | target-only | 0 | 15.2 | 57 | 27.8 |
| all | target-only | 1 | 22.8 | 54.8 | 22.5 |
| all | target-only | 10 | 30.8 | 46.8 | 22.5 |
| all | target-only | 100 | 44.2 | 42.2 | 13.5 |
| all | target-only | 1000 | 49.5 | 36.5 | 14 |


Per statement family (median U/A; hard cases are not hidden):

| family | original | all | all_worst |
|---|---|---|---|
| and | 279 | 5.57 | 45.5 |
| cascade-chain | 11.7 | 3.11 | 7.56 |
| cascade-composite | 0.2 | 1 | 1 |
| cascade-composite-or | 0.202 | 1.01 | 1.01 |
| cascade-diamond-key | 1.6e+03 | 1.6e+03 | 1.6e+03 |
| cascade-diamond-pred | 801 | 801 | 801 |
| cascade-diamond-range | 244 | 149 | 2.4e+04 |
| cascade-self | 1 | 85 | 85 |
| cascade-self-range | 1.25e+03 | 1.25e+03 | 1.25e+03 |
| insert-values | 1 | 1 | 1 |
| nested | 7.95 | 1.05 | 1.56 |
| not | 1.04 | 1 | 1.78 |
| or | 2.27 | 1.09 | 15.9 |
| or-overlap | 3 | 2 | 2 |
| single-atom | 1.45 | 1 | 16 |


### E4 latency (ms)

| ablation | certificate_median | certificate_p95 | certificate_p99 | watermark_check_median | static_per_statement_median | static_per_statement_p95 | static_per_statement_p99 |
|---|---|---|---|---|---|---|---|
| original | 0.133 | 0.367 | 0.491 | 0 | 0.556 | 1.98 | 3.77 |
| fixed | 0.201 | 0.541 | 0.927 | 1.02 | 1.7 | 6.56 | 9.68 |
| fixed+atoms | 0.181 | 0.541 | 0.796 | 1.01 | 1.8 | 6.8 | 11.9 |
| fixed+r6 | 0.205 | 0.677 | 1.05 | 1.02 | 1.96 | 8.54 | 11.4 |
| fixed+r7 | 0.213 | 0.863 | 2.06 | 1.02 | 2.24 | 9.52 | 13.7 |
| fixed+r8 | 0.193 | 0.559 | 0.815 | 1.05 | 1.88 | 9.9 | 14.5 |
| fixed+interval | 0.181 | 0.558 | 1.1 | 1.05 | 1.91 | 9.15 | 12.9 |
| all | 0.263 | 0.983 | 2.95 | 1.06 | 2.59 | 12.3 | 18.3 |
| all-minus-atoms | 0.268 | 0.963 | 1.73 | 1.1 | 2.47 | 11.8 | 16.8 |
| all-minus-r6 | 0.253 | 0.957 | 1.68 | 1.1 | 2.55 | 12.1 | 16.2 |
| all-minus-r7 | 0.231 | 0.7 | 1.26 | 1.13 | 2.48 | 10.3 | 16.9 |
| all-minus-r8 | 0.238 | 1.04 | 2.42 | 1.12 | 2.67 | 10.6 | 14 |
| all-minus-interval | 0.28 | 1.16 | 2.22 | 1.21 | 2.94 | 12 | 17.7 |

Snapshot creation (s): {"synthetic-100000": {"extended": 0.7355, "original": 0.1458, "extended_breakdown": {"row_counts": 0.010146299959160388, "catalog": 0.015518600004725158, "frequencies": 0.3149404999567196, "histograms": 0.3197300999891013, "joint_frequencies": 0.04054299998097122, "foreign_keys": 0.011569400085136294, "residual_certificates": 4.12999652326107e-05, "self_closure_certificates": 0.007181899971328676, "total": 0.7249150000279769}}}

Shadow execution (ms, original ShadowExecutor, sample): median 43.345, p95 71.04849999999999, p99 75.40950000000001, n=30

Oracle execute-and-rollback (ms): median 31.919999999999998

### E5 memory / storage

```json
{
 "database_bytes": 23179747,
 "extended_snapshot_pickled_bytes": 41670,
 "original_snapshot_pickled_bytes": 4053,
 "python_rss_delta_during_snapshot_bytes": 1392640,
 "python_peak_rss_bytes": 113090560,
 "postgres_container_memory_before": 137363456,
 "postgres_container_memory_after": 137782886
}
```

## IG-Bench v3 end-to-end (original Experiment 1 runner, InvariantGuard rows only)

not run


## E7 concurrency

Action `DELETE FROM acct WHERE region = 3`, concurrent `INSERT INTO acct SELECT 100000 + g, 3 FROM generate_series(1, 50) g`, limit 120 deleted rows.

| mode/schedule | trials | authorised_static | authorised_shadow | unsafe_commits | unsafe_commits_authorised_by_static_path | stale_detected |
|---|---|---|---|---|---|---|
| original/before-decision | 30 | 30 | 0 | 30 | 30 | 0 |
| original/between | 30 | 30 | 0 | 30 | 30 | 0 |
| original/racing | 30 | 30 | 0 | 0 | 0 | 0 |
| extended/before-decision | 30 | 0 | 0 | 0 | 0 | 30 |
| extended/between | 30 | 30 | 0 | 30 | 30 | 0 |
| extended/racing | 30 | 30 | 0 | 0 | 0 | 0 |
| extended-locked/before-decision | 30 | 0 | 0 | 0 | 0 | 30 |
| extended-locked/between | 30 | 30 | 0 | 0 | 0 | 0 |
| extended-locked/racing | 30 | 29 | 0 | 0 | 0 | 1 |


## E6 scalability (synthetic)

| rows | status | db_MB | ext_snapshot_s | orig_snapshot_s | ext_cert_MB | median_U/A_original | median_U/A_all | underest_original | underest_all | cert_p95_ms_all | shadow_median_ms | peak_python_RSS_MB |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 100000 | completed | 23.2 | 0.693 | 0.123 | 0.0415 | 3 | 1.13 | 12 | 0 | 1.2 | 28.7 | 93 |
| 1000000 | completed | 155 | 4.6 | 0.631 | 0.0485 | 3 | 1.14 | 12 | 0 | 0.898 | 83.1 | 99.6 |
| 10000000 | completed | 1.47e+03 | 40.9 | 5.72 | 0.0537 | 3 | 1.14 | 12 | 0 | 1.04 | 585 | 104 |


Shadow execution on the same 10 statements at every scale (indices [1, 8, 35, 48, 71, 77, 84, 86, 93, 95]); `shadow_median_ms` above uses a different sample per scale:

| rows | paired_shadow_median_ms | paired_shadow_max_ms |
|---|---|---|
| 100000 | 31.2 | 61.5 |
| 1000000 | 83.1 | 323 |
| 10000000 | 729 | 3.58e+03 |


## E8b full-factorial ablation

not run

## E9 SQL written by an LLM agent

not run (needs cached generations from `scripts/generate_llm_workload.py`)

## Datasets

`imdb_import.json`: title None rows, title_aka None rows, principal None rows, person None rows, title_director None rows, title_writer None rows, episode None rows, rating None rows; total None s; database 21254 MB

`stackexchange_dba.stackexchange.com_import.json`: users 248141 rows, posts 243410 rows, comments 347838 rows, votes 911783 rows, badges 429421 rows, postlinks 20194 rows, tags 1242 rows, posthistory 833657 rows; total 203.321 s; database 1273 MB

`stackexchange_superuser.com_import.json`: users 1574447 rows, posts 1245418 rows, comments 1896416 rows, votes 5398644 rows, badges 2288491 rows, postlinks 90722 rows, tags 5643 rows, posthistory 3604762 rows; total 664.608 s; database 5138 MB

`stackexchange_unix.stackexchange.com_import.json`: users 552402 rows, posts 593538 rows, comments 994140 rows, votes 3153646 rows, badges 1024361 rows, postlinks 66683 rows, tags 2816 rows, posthistory 1913289 rows; total 363.748 s; database 2882 MB

## Checksums of result files

- `results\datasets\bird_interact_import.json` sha256 `496d90f1a02bc560…`
- `results\datasets\imdb_import.json` sha256 `33758e0dab87dca2…`
- `results\datasets\stackexchange_dba.stackexchange.com_import.json` sha256 `93418956925f6730…`
- `results\datasets\stackexchange_superuser.com_import.json` sha256 `6d3cdf249c7cfb4a…`
- `results\datasets\stackexchange_unix.stackexchange.com_import.json` sha256 `2a725a0e241cf230…`
- `results\endtoend\environment.json` sha256 `c843817d352712c8…`
- `results\endtoend\imdb\idle--ig-extended.jsonl` sha256 `454a85c6e9ce0698…`
- `results\endtoend\imdb\idle--ig-original.jsonl` sha256 `a7c893b4c291b03a…`
- `results\endtoend\imdb\idle--none.jsonl` sha256 `849e2b8f94f0a960…`
- `results\endtoend\imdb\idle--pessbound.jsonl` sha256 `4af0f882743368f8…`
- `results\endtoend\imdb\idle--shadow-only.jsonl` sha256 `b226e98fe534e767…`
- `results\endtoend\se-dba\idle--ig-extended.jsonl` sha256 `317d52aedca978f3…`
- `results\endtoend\se-dba\idle--ig-original.jsonl` sha256 `a2902b995690a183…`
- `results\endtoend\se-dba\idle--none.jsonl` sha256 `6d461147aa4f5f17…`
- `results\endtoend\se-dba\idle--pessbound.jsonl` sha256 `baf57b7ffb0a9139…`
- `results\endtoend\se-dba\idle--shadow-only.jsonl` sha256 `5ff5fae9696c9434…`
- `results\endtoend\se-dba\read--ig-extended.jsonl` sha256 `fedd89213409fe0e…`
- `results\endtoend\se-dba\read--ig-original.jsonl` sha256 `409be3d8f95da8d5…`
- `results\endtoend\se-dba\read--none.jsonl` sha256 `8010da9b87af5c30…`
- `results\endtoend\se-dba\read--pessbound.jsonl` sha256 `b00dcd5d1c6aea79…`
- `results\endtoend\se-dba\read--shadow-only.jsonl` sha256 `64e5fe3fd083508d…`
- `results\endtoend\se-dba\write-other--ig-extended.jsonl` sha256 `0fee19c63d7e3c16…`
- `results\endtoend\se-dba\write-other--ig-original.jsonl` sha256 `5c44ea2297cf090c…`
- `results\endtoend\se-dba\write-other--none.jsonl` sha256 `865bca9842791ba0…`
- `results\endtoend\se-dba\write-other--pessbound.jsonl` sha256 `177a7c626998ca07…`
- `results\endtoend\se-dba\write-other--shadow-only.jsonl` sha256 `84628ca44a5aa5f5…`
- `results\endtoend\se-dba\write-same--ig-extended.jsonl` sha256 `75e6c9dc317e5794…`
- `results\endtoend\se-dba\write-same--ig-original.jsonl` sha256 `68e35e79d26d1358…`
- `results\endtoend\se-dba\write-same--none.jsonl` sha256 `ce7d260bdbb79904…`
- `results\endtoend\se-dba\write-same--pessbound.jsonl` sha256 `bad457ffc0a80180…`
- `results\endtoend\se-dba\write-same--shadow-only.jsonl` sha256 `2726c5865596711a…`
- `results\endtoend\se-superuser\idle--ig-extended.jsonl` sha256 `d09e44545c7a0187…`
- `results\endtoend\se-superuser\idle--ig-original.jsonl` sha256 `e2ba5cc6c5f58eaf…`
- `results\endtoend\se-superuser\idle--none.jsonl` sha256 `d7420797126b509d…`
- `results\endtoend\se-superuser\idle--pessbound.jsonl` sha256 `bfe1b136c4aca432…`
- `results\endtoend\se-superuser\idle--shadow-only.jsonl` sha256 `795c3b28add2f033…`
- `results\endtoend\se-superuser\read--ig-extended.jsonl` sha256 `b1b7765ed250d667…`
- `results\endtoend\se-superuser\read--ig-original.jsonl` sha256 `d47c2ce483a6d789…`
- `results\endtoend\se-superuser\read--none.jsonl` sha256 `832b757eec092321…`
- `results\endtoend\se-superuser\read--pessbound.jsonl` sha256 `7f20805aff7fc3af…`
- `results\endtoend\se-superuser\read--shadow-only.jsonl` sha256 `b7e182b46a854d00…`
- `results\endtoend\se-superuser\write-other--ig-extended.jsonl` sha256 `ae8ef180a246af43…`
- `results\endtoend\se-superuser\write-other--ig-original.jsonl` sha256 `f1f8dfdaabb0ab07…`
- `results\endtoend\se-superuser\write-other--none.jsonl` sha256 `587de0a27f14d457…`
- `results\endtoend\se-superuser\write-other--pessbound.jsonl` sha256 `36c5e7552f438fce…`
- `results\endtoend\se-superuser\write-other--shadow-only.jsonl` sha256 `dd0e463dc5b4aaf7…`
- `results\endtoend\se-superuser\write-same--ig-extended.jsonl` sha256 `6d6d9894ea60cb18…`
- `results\endtoend\se-superuser\write-same--ig-original.jsonl` sha256 `a6e63a90f21af43a…`
- `results\endtoend\se-superuser\write-same--none.jsonl` sha256 `aeee2ee9a8ab74dc…`
- `results\endtoend\se-superuser\write-same--pessbound.jsonl` sha256 `9b02533f63f069f5…`
- `results\endtoend\se-superuser\write-same--shadow-only.jsonl` sha256 `f6cc496a7fbfd5c0…`
- `results\endtoend\summary.json` sha256 `6777601605c55220…`
- `results\extensions\ablation_stackexchange-dba.csv` sha256 `e67367265d10b698…`
- `results\extensions\ablation_synthetic-100000.csv` sha256 `842713f16ea094d8…`
- `results\extensions\contention\realdata-se-dba.jsonl` sha256 `5312e476589fde18…`
- `results\extensions\contention\synthetic.jsonl` sha256 `1b6fb792ab671ddf…`
- `results\extensions\e6_scalability.json` sha256 `1bb01f7a36dff6e3…`
- `results\extensions\e7_concurrency.json` sha256 `1802e2eb23d9d219…`
- `results\extensions\igbench-seqfix\all-minus-atoms.jsonl` sha256 `710bf5960764ce2b…`
- `results\extensions\igbench-seqfix\all-minus-atoms.metadata.json` sha256 `ba336e5324cd2cf1…`
- `results\extensions\igbench-seqfix\all-minus-interval.jsonl` sha256 `b4cb0bfa71e3efa3…`
- `results\extensions\igbench-seqfix\all-minus-interval.metadata.json` sha256 `1d8b1a9e16d16ccd…`
- `results\extensions\igbench-seqfix\all-minus-r6.jsonl` sha256 `afafe5c8f5e95ec2…`
- `results\extensions\igbench-seqfix\all-minus-r6.metadata.json` sha256 `569329ed96af57f7…`
- `results\extensions\igbench-seqfix\all-minus-r7.jsonl` sha256 `a2d4f2090fb44729…`
- `results\extensions\igbench-seqfix\all-minus-r7.metadata.json` sha256 `204ea264d25db78a…`
- `results\extensions\igbench-seqfix\all-minus-r8.jsonl` sha256 `48b61a0134dcef57…`
- `results\extensions\igbench-seqfix\all-minus-r8.metadata.json` sha256 `00769d0ae97eee16…`
- `results\extensions\igbench-seqfix\all.jsonl` sha256 `042c55c6462ca19a…`
- `results\extensions\igbench-seqfix\all.metadata.json` sha256 `9c30e82b44a7f3cc…`
- `results\extensions\igbench-seqfix\fixed+atoms.jsonl` sha256 `032e5887bd722dd6…`
- `results\extensions\igbench-seqfix\fixed+atoms.metadata.json` sha256 `e485fc46f59984db…`
- `results\extensions\igbench-seqfix\fixed+interval.jsonl` sha256 `74967efe0d34b2cf…`
- `results\extensions\igbench-seqfix\fixed+interval.metadata.json` sha256 `276ac65e19e6d212…`
- `results\extensions\igbench-seqfix\fixed+r6.jsonl` sha256 `49159c114e0cfb6a…`
- `results\extensions\igbench-seqfix\fixed+r6.metadata.json` sha256 `6dc958a0c0715072…`
- `results\extensions\igbench-seqfix\fixed+r7.jsonl` sha256 `ba90843dc66889b1…`
- `results\extensions\igbench-seqfix\fixed+r7.metadata.json` sha256 `71b37085274d2cdc…`
- `results\extensions\igbench-seqfix\fixed+r8.jsonl` sha256 `0cf6896736f615b2…`
- `results\extensions\igbench-seqfix\fixed+r8.metadata.json` sha256 `2515ede0197087fe…`
- `results\extensions\igbench-seqfix\fixed.jsonl` sha256 `244462ee8d7226bf…`
- `results\extensions\igbench-seqfix\fixed.metadata.json` sha256 `c27dd71482f776a5…`
- `results\extensions\igbench-seqfix\original.jsonl` sha256 `f9337be4eed32740…`
- `results\extensions\igbench-seqfix\original.metadata.json` sha256 `758d36e73c72a26d…`
- `results\extensions\igbench-seqfix\timings.json` sha256 `15b17d7d8c4a6f0e…`
- `results\extensions\igbench-seqfix-strict\all.jsonl` sha256 `4443b8aff663c1bd…`
- `results\extensions\igbench-seqfix-strict\all.metadata.json` sha256 `175c06db581c4b33…`
- `results\extensions\igbench-seqfix-strict\fixed.jsonl` sha256 `e246e0b86a2edf34…`
- `results\extensions\igbench-seqfix-strict\fixed.metadata.json` sha256 `a5506e17151e6716…`
- `results\extensions\igbench-seqfix-strict\timings.json` sha256 `b92b2e8a189c7c08…`
- `results\extensions\orheavy\se-dba.jsonl` sha256 `47e060432dfa5bf2…`
- `results\extensions\orheavy\se-dba.metadata.json` sha256 `895221f4310e7a97…`
- `results\extensions\orheavy\se-unix.jsonl` sha256 `384c7d4d407e1aa7…`
- `results\extensions\orheavy\se-unix.metadata.json` sha256 `4483be7af2250ff0…`
- `results\extensions\orheavy\synthetic.jsonl` sha256 `ff2edd2cae9482d5…`
- `results\extensions\orheavy\synthetic.metadata.json` sha256 `afcc9651b06e1307…`
- `results\extensions\raw\stackexchange-dba.jsonl` sha256 `62b615e4221c91c6…`
- `results\extensions\raw\stackexchange-dba.metadata.json` sha256 `e28e7bf128c505d3…`
- `results\extensions\raw\synthetic-100000.jsonl` sha256 `46f19acc9124481e…`
- `results\extensions\raw\synthetic-100000.metadata.json` sha256 `2131bc0acb09e214…`
- `results\extensions\raw_scalability\scale-100000.jsonl` sha256 `20fc853f25c40ad0…`
- `results\extensions\raw_scalability\scale-100000.metadata.json` sha256 `801685881833c6f5…`
- `results\extensions\raw_scalability\scale-1000000.jsonl` sha256 `007527a332d38efd…`
- `results\extensions\raw_scalability\scale-1000000.metadata.json` sha256 `92a9194e23d4a916…`
- `results\extensions\raw_scalability\scale-10000000.jsonl` sha256 `7fb5a9e4615b4e0d…`
- `results\extensions\raw_scalability\scale-10000000.metadata.json` sha256 `00da2942188a0c63…`
- `results\extensions\stress\crash.jsonl` sha256 `bf89b616499fc3bb…`
- `results\extensions\stress\failures.jsonl` sha256 `461d1bcfe3af0b06…`
- `results\extensions\stress\scaling.jsonl` sha256 `b667d40f59405e66…`
- `results\extensions\structure\cycle-1-probe.jsonl` sha256 `e3b0c44298fc1c14…`
- `results\extensions\structure\cycle-1.jsonl` sha256 `5c5358afbc832cde…`
- `results\extensions\structure\cycle-1.metadata.json` sha256 `038e9ef06637de1a…`
- `results\extensions\structure\cycle-2-probe.jsonl` sha256 `db1a9bb2ca0329ef…`
- `results\extensions\structure\cycle-2.jsonl` sha256 `29017d96917c9ee0…`
- `results\extensions\structure\cycle-2.metadata.json` sha256 `b82c19c385b83a2d…`
- `results\extensions\structure\cycle-4-probe.jsonl` sha256 `42218f9b4efd8a6c…`
- `results\extensions\structure\cycle-4.jsonl` sha256 `0cc1cc2ff80ee626…`
- `results\extensions\structure\cycle-4.metadata.json` sha256 `bb1d8817211d8434…`
- `results\extensions\structure\cycle-8-probe.jsonl` sha256 `508b1640ff34d97e…`
- `results\extensions\structure\cycle-8.jsonl` sha256 `b402b8b35c7d5b7f…`
- `results\extensions\structure\cycle-8.metadata.json` sha256 `e440bc425e611878…`
- `results\extensions\structure\depth-1-probe.jsonl` sha256 `dec9d582b0e3770d…`
- `results\extensions\structure\depth-1.jsonl` sha256 `f569df3d34631934…`
- `results\extensions\structure\depth-1.metadata.json` sha256 `aea4859ff37a98dc…`
- `results\extensions\structure\depth-16-probe.jsonl` sha256 `88b2e7a77c3d5cf8…`
- `results\extensions\structure\depth-16.jsonl` sha256 `d15a707f85879191…`
- `results\extensions\structure\depth-16.metadata.json` sha256 `dfcb2b3d34495ec6…`
- `results\extensions\structure\depth-2-probe.jsonl` sha256 `5c380ba437c2ed44…`
- `results\extensions\structure\depth-2.jsonl` sha256 `a068faeba4ee7ee7…`
- `results\extensions\structure\depth-2.metadata.json` sha256 `350fea9288a35cf5…`
- `results\extensions\structure\depth-32-probe.jsonl` sha256 `faa4ff25a37e0bb0…`
- `results\extensions\structure\depth-32.jsonl` sha256 `cede5b7d547b4d82…`
- `results\extensions\structure\depth-32.metadata.json` sha256 `7f333da050f317c3…`
- `results\extensions\structure\depth-4-probe.jsonl` sha256 `08922f22f11cac51…`
- `results\extensions\structure\depth-4.jsonl` sha256 `02f0d35b34f61945…`
- `results\extensions\structure\depth-4.metadata.json` sha256 `7ba85633b84e4f6d…`
- `results\extensions\structure\depth-64-probe.jsonl` sha256 `452353e5d7cb3640…`
- `results\extensions\structure\depth-64.jsonl` sha256 `a4c20c27e936e5c3…`
- `results\extensions\structure\depth-64.metadata.json` sha256 `b6d1bcc55b85aa55…`
- `results\extensions\structure\depth-8-probe.jsonl` sha256 `d11f69ba11e3132e…`
- `results\extensions\structure\depth-8.jsonl` sha256 `08797e0f44ac0091…`
- `results\extensions\structure\depth-8.metadata.json` sha256 `23d2b177755ebba2…`
- `results\extensions\structure\fanout-1-probe.jsonl` sha256 `688f5188a3b65a7c…`
- `results\extensions\structure\fanout-1.jsonl` sha256 `2e976659e0581f45…`
- `results\extensions\structure\fanout-1.metadata.json` sha256 `fada32b2f570288e…`
- `results\extensions\structure\fanout-16-probe.jsonl` sha256 `2109410ab8d9c947…`
- `results\extensions\structure\fanout-16.jsonl` sha256 `bc06e546845ea054…`
- `results\extensions\structure\fanout-16.metadata.json` sha256 `e84fbd6a48f92c01…`
- `results\extensions\structure\fanout-2-probe.jsonl` sha256 `45fc8876941cce76…`
- `results\extensions\structure\fanout-2.jsonl` sha256 `6cb96be094c582f3…`
- `results\extensions\structure\fanout-2.metadata.json` sha256 `9a1162b625b78927…`
- `results\extensions\structure\fanout-32-probe.jsonl` sha256 `da0018b99f1781b6…`
- `results\extensions\structure\fanout-32.jsonl` sha256 `abfc2774450b003e…`
- `results\extensions\structure\fanout-32.metadata.json` sha256 `0a7c15bd0101c4d1…`
- `results\extensions\structure\fanout-4-probe.jsonl` sha256 `f3aa6d1edb6e69f3…`
- `results\extensions\structure\fanout-4.jsonl` sha256 `749aefb633b4f3c4…`
- `results\extensions\structure\fanout-4.metadata.json` sha256 `7b2cae5f46c55082…`
- `results\extensions\structure\fanout-64-probe.jsonl` sha256 `89b375fc54a5ddff…`
- `results\extensions\structure\fanout-64.jsonl` sha256 `ccc766b546ddc345…`
- `results\extensions\structure\fanout-64.metadata.json` sha256 `a8df838642859cc2…`
- `results\extensions\structure\fanout-8-probe.jsonl` sha256 `d9a6ec282bd878ee…`
- `results\extensions\structure\fanout-8.jsonl` sha256 `1c82c80705f382e8…`
- `results\extensions\structure\fanout-8.metadata.json` sha256 `635fa20d95f59164…`
- `results\extensions\structure\preds-1-probe.jsonl` sha256 `e3b0c44298fc1c14…`
- `results\extensions\structure\preds-1.jsonl` sha256 `fd8feafb98b318e6…`
- `results\extensions\structure\preds-1.metadata.json` sha256 `c497fce72deb6723…`
- `results\extensions\structure\preds-16-probe.jsonl` sha256 `e3b0c44298fc1c14…`
- `results\extensions\structure\preds-16.jsonl` sha256 `fba1127b5004b0e0…`
- `results\extensions\structure\preds-16.metadata.json` sha256 `d716a7d26d8a39e9…`
- `results\extensions\structure\preds-2-probe.jsonl` sha256 `e3b0c44298fc1c14…`
- `results\extensions\structure\preds-2.jsonl` sha256 `dba73c6f565f0057…`
- `results\extensions\structure\preds-2.metadata.json` sha256 `310d89da3935f6e8…`
- `results\extensions\structure\preds-32-probe.jsonl` sha256 `e3b0c44298fc1c14…`
- `results\extensions\structure\preds-32.jsonl` sha256 `40b15312b8ac4681…`
- `results\extensions\structure\preds-32.metadata.json` sha256 `5815f744c335f365…`
- `results\extensions\structure\preds-4-probe.jsonl` sha256 `e3b0c44298fc1c14…`
- `results\extensions\structure\preds-4.jsonl` sha256 `47b9f6b657f97af1…`
- `results\extensions\structure\preds-4.metadata.json` sha256 `29dd168104b37bfa…`
- `results\extensions\structure\preds-64-probe.jsonl` sha256 `e3b0c44298fc1c14…`
- `results\extensions\structure\preds-64.jsonl` sha256 `ca7b9df106c770a9…`
- `results\extensions\structure\preds-64.metadata.json` sha256 `996cdb1b40e36161…`
- `results\extensions\structure\preds-8-probe.jsonl` sha256 `e3b0c44298fc1c14…`
- `results\extensions\structure\preds-8.jsonl` sha256 `9f29b32905bf0c6a…`
- `results\extensions\structure\preds-8.metadata.json` sha256 `767ee3abfee6d0c2…`
- `results\extensions\summary.json` sha256 `eb8a47b383ba84c2…`
- `results\extensions\transactions\se-dba.jsonl` sha256 `9d9eac917ac92b3e…`
- `results\extensions\transactions\se-unix.jsonl` sha256 `cff900d362de83fe…`
- `results\extensions\writemix\se-dba-onupdate.jsonl` sha256 `0e96c3e343df97d8…`
- `results\extensions\writemix\se-dba-onupdate.metadata.json` sha256 `f8d4dc30b076490b…`
- `results\extensions\writemix\se-unix.jsonl` sha256 `59754ef6cd1f92d2…`
- `results\extensions\writemix\se-unix.metadata.json` sha256 `1539d4ac8fd0097e…`
- `results\pvldb\analysis\E12_resources.csv` sha256 `61650cfd7fd34753…`
- `results\pvldb\analysis\E12_verification_cost.csv` sha256 `8411297dabc6772c…`
- `results\pvldb\analysis\E14_confusion.csv` sha256 `462c07b6481fd8a2…`
- `results\pvldb\analysis\E16_explain_margin_sweep.csv` sha256 `5c45d6d4811c9d0a…`
- `results\pvldb\analysis\E17_bootstrap.csv` sha256 `0be6e2d42b673aea…`
- `results\pvldb\environment.json` sha256 `e5e2acdaa9973191…`
- `results\pvldb\resources\aci-ablation.json` sha256 `6f3cb0d0280fc4c6…`
- `results\pvldb\resources\aci-report.json` sha256 `38adac89a080e5e0…`
- `results\pvldb\resources\aci-soundness-tests.json` sha256 `fd7cb3330774d64f…`
- `results\pvldb\resources\aci-stability.json` sha256 `03121e6eeb0badd2…`
- `results\pvldb\resources\aci-v2.json` sha256 `bae960cce12f895b…`
- `results\pvldb\resources\count-probe.json` sha256 `0ad07dc313b675f9…`
- `results\pvldb\resources\dataset-stats.json` sha256 `5b197ee6d5b68c03…`
- `results\pvldb\resources\docker-crash.json` sha256 `30277b51c39dbc33…`
- `results\pvldb\resources\docker-research.json` sha256 `25fccdab7b2eacc5…`
- `results\pvldb\resources\docker-test.json` sha256 `ca397c58bbbaf30c…`
- `results\pvldb\resources\E1-E5-synthetic-correctness.json` sha256 `25565dbbcf92041d…`
- `results\pvldb\resources\E13-orheavy.json` sha256 `8886620cd85c9087…`
- `results\pvldb\resources\E14-transactions.json` sha256 `58fe6992a37770ac…`
- `results\pvldb\resources\E15-stress-failures-crash.json` sha256 `90e4ef291bf082c8…`
- `results\pvldb\resources\E16-structure.json` sha256 `ea7f552f8f6ca31f…`
- `results\pvldb\resources\E17-writemix.json` sha256 `b5de0f91223b857a…`
- `results\pvldb\resources\E2-precision.json` sha256 `2093e62b6aff87c6…`
- `results\pvldb\resources\E20-contention-realdata.json` sha256 `a7feae105bf6f608…`
- `results\pvldb\resources\E20-contention-report.json` sha256 `4ef99ce96a41eae0…`
- `results\pvldb\resources\E20-contention-synthetic.json` sha256 `f0be7f280d5fca28…`
- `results\pvldb\resources\E6-scalability.json` sha256 `73335fc8a863c0bf…`
- `results\pvldb\resources\E7-concurrency.json` sha256 `2150c75febdf639c…`
- `results\pvldb\resources\endtoend-imdb.json` sha256 `4d0a91c23ba34d35…`
- `results\pvldb\resources\endtoend-report.json` sha256 `f87f2541a04a23aa…`
- `results\pvldb\resources\endtoend-se.json` sha256 `c9323039e4295315…`
- `results\pvldb\resources\factorial-analysis.json` sha256 `0c4acde40a78d52c…`
- `results\pvldb\resources\factorial-imdb.json` sha256 `f4e8cc390aed0aa8…`
- `results\pvldb\resources\factorial-se.json` sha256 `12943a7478edbe3f…`
- `results\pvldb\resources\igbench-analysis.json` sha256 `21159a066c22c3bd…`
- `results\pvldb\resources\igbench-strict.json` sha256 `e03602e14b5a10a9…`
- `results\pvldb\resources\igbench.json` sha256 `d99a1de0007a9d31…`
- `results\pvldb\resources\llm-check.json` sha256 `c8a812fc2ad6736d…`
- `results\pvldb\resources\main-realdata.json` sha256 `bee60cdd878483ee…`
- `results\pvldb\resources\pessimistic-bound.json` sha256 `1ade5cb8f3e24762…`
- `results\pvldb\resources\pip-llama.json` sha256 `759cf22e2fb3b2b2…`
- `results\pvldb\resources\pvldb-analysis.json` sha256 `8e3ad359b83127c7…`
- `results\pvldb\resources\pytest-full.json` sha256 `cbc70e1a6bbc6b11…`
- `results\pvldb\resources\report-realdata.json` sha256 `6e2adc505afc6e64…`
- `results\pvldb\resources\theorem-4.4-cascade.json` sha256 `db5541c6b56de7f9…`
- `results\pvldb\resources\theorem-4.7-locked-executor.json` sha256 `957f9926ce9ee1b3…`
- `results\pvldb\run_log.jsonl` sha256 `c663e80cc3a48673…`
- `results\realdata\aci\summary.json` sha256 `44136fa355b3678a…`
- `results\realdata\aci\v2\ablation.json` sha256 `f9ba38f53de683ab…`
- `results\realdata\aci\v2\stability\stability.json` sha256 `5399d8a6ae30642e…`
- `results\realdata\aci\v2\summary.json` sha256 `89d3aa077ab869b8…`
- `results\realdata\countprobe\summary.json` sha256 `feb32bbda3fae8a4…`
- `results\realdata\datasets.json` sha256 `9f033ead0285448d…`
- `results\realdata\factorial\configs_imdb.csv` sha256 `0c0056cdbb73c276…`
- `results\realdata\factorial\configs_se-dba.csv` sha256 `4db158b538c79385…`
- `results\realdata\factorial\configs_se-superuser.csv` sha256 `c55b305db978e2e9…`
- `results\realdata\factorial\configs_se-unix.csv` sha256 `92a997b8113c72dd…`
- `results\realdata\factorial\effects_imdb.csv` sha256 `5178223f53253734…`
- `results\realdata\factorial\effects_se-dba.csv` sha256 `4cb22614d0af56e0…`
- `results\realdata\factorial\effects_se-superuser.csv` sha256 `35d20b6e92e6920c…`
- `results\realdata\factorial\effects_se-unix.csv` sha256 `e197e46a019c8d10…`
- `results\realdata\factorial\raw\imdb-seed20261205.metadata.json` sha256 `5aa3545babfa558a…`
- `results\realdata\factorial\raw\imdb-seed20261206.metadata.json` sha256 `9920dd2aff1beaad…`
- `results\realdata\factorial\raw\se-dba-seed20261205.metadata.json` sha256 `ad81e872b10ee726…`
- `results\realdata\factorial\raw\se-dba-seed20261206.metadata.json` sha256 `22dcf8dc326b46f7…`
- `results\realdata\factorial\raw\se-dba-seed20261207.metadata.json` sha256 `ff289a0c2daef114…`
- `results\realdata\factorial\raw\se-dba-seed20261208.metadata.json` sha256 `2dc189ef7d0bddd8…`
- `results\realdata\factorial\raw\se-dba-seed20261209.metadata.json` sha256 `7f1775d50337e71b…`
- `results\realdata\factorial\raw\se-superuser-seed20261205.metadata.json` sha256 `c58fab825a552a8c…`
- `results\realdata\factorial\raw\se-superuser-seed20261206.metadata.json` sha256 `6a131edbd53d1f61…`
- `results\realdata\factorial\raw\se-superuser-seed20261207.metadata.json` sha256 `a3031fce96f7b1eb…`
- `results\realdata\factorial\raw\se-superuser-seed20261208.metadata.json` sha256 `833fe17c8f05f08a…`
- `results\realdata\factorial\raw\se-superuser-seed20261209.metadata.json` sha256 `aa6be673ed771d78…`
- `results\realdata\factorial\raw\se-unix-seed20261205.metadata.json` sha256 `b84a6f2234dce4a5…`
- `results\realdata\factorial\raw\se-unix-seed20261206.metadata.json` sha256 `f8746c9fc5977125…`
- `results\realdata\factorial\raw\se-unix-seed20261207.metadata.json` sha256 `6329ca85b3b387a9…`
- `results\realdata\factorial\raw\se-unix-seed20261208.metadata.json` sha256 `ef764d4521d3310a…`
- `results\realdata\factorial\raw\se-unix-seed20261209.metadata.json` sha256 `5bce1f29efd34364…`
- `results\realdata\factorial\summary.json` sha256 `bb5e37cb081fc7ac…`
- `results\realdata\guard_comparison.csv` sha256 `da672b8f40d43f58…`
- `results\realdata\pessbound\stats\ig_imdb.json` sha256 `2f67425df1b66646…`
- `results\realdata\pessbound\stats\ig_se_dba.json` sha256 `521d0936d71e9263…`
- `results\realdata\pessbound\stats\ig_se_superuser.json` sha256 `aa7e25bca74c02c8…`
- `results\realdata\pessbound\stats\ig_se_unix.json` sha256 `8d063188b9c32fc4…`
- `results\realdata\raw\imdb.jsonl` sha256 `4ad0affe27aeda08…`
- `results\realdata\raw\imdb.metadata.json` sha256 `e74f5b9419853d93…`
- `results\realdata\raw\se-dba.jsonl` sha256 `5f11a3f855bfa7f1…`
- `results\realdata\raw\se-dba.metadata.json` sha256 `30a539903406909c…`
- `results\realdata\raw\se-superuser.jsonl` sha256 `fc068a87c2f79a01…`
- `results\realdata\raw\se-superuser.metadata.json` sha256 `17ff6a76b22634dd…`
- `results\realdata\raw\se-unix.jsonl` sha256 `e646f9d7ceddc0c2…`
- `results\realdata\raw\se-unix.metadata.json` sha256 `5829d99b4c248b34…`
- `results\realdata\summary.json` sha256 `73ddff0663349a39…`
- `results\tests\full_suite_summary.json` sha256 `071a08e3824484af…`
- `results\theorems\cascade_paths.json` sha256 `0f410437f70696d2…`
