# Full-factorial ablation, leave-one-out, interactions, repeated seeds

Generated 2026-12-17T20:55:56Z by `scripts/run_factorial.py`.  Design and estimators: `src/invariantguard/experiments/research/factorial.py`.

* 32 configurations = every subset of {atoms, r6, r7, r8, interval} on top of `fixed` (includes the 5 single additions and the 5 leave-one-out configurations), plus `original`.
* Each seed samples a different statement workload; within a seed all configurations see the same statements, data and oracle results (paired design).  The synthetic data is deterministic and the Stack Exchange data is one fixed dump, so the intervals reflect workload sampling, not data variation.
* Cells show mean [95 % Student-t CI] over seeds.
* Two coverage metrics, both reported.  **Check level** (`static_coverage`, `static_safe`, `static_violation`): fraction of (statement, relation, threshold K) invariant checks decided statically, K ∈ {0, 1, 10, 100, 1000}.  **Statement level** (`stmt_*`): per (statement, K), the invariant set is "at most K rows changed" on every relation the statement can change; the statement is *executed* statically if all its checks are certified satisfied, *blocked* if any is certified violated, otherwise sent to *shadow* execution.  `stmt_static_decided` = execute + block, averaged over K.  Statement level is what an operator sees and is lower than check level.
* Interaction findings are **exploratory** (not pre-registered); p-values are Holm-adjusted over all interaction contrasts of a workload.

## Workload `se-dba` — seeds [20261205, 20261206, 20261207, 20261208, 20261209] (factorial complete for 5)

### Soundness over all seeds and all configurations

| configuration group | certified_underestimations | incorrect_static_safe | incorrect_static_violation | lower_bound_overestimations | inconsistent_certificates |
|---|---|---|---|---|---|
| all 32 extended configurations | 0 | 0 | 0 | 0 | 0 |
| original | 0 | 0 | 0 | 0 | 0 |

### Named configurations: mean [95 % CI] over seeds

| configuration | static_coverage | stmt_static_decided | stmt_static_execute | static_safe | static_violation | median_U_over_A | log10_gmean_U_over_A | static_ms_median |
|---|---|---|---|---|---|---|---|---|
| original | 0.00606 [0.00606, 0.00606] | 0.025 [0.025, 0.025] | 0.025 [0.025, 0.025] | 0.00606 [0.00606, 0.00606] | 0 [0, 0] | 1.05e+03 [1.02e+03, 1.08e+03] | 3.12 [3.1, 3.15] | 0.958 [0.768, 1.15] |
| fixed | 0.0182 [0.0182, 0.0182] | 0.025 [0.025, 0.025] | 0.025 [0.025, 0.025] | 0.0182 [0.0182, 0.0182] | 0 [0, 0] | 7.33e+03 [6.32e+03, 8.33e+03] | 3.83 [3.79, 3.87] | 6.46 [6.34, 6.57] |
| fixed+atoms | 0.0398 [0.0392, 0.0403] | 0.114 [0.112, 0.116] | 0.114 [0.112, 0.116] | 0.0398 [0.0392, 0.0403] | 0 [0, 0] | 4.49e+03 [3.4e+03, 5.58e+03] | 3.42 [3.35, 3.49] | 6.73 [6.39, 7.08] |
| fixed+r6 | 0.0458 [0.0452, 0.0464] | 0.139 [0.137, 0.141] | 0.139 [0.137, 0.141] | 0.0458 [0.0452, 0.0464] | 0 [0, 0] | 5.59e+03 [4.4e+03, 6.78e+03] | 3.49 [3.42, 3.56] | 6.93 [6.68, 7.18] |
| fixed+r7 | 0.0182 [0.0182, 0.0182] | 0.025 [0.025, 0.025] | 0.025 [0.025, 0.025] | 0.0182 [0.0182, 0.0182] | 0 [0, 0] | 7.33e+03 [6.32e+03, 8.33e+03] | 3.83 [3.79, 3.87] | 7.35 [6.83, 7.87] |
| fixed+r8 | 0.315 [0.314, 0.316] | 0.025 [0.025, 0.025] | 0.025 [0.025, 0.025] | 0.315 [0.314, 0.316] | 0 [0, 0] | 1.1e+03 [1.01e+03, 1.19e+03] | 3.22 [3.19, 3.24] | 8.41 [8.14, 8.67] |
| fixed+interval | 0.0253 [0.0243, 0.0263] | 0.0545 [0.0503, 0.0587] | 0.025 [0.025, 0.025] | 0.0182 [0.0182, 0.0182] | 0.00715 [0.00614, 0.00816] | 6.64e+03 [5.53e+03, 7.75e+03] | 3.79 [3.75, 3.83] | 7.5 [7.38, 7.61] |
| all-minus-atoms | 0.349 [0.348, 0.35] | 0.169 [0.165, 0.172] | 0.139 [0.137, 0.141] | 0.342 [0.341, 0.344] | 0.00715 [0.00614, 0.00816] | 841 [647, 1.04e+03] | 2.86 [2.8, 2.92] | 9.66 [9.15, 10.2] |
| all-minus-r6 | 0.349 [0.348, 0.35] | 0.169 [0.165, 0.172] | 0.139 [0.137, 0.141] | 0.342 [0.341, 0.344] | 0.00715 [0.00614, 0.00816] | 506 [452, 560] | 2.6 [2.55, 2.65] | 9.11 [8.7, 9.52] |
| all-minus-r7 | 0.349 [0.348, 0.35] | 0.169 [0.165, 0.172] | 0.139 [0.137, 0.141] | 0.342 [0.341, 0.344] | 0.00715 [0.00614, 0.00816] | 506 [452, 560] | 2.6 [2.54, 2.65] | 9.34 [8.86, 9.82] |
| all-minus-r8 | 0.053 [0.052, 0.0539] | 0.169 [0.165, 0.172] | 0.139 [0.137, 0.141] | 0.0458 [0.0452, 0.0464] | 0.00715 [0.00614, 0.00816] | 4.01e+03 [3.05e+03, 4.97e+03] | 3.36 [3.29, 3.43] | 8.1 [7.69, 8.51] |
| all-minus-interval | 0.342 [0.341, 0.344] | 0.139 [0.137, 0.141] | 0.139 [0.137, 0.141] | 0.342 [0.341, 0.344] | 0 [0, 0] | 506 [452, 560] | 2.6 [2.54, 2.65] | 9.29 [9.01, 9.57] |
| all | 0.349 [0.348, 0.35] | 0.169 [0.165, 0.172] | 0.139 [0.137, 0.141] | 0.342 [0.341, 0.344] | 0.00715 [0.00614, 0.00816] | 506 [452, 560] | 2.6 [2.54, 2.65] | 9.54 [9.29, 9.79] |

### Statement-level outcomes by threshold K (mean [95 % CI] over seeds)

Check-level coverage (`static_coverage` above) counts (statement, relation, K) checks.  Here the unit is the statement: for each K the invariants are "at most K rows changed" on every relation the statement can change; the statement is executed statically if every check is certified satisfied, blocked statically if any check is certified violated, and sent to shadow execution otherwise.

`original`

| outcome | K=0 | K=1 | K=10 | K=100 | K=1000 |
|---|---|---|---|---|---|
| static_execute | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 6.25 [6.25, 6.25] | 6.25 [6.25, 6.25] |
| static_block | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] |
| shadow | 100 [100, 100] | 100 [100, 100] | 100 [100, 100] | 93.8 [93.8, 93.8] | 93.8 [93.8, 93.8] |

`fixed`

| outcome | K=0 | K=1 | K=10 | K=100 | K=1000 |
|---|---|---|---|---|---|
| static_execute | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 6.25 [6.25, 6.25] | 6.25 [6.25, 6.25] |
| static_block | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] |
| shadow | 100 [100, 100] | 100 [100, 100] | 100 [100, 100] | 93.8 [93.8, 93.8] | 93.8 [93.8, 93.8] |

`all`

| outcome | K=0 | K=1 | K=10 | K=100 | K=1000 |
|---|---|---|---|---|---|
| static_execute | 0 [0, 0] | 0.25 [-0.0746, 0.575] | 10.8 [10.2, 11.3] | 28.4 [27.9, 28.9] | 30.1 [29.2, 31] |
| static_block | 3.75 [3.14, 4.36] | 3.75 [3.14, 4.36] | 3.75 [3.14, 4.36] | 3.19 [2.76, 3.61] | 0.312 [-0.236, 0.861] |
| shadow | 96.2 [95.6, 96.9] | 96 [95.4, 96.6] | 85.5 [84.7, 86.3] | 68.4 [67.6, 69.3] | 69.6 [68.4, 70.7] |

### Component effects on `static_coverage` (share of invariant checks decided statically (safe + violation); higher is better)

Total `all − fixed`: 0.331 [0.33, 0.332].  Shapley values add up to this total.

| component | added to fixed | removed from all (LOO) | factorial main effect | Shapley |
|---|---|---|---|---|
| atoms | 0.0216 [0.021, 0.0222] | 0 [0, 0] | 0.0123 [0.012, 0.0126] | 0.0118 [0.0115, 0.0121] |
| r6 | 0.0276 [0.027, 0.0282] | 0 [0, 0] | 0.0153 [0.015, 0.0156] | 0.0148 [0.0145, 0.0151] |
| r7 | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] |
| r8 | 0.296 [0.296, 0.297] | 0.296 [0.296, 0.297] | 0.296 [0.296, 0.297] | 0.296 [0.296, 0.297] |
| interval | 0.00715 [0.00614, 0.00816] | 0.00715 [0.00614, 0.00816] | 0.00867 [0.00766, 0.00967] | 0.00816 [0.00715, 0.00917] |

Two-way interactions (Yates effect, ±1 coding) — **exploratory**.  p: paired one-sample t-test over seeds; p (Holm): adjusted over all 60 interaction contrasts of this workload.  **Bold**: Holm-adjusted p < 0.05 *and* |effect| ≥ 0.001 (0.1 percentage point / 0.001 log10).  An effect identical in every seed (zero-width CI) is deterministic for this workload generator; its p = 0 says nothing about other workloads:

| pair | effect [95 % CI] | p | p (Holm) |
|---|---|---|---|
| atoms×r6 | **-0.0123 [-0.0126, -0.012]** | 3.3e-08 | 1.7e-06 |
| atoms×interval | **0.00152 [0.00152, 0.00152]** | 0 | 0 |
| r6×interval | **-0.00152 [-0.00152, -0.00152]** | 0 | 0 |
| atoms×r7 | 0 [0, 0] | 1 | 1 |
| atoms×r8 | 0 [0, 0] | 1 | 1 |
| r6×r7 | 0 [0, 0] | 1 | 1 |
| r6×r8 | 0 [0, 0] | 1 | 1 |
| r7×r8 | 0 [0, 0] | 1 | 1 |
| r7×interval | 0 [0, 0] | 1 | 1 |
| r8×interval | 0 [0, 0] | 1 | 1 |

Minimal component sets reaching 95 % of the full improvement (mean over seeds): `fixed+r6+r8`, `fixed+atoms+r8`

### Component effects on `stmt_static_decided` (statement level: share of (statement, K) pairs decided without shadow (execute + block), invariant on every relation the statement can change, mean over thresholds K; higher is better)

Total `all − fixed`: 0.144 [0.14, 0.147].  Shapley values add up to this total.

| component | added to fixed | removed from all (LOO) | factorial main effect | Shapley |
|---|---|---|---|---|
| atoms | 0.089 [0.0866, 0.0914] | 0 [0, 0] | 0.0508 [0.0495, 0.052] | 0.0487 [0.0475, 0.0499] |
| r6 | 0.114 [0.112, 0.116] | 0 [0, 0] | 0.0633 [0.062, 0.0645] | 0.0612 [0.06, 0.0624] |
| r7 | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] |
| r8 | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] |
| interval | 0.0295 [0.0253, 0.0337] | 0.0295 [0.0253, 0.0337] | 0.0357 [0.0316, 0.0399] | 0.0337 [0.0295, 0.0378] |

Two-way interactions (Yates effect, ±1 coding) — **exploratory**.  p: paired one-sample t-test over seeds; p (Holm): adjusted over all 60 interaction contrasts of this workload.  **Bold**: Holm-adjusted p < 0.05 *and* |effect| ≥ 0.001 (0.1 percentage point / 0.001 log10).  An effect identical in every seed (zero-width CI) is deterministic for this workload generator; its p = 0 says nothing about other workloads:

| pair | effect [95 % CI] | p | p (Holm) |
|---|---|---|---|
| atoms×r6 | **-0.0508 [-0.052, -0.0495]** | 3.3e-08 | 1.7e-06 |
| atoms×interval | **0.00625 [0.00625, 0.00625]** | 0 | 0 |
| r6×interval | **-0.00625 [-0.00625, -0.00625]** | 0 | 0 |
| atoms×r7 | 0 [0, 0] | 1 | 1 |
| atoms×r8 | 0 [0, 0] | 1 | 1 |
| r6×r7 | 0 [0, 0] | 1 | 1 |
| r6×r8 | 0 [0, 0] | 1 | 1 |
| r7×r8 | 0 [0, 0] | 1 | 1 |
| r7×interval | 0 [0, 0] | 1 | 1 |
| r8×interval | 0 [0, 0] | 1 | 1 |

Minimal component sets reaching 95 % of the full improvement (mean over seeds): `fixed+r6+interval`, `fixed+atoms+interval`

### Component effects on `stmt_static_execute` (statement level: share of (statement, K) pairs executed statically (every relevant check certified satisfied); higher is better)

Total `all − fixed`: 0.114 [0.112, 0.116].  Shapley values add up to this total.

| component | added to fixed | removed from all (LOO) | factorial main effect | Shapley |
|---|---|---|---|---|
| atoms | 0.089 [0.0866, 0.0914] | 0 [0, 0] | 0.0507 [0.0495, 0.052] | 0.0487 [0.0475, 0.0499] |
| r6 | 0.114 [0.112, 0.116] | 0 [0, 0] | 0.0633 [0.062, 0.0645] | 0.0612 [0.06, 0.0624] |
| r7 | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] |
| r8 | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] |
| interval | 0 [0, 0] | 0 [0, 0] | 0.00625 [0.00625, 0.00625] | 0.00417 [0.00417, 0.00417] |

Two-way interactions (Yates effect, ±1 coding) — **exploratory**.  p: paired one-sample t-test over seeds; p (Holm): adjusted over all 60 interaction contrasts of this workload.  **Bold**: Holm-adjusted p < 0.05 *and* |effect| ≥ 0.001 (0.1 percentage point / 0.001 log10).  An effect identical in every seed (zero-width CI) is deterministic for this workload generator; its p = 0 says nothing about other workloads:

| pair | effect [95 % CI] | p | p (Holm) |
|---|---|---|---|
| atoms×r6 | **-0.0507 [-0.052, -0.0495]** | 3.3e-08 | 1.7e-06 |
| atoms×interval | **0.00625 [0.00625, 0.00625]** | 0 | 0 |
| r6×interval | **-0.00625 [-0.00625, -0.00625]** | 0 | 0 |
| atoms×r7 | 0 [0, 0] | 1 | 1 |
| atoms×r8 | 0 [0, 0] | 1 | 1 |
| r6×r7 | 0 [0, 0] | 1 | 1 |
| r6×r8 | 0 [0, 0] | 1 | 1 |
| r7×r8 | 0 [0, 0] | 1 | 1 |
| r7×interval | 0 [0, 0] | 1 | 1 |
| r8×interval | 0 [0, 0] | 1 | 1 |

Minimal component sets reaching 95 % of the full improvement (mean over seeds): `fixed+r6`, `fixed+atoms+interval`

### Component effects on `static_safe` (share decided statically safe; higher is better)

Total `all − fixed`: 0.324 [0.323, 0.325].  Shapley values add up to this total.

| component | added to fixed | removed from all (LOO) | factorial main effect | Shapley |
|---|---|---|---|---|
| atoms | 0.0216 [0.021, 0.0222] | 0 [0, 0] | 0.0123 [0.012, 0.0126] | 0.0118 [0.0115, 0.0121] |
| r6 | 0.0276 [0.027, 0.0282] | 0 [0, 0] | 0.0153 [0.015, 0.0156] | 0.0148 [0.0145, 0.0151] |
| r7 | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] |
| r8 | 0.296 [0.296, 0.297] | 0.296 [0.296, 0.297] | 0.296 [0.296, 0.297] | 0.296 [0.296, 0.297] |
| interval | 0 [0, 0] | 0 [0, 0] | 0.00152 [0.00152, 0.00152] | 0.00101 [0.00101, 0.00101] |

Two-way interactions (Yates effect, ±1 coding) — **exploratory**.  p: paired one-sample t-test over seeds; p (Holm): adjusted over all 60 interaction contrasts of this workload.  **Bold**: Holm-adjusted p < 0.05 *and* |effect| ≥ 0.001 (0.1 percentage point / 0.001 log10).  An effect identical in every seed (zero-width CI) is deterministic for this workload generator; its p = 0 says nothing about other workloads:

| pair | effect [95 % CI] | p | p (Holm) |
|---|---|---|---|
| atoms×r6 | **-0.0123 [-0.0126, -0.012]** | 3.3e-08 | 1.7e-06 |
| atoms×interval | **0.00152 [0.00152, 0.00152]** | 0 | 0 |
| r6×interval | **-0.00152 [-0.00152, -0.00152]** | 0 | 0 |
| atoms×r7 | 0 [0, 0] | 1 | 1 |
| atoms×r8 | 0 [0, 0] | 1 | 1 |
| r6×r7 | 0 [0, 0] | 1 | 1 |
| r6×r8 | 0 [0, 0] | 1 | 1 |
| r7×r8 | 0 [0, 0] | 1 | 1 |
| r7×interval | 0 [0, 0] | 1 | 1 |
| r8×interval | 0 [0, 0] | 1 | 1 |

Minimal component sets reaching 95 % of the full improvement (mean over seeds): `fixed+r6+r8`, `fixed+atoms+r8`

### Component effects on `static_violation` (share decided statically violating; higher is better)

Total `all − fixed`: 0.00715 [0.00614, 0.00816].  Shapley values add up to this total.

| component | added to fixed | removed from all (LOO) | factorial main effect | Shapley |
|---|---|---|---|---|
| atoms | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] |
| r6 | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] |
| r7 | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] |
| r8 | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] |
| interval | 0.00715 [0.00614, 0.00816] | 0.00715 [0.00614, 0.00816] | 0.00715 [0.00614, 0.00816] | 0.00715 [0.00614, 0.00816] |

Two-way interactions (Yates effect, ±1 coding) — **exploratory**.  p: paired one-sample t-test over seeds; p (Holm): adjusted over all 60 interaction contrasts of this workload.  **Bold**: Holm-adjusted p < 0.05 *and* |effect| ≥ 0.001 (0.1 percentage point / 0.001 log10).  An effect identical in every seed (zero-width CI) is deterministic for this workload generator; its p = 0 says nothing about other workloads:

| pair | effect [95 % CI] | p | p (Holm) |
|---|---|---|---|
| atoms×r6 | 0 [0, 0] | 1 | 1 |
| atoms×r7 | 0 [0, 0] | 1 | 1 |
| atoms×r8 | 0 [0, 0] | 1 | 1 |
| atoms×interval | 0 [0, 0] | 1 | 1 |
| r6×r7 | 0 [0, 0] | 1 | 1 |
| r6×r8 | 0 [0, 0] | 1 | 1 |
| r6×interval | 0 [0, 0] | 1 | 1 |
| r7×r8 | 0 [0, 0] | 1 | 1 |
| r7×interval | 0 [0, 0] | 1 | 1 |
| r8×interval | 0 [0, 0] | 1 | 1 |

Minimal component sets reaching 95 % of the full improvement (mean over seeds): `fixed+interval`

### Component effects on `log10_gmean_U_over_A` (log10 of the geometric mean of certified U / true A (A > 0); lower is better)

Total `all − fixed`: -1.23 [-1.26, -1.2].  Shapley values add up to this total.

| component | added to fixed | removed from all (LOO) | factorial main effect | Shapley |
|---|---|---|---|---|
| atoms | -0.402 [-0.44, -0.364] | -0.266 [-0.274, -0.257] | -0.343 [-0.358, -0.328] | -0.34 [-0.355, -0.325] |
| r6 | -0.335 [-0.379, -0.291] | -0.00462 [-0.00518, -0.00406] | -0.179 [-0.202, -0.156] | -0.176 [-0.199, -0.153] |
| r7 | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] |
| r8 | -0.611 [-0.627, -0.596] | -0.768 [-0.788, -0.749] | -0.694 [-0.712, -0.677] | -0.693 [-0.71, -0.676] |
| interval | -0.0365 [-0.0568, -0.0162] | 0 [0, 0] | -0.023 [-0.0357, -0.0102] | -0.0214 [-0.0333, -0.00949] |

Two-way interactions (Yates effect, ±1 coding) — **exploratory**.  p: paired one-sample t-test over seeds; p (Holm): adjusted over all 60 interaction contrasts of this workload.  **Bold**: Holm-adjusted p < 0.05 *and* |effect| ≥ 0.001 (0.1 percentage point / 0.001 log10).  An effect identical in every seed (zero-width CI) is deterministic for this workload generator; its p = 0 says nothing about other workloads:

| pair | effect [95 % CI] | p | p (Holm) |
|---|---|---|---|
| atoms×r6 | **0.147 [0.127, 0.167]** | 3.3e-05 | 0.0015 |
| atoms×r8 | **-0.0739 [-0.0766, -0.0711]** | 1.9e-07 | 9e-06 |
| r6×interval | 0.023 [0.0102, 0.0357] | 0.0075 | 0.34 |
| atoms×interval | -0.00471 [-0.00734, -0.00209] | 0.0075 | 0.34 |
| r6×r8 | **-0.00467 [-0.00498, -0.00436]** | 2e-06 | 9.4e-05 |
| atoms×r7 | 0 [0, 0] | 1 | 1 |
| r6×r7 | 0 [0, 0] | 1 | 1 |
| r7×r8 | 0 [0, 0] | 1 | 1 |
| r7×interval | 0 [0, 0] | 1 | 1 |
| r8×interval | 0 [0, 0] | 1 | 1 |

Minimal component sets reaching 95 % of the full improvement (mean over seeds): `fixed+atoms+r8`

## Workload `se-unix` — seeds [20261205, 20261206, 20261207, 20261208, 20261209] (factorial complete for 5)

### Soundness over all seeds and all configurations

| configuration group | certified_underestimations | incorrect_static_safe | incorrect_static_violation | lower_bound_overestimations | inconsistent_certificates |
|---|---|---|---|---|---|
| all 32 extended configurations | 0 | 0 | 0 | 0 | 0 |
| original | 0 | 0 | 0 | 0 | 0 |

### Named configurations: mean [95 % CI] over seeds

| configuration | static_coverage | stmt_static_decided | stmt_static_execute | static_safe | static_violation | median_U_over_A | log10_gmean_U_over_A | static_ms_median |
|---|---|---|---|---|---|---|---|---|
| original | 0.00606 [0.00606, 0.00606] | 0.025 [0.025, 0.025] | 0.025 [0.025, 0.025] | 0.00606 [0.00606, 0.00606] | 0 [0, 0] | 1.49e+03 [1.18e+03, 1.8e+03] | 3.23 [3.19, 3.28] | 1.09 [1.01, 1.17] |
| fixed | 0.0182 [0.0182, 0.0182] | 0.025 [0.025, 0.025] | 0.025 [0.025, 0.025] | 0.0182 [0.0182, 0.0182] | 0 [0, 0] | 7.1e+03 [5.04e+03, 9.15e+03] | 3.99 [3.95, 4.02] | 6.56 [6.33, 6.8] |
| fixed+atoms | 0.0342 [0.0331, 0.0352] | 0.0909 [0.0864, 0.0954] | 0.0909 [0.0864, 0.0954] | 0.0342 [0.0331, 0.0352] | 0 [0, 0] | 5.47e+03 [3.78e+03, 7.16e+03] | 3.58 [3.54, 3.61] | 6.64 [6.52, 6.77] |
| fixed+r6 | 0.0372 [0.0361, 0.0383] | 0.103 [0.0989, 0.108] | 0.103 [0.0989, 0.108] | 0.0372 [0.0361, 0.0383] | 0 [0, 0] | 4.78e+03 [3.44e+03, 6.12e+03] | 3.66 [3.61, 3.71] | 6.98 [6.59, 7.37] |
| fixed+r7 | 0.0182 [0.0182, 0.0182] | 0.025 [0.025, 0.025] | 0.025 [0.025, 0.025] | 0.0182 [0.0182, 0.0182] | 0 [0, 0] | 7.1e+03 [5.04e+03, 9.15e+03] | 3.99 [3.95, 4.02] | 6.95 [6.48, 7.42] |
| fixed+r8 | 0.298 [0.298, 0.299] | 0.025 [0.025, 0.025] | 0.025 [0.025, 0.025] | 0.298 [0.298, 0.299] | 0 [0, 0] | 1.72e+03 [1.38e+03, 2.06e+03] | 3.31 [3.27, 3.36] | 8.3 [7.6, 8.99] |
| fixed+interval | 0.0253 [0.0217, 0.029] | 0.0545 [0.0394, 0.0696] | 0.025 [0.025, 0.025] | 0.0182 [0.0182, 0.0182] | 0.00715 [0.00349, 0.0108] | 6.68e+03 [4.61e+03, 8.75e+03] | 3.95 [3.91, 3.99] | 7.34 [6.97, 7.71] |
| all-minus-atoms | 0.324 [0.321, 0.328] | 0.133 [0.117, 0.149] | 0.103 [0.0989, 0.108] | 0.317 [0.316, 0.318] | 0.00715 [0.00349, 0.0108] | 1.15e+03 [993, 1.3e+03] | 2.98 [2.94, 3.02] | 9.5 [8.78, 10.2] |
| all-minus-r6 | 0.324 [0.321, 0.328] | 0.133 [0.117, 0.149] | 0.103 [0.0989, 0.108] | 0.317 [0.316, 0.318] | 0.00715 [0.00349, 0.0108] | 714 [623, 805] | 2.69 [2.66, 2.73] | 8.83 [8.41, 9.26] |
| all-minus-r7 | 0.324 [0.321, 0.328] | 0.133 [0.117, 0.149] | 0.103 [0.0989, 0.108] | 0.317 [0.316, 0.318] | 0.00715 [0.00349, 0.0108] | 714 [623, 805] | 2.69 [2.66, 2.72] | 9.57 [9.42, 9.73] |
| all-minus-r8 | 0.0443 [0.0405, 0.0481] | 0.133 [0.117, 0.149] | 0.103 [0.0989, 0.108] | 0.0372 [0.0361, 0.0383] | 0.00715 [0.00349, 0.0108] | 4.78e+03 [3.44e+03, 6.12e+03] | 3.53 [3.48, 3.57] | 8.19 [7.86, 8.52] |
| all-minus-interval | 0.317 [0.316, 0.318] | 0.103 [0.0989, 0.108] | 0.103 [0.0989, 0.108] | 0.317 [0.316, 0.318] | 0 [0, 0] | 714 [623, 805] | 2.69 [2.66, 2.72] | 9.43 [8.97, 9.89] |
| all | 0.324 [0.321, 0.328] | 0.133 [0.117, 0.149] | 0.103 [0.0989, 0.108] | 0.317 [0.316, 0.318] | 0.00715 [0.00349, 0.0108] | 714 [623, 805] | 2.69 [2.66, 2.72] | 9.73 [9.28, 10.2] |

### Statement-level outcomes by threshold K (mean [95 % CI] over seeds)

Check-level coverage (`static_coverage` above) counts (statement, relation, K) checks.  Here the unit is the statement: for each K the invariants are "at most K rows changed" on every relation the statement can change; the statement is executed statically if every check is certified satisfied, blocked statically if any check is certified violated, and sent to shadow execution otherwise.

`original`

| outcome | K=0 | K=1 | K=10 | K=100 | K=1000 |
|---|---|---|---|---|---|
| static_execute | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 6.25 [6.25, 6.25] | 6.25 [6.25, 6.25] |
| static_block | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] |
| shadow | 100 [100, 100] | 100 [100, 100] | 100 [100, 100] | 93.8 [93.8, 93.8] | 93.8 [93.8, 93.8] |

`fixed`

| outcome | K=0 | K=1 | K=10 | K=100 | K=1000 |
|---|---|---|---|---|---|
| static_execute | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 6.25 [6.25, 6.25] | 6.25 [6.25, 6.25] |
| static_block | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] |
| shadow | 100 [100, 100] | 100 [100, 100] | 100 [100, 100] | 93.8 [93.8, 93.8] | 93.8 [93.8, 93.8] |

`all`

| outcome | K=0 | K=1 | K=10 | K=100 | K=1000 |
|---|---|---|---|---|---|
| static_execute | 0 [0, 0] | 0 [0, 0] | 10.1 [8.94, 11.3] | 11.8 [10.9, 12.6] | 29.8 [29.4, 30.3] |
| static_block | 3.56 [1.75, 5.37] | 3.56 [1.75, 5.37] | 3.56 [1.75, 5.37] | 3.56 [1.75, 5.37] | 0.5 [-0.205, 1.2] |
| shadow | 96.4 [94.6, 98.2] | 96.4 [94.6, 98.2] | 86.3 [84.3, 88.3] | 84.7 [82.7, 86.7] | 69.7 [68.6, 70.8] |

### Component effects on `static_coverage` (share of invariant checks decided statically (safe + violation); higher is better)

Total `all − fixed`: 0.306 [0.303, 0.31].  Shapley values add up to this total.

| component | added to fixed | removed from all (LOO) | factorial main effect | Shapley |
|---|---|---|---|---|
| atoms | 0.016 [0.0149, 0.0171] | 0 [0, 0] | 0.00874 [0.0082, 0.00929] | 0.00849 [0.00795, 0.00903] |
| r6 | 0.019 [0.0179, 0.0201] | 0 [0, 0] | 0.0103 [0.00971, 0.0108] | 0.01 [0.00946, 0.0105] |
| r7 | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] |
| r8 | 0.28 [0.279, 0.281] | 0.28 [0.279, 0.281] | 0.28 [0.279, 0.281] | 0.28 [0.279, 0.281] |
| interval | 0.00715 [0.00349, 0.0108] | 0.00715 [0.00349, 0.0108] | 0.00791 [0.00424, 0.0116] | 0.00766 [0.00399, 0.0113] |

Two-way interactions (Yates effect, ±1 coding) — **exploratory**.  p: paired one-sample t-test over seeds; p (Holm): adjusted over all 60 interaction contrasts of this workload.  **Bold**: Holm-adjusted p < 0.05 *and* |effect| ≥ 0.001 (0.1 percentage point / 0.001 log10).  An effect identical in every seed (zero-width CI) is deterministic for this workload generator; its p = 0 says nothing about other workloads:

| pair | effect [95 % CI] | p | p (Holm) |
|---|---|---|---|
| atoms×r6 | **-0.00874 [-0.00929, -0.0082]** | 1.5e-06 | 7.6e-05 |
| atoms×interval | 0.000758 [0.000758, 0.000758] | 0 | 0 |
| r6×interval | -0.000758 [-0.000758, -0.000758] | 0 | 0 |
| atoms×r7 | 0 [0, 0] | 1 | 1 |
| atoms×r8 | 0 [0, 0] | 1 | 1 |
| r6×r7 | 0 [0, 0] | 1 | 1 |
| r6×r8 | 0 [0, 0] | 1 | 1 |
| r7×r8 | 0 [0, 0] | 1 | 1 |
| r7×interval | 0 [0, 0] | 1 | 1 |
| r8×interval | 0 [0, 0] | 1 | 1 |

Minimal component sets reaching 95 % of the full improvement (mean over seeds): `fixed+r6+r8`, `fixed+atoms+r8`

### Component effects on `stmt_static_decided` (statement level: share of (statement, K) pairs decided without shadow (execute + block), invariant on every relation the statement can change, mean over thresholds K; higher is better)

Total `all − fixed`: 0.108 [0.0921, 0.124].  Shapley values add up to this total.

| component | added to fixed | removed from all (LOO) | factorial main effect | Shapley |
|---|---|---|---|---|
| atoms | 0.0659 [0.0614, 0.0704] | 0 [0, 0] | 0.0361 [0.0338, 0.0383] | 0.035 [0.0328, 0.0373] |
| r6 | 0.0784 [0.0739, 0.0829] | 0 [0, 0] | 0.0423 [0.0401, 0.0446] | 0.0413 [0.039, 0.0435] |
| r7 | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] |
| r8 | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] |
| interval | 0.0295 [0.0144, 0.0446] | 0.0295 [0.0144, 0.0446] | 0.0326 [0.0175, 0.0477] | 0.0316 [0.0165, 0.0467] |

Two-way interactions (Yates effect, ±1 coding) — **exploratory**.  p: paired one-sample t-test over seeds; p (Holm): adjusted over all 60 interaction contrasts of this workload.  **Bold**: Holm-adjusted p < 0.05 *and* |effect| ≥ 0.001 (0.1 percentage point / 0.001 log10).  An effect identical in every seed (zero-width CI) is deterministic for this workload generator; its p = 0 says nothing about other workloads:

| pair | effect [95 % CI] | p | p (Holm) |
|---|---|---|---|
| atoms×r6 | **-0.0361 [-0.0383, -0.0338]** | 1.5e-06 | 7.6e-05 |
| r6×interval | **-0.00313 [-0.00313, -0.00313]** | 0 | 0 |
| atoms×interval | **0.00313 [0.00313, 0.00313]** | 0 | 0 |
| atoms×r7 | 0 [0, 0] | 1 | 1 |
| atoms×r8 | 0 [0, 0] | 1 | 1 |
| r6×r7 | 0 [0, 0] | 1 | 1 |
| r6×r8 | 0 [0, 0] | 1 | 1 |
| r7×r8 | 0 [0, 0] | 1 | 1 |
| r7×interval | 0 [0, 0] | 1 | 1 |
| r8×interval | 0 [0, 0] | 1 | 1 |

Minimal component sets reaching 95 % of the full improvement (mean over seeds): `fixed+r6+interval`, `fixed+atoms+interval`

### Component effects on `stmt_static_execute` (statement level: share of (statement, K) pairs executed statically (every relevant check certified satisfied); higher is better)

Total `all − fixed`: 0.0784 [0.0739, 0.0829].  Shapley values add up to this total.

| component | added to fixed | removed from all (LOO) | factorial main effect | Shapley |
|---|---|---|---|---|
| atoms | 0.0659 [0.0614, 0.0704] | 0 [0, 0] | 0.0361 [0.0338, 0.0383] | 0.035 [0.0328, 0.0373] |
| r6 | 0.0784 [0.0739, 0.0829] | 0 [0, 0] | 0.0423 [0.0401, 0.0446] | 0.0413 [0.039, 0.0435] |
| r7 | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] |
| r8 | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] |
| interval | 0 [0, 0] | 0 [0, 0] | 0.00313 [0.00313, 0.00313] | 0.00208 [0.00208, 0.00208] |

Two-way interactions (Yates effect, ±1 coding) — **exploratory**.  p: paired one-sample t-test over seeds; p (Holm): adjusted over all 60 interaction contrasts of this workload.  **Bold**: Holm-adjusted p < 0.05 *and* |effect| ≥ 0.001 (0.1 percentage point / 0.001 log10).  An effect identical in every seed (zero-width CI) is deterministic for this workload generator; its p = 0 says nothing about other workloads:

| pair | effect [95 % CI] | p | p (Holm) |
|---|---|---|---|
| atoms×r6 | **-0.0361 [-0.0383, -0.0338]** | 1.5e-06 | 7.6e-05 |
| atoms×interval | **0.00313 [0.00313, 0.00313]** | 0 | 0 |
| r6×interval | **-0.00313 [-0.00313, -0.00313]** | 0 | 0 |
| atoms×r7 | 0 [0, 0] | 1 | 1 |
| atoms×r8 | 0 [0, 0] | 1 | 1 |
| r6×r7 | 0 [0, 0] | 1 | 1 |
| r6×r8 | 0 [0, 0] | 1 | 1 |
| r7×r8 | 0 [0, 0] | 1 | 1 |
| r7×interval | 0 [0, 0] | 1 | 1 |
| r8×interval | 0 [0, 0] | 1 | 1 |

Minimal component sets reaching 95 % of the full improvement (mean over seeds): `fixed+r6`, `fixed+atoms+interval`

### Component effects on `static_safe` (share decided statically safe; higher is better)

Total `all − fixed`: 0.299 [0.298, 0.3].  Shapley values add up to this total.

| component | added to fixed | removed from all (LOO) | factorial main effect | Shapley |
|---|---|---|---|---|
| atoms | 0.016 [0.0149, 0.0171] | 0 [0, 0] | 0.00874 [0.0082, 0.00929] | 0.00849 [0.00795, 0.00903] |
| r6 | 0.019 [0.0179, 0.0201] | 0 [0, 0] | 0.0103 [0.00971, 0.0108] | 0.01 [0.00946, 0.0105] |
| r7 | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] |
| r8 | 0.28 [0.279, 0.281] | 0.28 [0.279, 0.281] | 0.28 [0.279, 0.281] | 0.28 [0.279, 0.281] |
| interval | 0 [0, 0] | 0 [0, 0] | 0.000758 [0.000758, 0.000758] | 0.000505 [0.000505, 0.000505] |

Two-way interactions (Yates effect, ±1 coding) — **exploratory**.  p: paired one-sample t-test over seeds; p (Holm): adjusted over all 60 interaction contrasts of this workload.  **Bold**: Holm-adjusted p < 0.05 *and* |effect| ≥ 0.001 (0.1 percentage point / 0.001 log10).  An effect identical in every seed (zero-width CI) is deterministic for this workload generator; its p = 0 says nothing about other workloads:

| pair | effect [95 % CI] | p | p (Holm) |
|---|---|---|---|
| atoms×r6 | **-0.00874 [-0.00929, -0.0082]** | 1.5e-06 | 7.6e-05 |
| atoms×interval | 0.000758 [0.000758, 0.000758] | 0 | 0 |
| r6×interval | -0.000758 [-0.000758, -0.000758] | 0 | 0 |
| atoms×r7 | 0 [0, 0] | 1 | 1 |
| atoms×r8 | 0 [0, 0] | 1 | 1 |
| r6×r7 | 0 [0, 0] | 1 | 1 |
| r6×r8 | 0 [0, 0] | 1 | 1 |
| r7×r8 | 0 [0, 0] | 1 | 1 |
| r7×interval | 0 [0, 0] | 1 | 1 |
| r8×interval | 0 [0, 0] | 1 | 1 |

Minimal component sets reaching 95 % of the full improvement (mean over seeds): `fixed+r6+r8`, `fixed+atoms+r8`

### Component effects on `static_violation` (share decided statically violating; higher is better)

Total `all − fixed`: 0.00715 [0.00349, 0.0108].  Shapley values add up to this total.

| component | added to fixed | removed from all (LOO) | factorial main effect | Shapley |
|---|---|---|---|---|
| atoms | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] |
| r6 | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] |
| r7 | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] |
| r8 | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] |
| interval | 0.00715 [0.00349, 0.0108] | 0.00715 [0.00349, 0.0108] | 0.00715 [0.00349, 0.0108] | 0.00715 [0.00349, 0.0108] |

Two-way interactions (Yates effect, ±1 coding) — **exploratory**.  p: paired one-sample t-test over seeds; p (Holm): adjusted over all 60 interaction contrasts of this workload.  **Bold**: Holm-adjusted p < 0.05 *and* |effect| ≥ 0.001 (0.1 percentage point / 0.001 log10).  An effect identical in every seed (zero-width CI) is deterministic for this workload generator; its p = 0 says nothing about other workloads:

| pair | effect [95 % CI] | p | p (Holm) |
|---|---|---|---|
| atoms×r6 | 0 [0, 0] | 1 | 1 |
| atoms×r7 | 0 [0, 0] | 1 | 1 |
| atoms×r8 | 0 [0, 0] | 1 | 1 |
| atoms×interval | 0 [0, 0] | 1 | 1 |
| r6×r7 | 0 [0, 0] | 1 | 1 |
| r6×r8 | 0 [0, 0] | 1 | 1 |
| r6×interval | 0 [0, 0] | 1 | 1 |
| r7×r8 | 0 [0, 0] | 1 | 1 |
| r7×interval | 0 [0, 0] | 1 | 1 |
| r8×interval | 0 [0, 0] | 1 | 1 |

Minimal component sets reaching 95 % of the full improvement (mean over seeds): `fixed+interval`

### Component effects on `log10_gmean_U_over_A` (log10 of the geometric mean of certified U / true A (A > 0); lower is better)

Total `all − fixed`: -1.3 [-1.33, -1.26].  Shapley values add up to this total.

| component | added to fixed | removed from all (LOO) | factorial main effect | Shapley |
|---|---|---|---|---|
| atoms | -0.41 [-0.458, -0.362] | -0.29 [-0.298, -0.283] | -0.353 [-0.375, -0.332] | -0.352 [-0.374, -0.331] |
| r6 | -0.326 [-0.38, -0.271] | -0.00426 [-0.00469, -0.00383] | -0.168 [-0.196, -0.141] | -0.167 [-0.195, -0.14] |
| r7 | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] |
| r8 | -0.676 [-0.693, -0.658] | -0.838 [-0.86, -0.816] | -0.758 [-0.778, -0.738] | -0.757 [-0.777, -0.738] |
| interval | -0.0351 [-0.0478, -0.0224] | 0 [0, 0] | -0.0198 [-0.027, -0.0126] | -0.0191 [-0.0259, -0.0122] |

Two-way interactions (Yates effect, ±1 coding) — **exploratory**.  p: paired one-sample t-test over seeds; p (Holm): adjusted over all 60 interaction contrasts of this workload.  **Bold**: Holm-adjusted p < 0.05 *and* |effect| ≥ 0.001 (0.1 percentage point / 0.001 log10).  An effect identical in every seed (zero-width CI) is deterministic for this workload generator; its p = 0 says nothing about other workloads:

| pair | effect [95 % CI] | p | p (Holm) |
|---|---|---|---|
| atoms×r6 | **0.142 [0.117, 0.167]** | 9.9e-05 | 0.0046 |
| atoms×r8 | **-0.0799 [-0.083, -0.0769]** | 2e-07 | 1.1e-05 |
| r6×interval | 0.0198 [0.0126, 0.027] | 0.0016 | 0.07 |
| atoms×interval | -0.00224 [-0.00305, -0.00143] | 0.0016 | 0.07 |
| r6×r8 | -0.00116 [-0.00156, -0.000752] | 0.0014 | 0.063 |
| atoms×r7 | 0 [0, 0] | 1 | 1 |
| r6×r7 | 0 [0, 0] | 1 | 1 |
| r7×r8 | 0 [0, 0] | 1 | 1 |
| r7×interval | 0 [0, 0] | 1 | 1 |
| r8×interval | 0 [0, 0] | 1 | 1 |

Minimal component sets reaching 95 % of the full improvement (mean over seeds): `fixed+atoms+r8`

## Workload `se-superuser` — seeds [20261205, 20261206, 20261207, 20261208, 20261209] (factorial complete for 5)

### Soundness over all seeds and all configurations

| configuration group | certified_underestimations | incorrect_static_safe | incorrect_static_violation | lower_bound_overestimations | inconsistent_certificates |
|---|---|---|---|---|---|
| all 32 extended configurations | 0 | 0 | 0 | 0 | 0 |
| original | 0 | 0 | 0 | 0 | 0 |

### Named configurations: mean [95 % CI] over seeds

| configuration | static_coverage | stmt_static_decided | stmt_static_execute | static_safe | static_violation | median_U_over_A | log10_gmean_U_over_A | static_ms_median |
|---|---|---|---|---|---|---|---|---|
| original | 0.00606 [0.00606, 0.00606] | 0.025 [0.025, 0.025] | 0.025 [0.025, 0.025] | 0.00606 [0.00606, 0.00606] | 0 [0, 0] | 1.75e+03 [1.51e+03, 2e+03] | 3.36 [3.34, 3.39] | 1.09 [1.03, 1.14] |
| fixed | 0.0182 [0.0182, 0.0182] | 0.025 [0.025, 0.025] | 0.025 [0.025, 0.025] | 0.0182 [0.0182, 0.0182] | 0 [0, 0] | 1.01e+04 [8.99e+03, 1.12e+04] | 4.15 [4.13, 4.17] | 6.39 [5.99, 6.8] |
| fixed+atoms | 0.0322 [0.032, 0.0324] | 0.083 [0.0822, 0.0838] | 0.083 [0.0822, 0.0838] | 0.0322 [0.032, 0.0324] | 0 [0, 0] | 7.48e+03 [6.97e+03, 7.99e+03] | 3.72 [3.67, 3.77] | 6.75 [6.46, 7.03] |
| fixed+r6 | 0.0353 [0.0351, 0.0355] | 0.0955 [0.0947, 0.0963] | 0.0955 [0.0947, 0.0963] | 0.0353 [0.0351, 0.0355] | 0 [0, 0] | 6.85e+03 [6.39e+03, 7.3e+03] | 3.78 [3.72, 3.84] | 6.85 [6.58, 7.12] |
| fixed+r7 | 0.0182 [0.0182, 0.0182] | 0.025 [0.025, 0.025] | 0.025 [0.025, 0.025] | 0.0182 [0.0182, 0.0182] | 0 [0, 0] | 1.01e+04 [8.99e+03, 1.12e+04] | 4.15 [4.13, 4.17] | 6.7 [6.36, 7.04] |
| fixed+r8 | 0.291 [0.291, 0.292] | 0.025 [0.025, 0.025] | 0.025 [0.025, 0.025] | 0.291 [0.291, 0.292] | 0 [0, 0] | 1.93e+03 [1.86e+03, 2e+03] | 3.44 [3.42, 3.46] | 8.19 [7.99, 8.4] |
| fixed+interval | 0.0253 [0.0228, 0.0278] | 0.0544 [0.0442, 0.0645] | 0.025 [0.025, 0.025] | 0.0182 [0.0182, 0.0182] | 0.00712 [0.00466, 0.00958] | 8.49e+03 [7.68e+03, 9.3e+03] | 4.09 [4.05, 4.13] | 7.47 [7.15, 7.79] |
| all-minus-atoms | 0.316 [0.313, 0.319] | 0.125 [0.114, 0.135] | 0.0955 [0.0947, 0.0963] | 0.309 [0.308, 0.309] | 0.00712 [0.00466, 0.00958] | 1.15e+03 [1.01e+03, 1.3e+03] | 3.06 [3.01, 3.12] | 9.62 [9.21, 10] |
| all-minus-r6 | 0.316 [0.313, 0.319] | 0.125 [0.114, 0.135] | 0.0955 [0.0947, 0.0963] | 0.309 [0.308, 0.309] | 0.00712 [0.00466, 0.00958] | 825 [701, 948] | 2.77 [2.72, 2.82] | 9.38 [8.93, 9.84] |
| all-minus-r7 | 0.316 [0.313, 0.319] | 0.125 [0.114, 0.135] | 0.0955 [0.0947, 0.0963] | 0.309 [0.308, 0.309] | 0.00712 [0.00466, 0.00958] | 825 [701, 948] | 2.77 [2.72, 2.81] | 9.52 [9.07, 9.97] |
| all-minus-r8 | 0.0424 [0.0399, 0.0449] | 0.125 [0.114, 0.135] | 0.0955 [0.0947, 0.0963] | 0.0353 [0.0351, 0.0355] | 0.00712 [0.00466, 0.00958] | 6.85e+03 [6.39e+03, 7.3e+03] | 3.64 [3.58, 3.7] | 8.11 [7.75, 8.46] |
| all-minus-interval | 0.309 [0.308, 0.309] | 0.0955 [0.0947, 0.0963] | 0.0955 [0.0947, 0.0963] | 0.309 [0.308, 0.309] | 0 [0, 0] | 825 [701, 948] | 2.77 [2.72, 2.81] | 9.21 [8.6, 9.81] |
| all | 0.316 [0.313, 0.319] | 0.125 [0.114, 0.135] | 0.0955 [0.0947, 0.0963] | 0.309 [0.308, 0.309] | 0.00712 [0.00466, 0.00958] | 825 [701, 948] | 2.77 [2.72, 2.81] | 9.71 [9.08, 10.3] |

### Statement-level outcomes by threshold K (mean [95 % CI] over seeds)

Check-level coverage (`static_coverage` above) counts (statement, relation, K) checks.  Here the unit is the statement: for each K the invariants are "at most K rows changed" on every relation the statement can change; the statement is executed statically if every check is certified satisfied, blocked statically if any check is certified violated, and sent to shadow execution otherwise.

`original`

| outcome | K=0 | K=1 | K=10 | K=100 | K=1000 |
|---|---|---|---|---|---|
| static_execute | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 6.25 [6.25, 6.25] | 6.25 [6.25, 6.25] |
| static_block | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] |
| shadow | 100 [100, 100] | 100 [100, 100] | 100 [100, 100] | 93.8 [93.8, 93.8] | 93.8 [93.8, 93.8] |

`fixed`

| outcome | K=0 | K=1 | K=10 | K=100 | K=1000 |
|---|---|---|---|---|---|
| static_execute | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 6.25 [6.25, 6.25] | 6.25 [6.25, 6.25] |
| static_block | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] |
| shadow | 100 [100, 100] | 100 [100, 100] | 100 [100, 100] | 93.8 [93.8, 93.8] | 93.8 [93.8, 93.8] |

`all`

| outcome | K=0 | K=1 | K=10 | K=100 | K=1000 |
|---|---|---|---|---|---|
| static_execute | 0 [0, 0] | 0 [0, 0] | 8.06 [7.32, 8.81] | 10.6 [10.2, 11] | 29.1 [28.6, 29.5] |
| static_block | 3.44 [2.24, 4.63] | 3.44 [2.24, 4.63] | 3.44 [2.24, 4.63] | 3.44 [2.24, 4.63] | 0.938 [0.462, 1.41] |
| shadow | 96.6 [95.4, 97.8] | 96.6 [95.4, 97.8] | 88.5 [86.8, 90.2] | 85.9 [84.9, 86.9] | 70 [69.1, 70.9] |

### Component effects on `static_coverage` (share of invariant checks decided statically (safe + violation); higher is better)

Total `all − fixed`: 0.298 [0.295, 0.3].  Shapley values add up to this total.

| component | added to fixed | removed from all (LOO) | factorial main effect | Shapley |
|---|---|---|---|---|
| atoms | 0.0141 [0.0139, 0.0143] | 0 [0, 0] | 0.00779 [0.00768, 0.00789] | 0.00754 [0.00743, 0.00764] |
| r6 | 0.0171 [0.0169, 0.0173] | 0 [0, 0] | 0.0093 [0.0092, 0.00941] | 0.00905 [0.00895, 0.00915] |
| r7 | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] |
| r8 | 0.273 [0.273, 0.274] | 0.273 [0.273, 0.274] | 0.273 [0.273, 0.274] | 0.273 [0.273, 0.274] |
| interval | 0.00712 [0.00466, 0.00958] | 0.00712 [0.00466, 0.00958] | 0.00788 [0.00542, 0.0103] | 0.00763 [0.00516, 0.0101] |

Two-way interactions (Yates effect, ±1 coding) — **exploratory**.  p: paired one-sample t-test over seeds; p (Holm): adjusted over all 60 interaction contrasts of this workload.  **Bold**: Holm-adjusted p < 0.05 *and* |effect| ≥ 0.001 (0.1 percentage point / 0.001 log10).  An effect identical in every seed (zero-width CI) is deterministic for this workload generator; its p = 0 says nothing about other workloads:

| pair | effect [95 % CI] | p | p (Holm) |
|---|---|---|---|
| atoms×r6 | **-0.00779 [-0.00789, -0.00768]** | 3.1e-09 | 1.6e-07 |
| atoms×interval | 0.000758 [0.000758, 0.000758] | 0 | 0 |
| r6×interval | -0.000758 [-0.000758, -0.000758] | 0 | 0 |
| atoms×r7 | 0 [0, 0] | 1 | 1 |
| atoms×r8 | 0 [0, 0] | 1 | 1 |
| r6×r7 | 0 [0, 0] | 1 | 1 |
| r6×r8 | 0 [0, 0] | 1 | 1 |
| r7×r8 | 0 [0, 0] | 1 | 1 |
| r7×interval | 0 [0, 0] | 1 | 1 |
| r8×interval | 0 [0, 0] | 1 | 1 |

Minimal component sets reaching 95 % of the full improvement (mean over seeds): `fixed+r6+r8`, `fixed+atoms+r8`

### Component effects on `stmt_static_decided` (statement level: share of (statement, K) pairs decided without shadow (execute + block), invariant on every relation the statement can change, mean over thresholds K; higher is better)

Total `all − fixed`: 0.0999 [0.0894, 0.11].  Shapley values add up to this total.

| component | added to fixed | removed from all (LOO) | factorial main effect | Shapley |
|---|---|---|---|---|
| atoms | 0.058 [0.0572, 0.0588] | 0 [0, 0] | 0.0321 [0.0317, 0.0325] | 0.0311 [0.0307, 0.0315] |
| r6 | 0.0705 [0.0697, 0.0713] | 0 [0, 0] | 0.0384 [0.038, 0.0388] | 0.0373 [0.0369, 0.0378] |
| r7 | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] |
| r8 | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] |
| interval | 0.0294 [0.0192, 0.0395] | 0.0294 [0.0192, 0.0395] | 0.0325 [0.0223, 0.0427] | 0.0315 [0.0213, 0.0416] |

Two-way interactions (Yates effect, ±1 coding) — **exploratory**.  p: paired one-sample t-test over seeds; p (Holm): adjusted over all 60 interaction contrasts of this workload.  **Bold**: Holm-adjusted p < 0.05 *and* |effect| ≥ 0.001 (0.1 percentage point / 0.001 log10).  An effect identical in every seed (zero-width CI) is deterministic for this workload generator; its p = 0 says nothing about other workloads:

| pair | effect [95 % CI] | p | p (Holm) |
|---|---|---|---|
| atoms×r6 | **-0.0321 [-0.0325, -0.0317]** | 3.1e-09 | 1.6e-07 |
| atoms×interval | **0.00313 [0.00313, 0.00313]** | 0 | 0 |
| r6×interval | **-0.00313 [-0.00313, -0.00313]** | 0 | 0 |
| atoms×r7 | 0 [0, 0] | 1 | 1 |
| atoms×r8 | 0 [0, 0] | 1 | 1 |
| r6×r7 | 0 [0, 0] | 1 | 1 |
| r6×r8 | 0 [0, 0] | 1 | 1 |
| r7×r8 | 0 [0, 0] | 1 | 1 |
| r7×interval | 0 [0, 0] | 1 | 1 |
| r8×interval | 0 [0, 0] | 1 | 1 |

Minimal component sets reaching 95 % of the full improvement (mean over seeds): `fixed+r6+interval`, `fixed+atoms+interval`

### Component effects on `stmt_static_execute` (statement level: share of (statement, K) pairs executed statically (every relevant check certified satisfied); higher is better)

Total `all − fixed`: 0.0705 [0.0697, 0.0713].  Shapley values add up to this total.

| component | added to fixed | removed from all (LOO) | factorial main effect | Shapley |
|---|---|---|---|---|
| atoms | 0.058 [0.0572, 0.0588] | 0 [0, 0] | 0.0321 [0.0317, 0.0325] | 0.0311 [0.0307, 0.0315] |
| r6 | 0.0705 [0.0697, 0.0713] | 0 [0, 0] | 0.0384 [0.038, 0.0388] | 0.0373 [0.0369, 0.0378] |
| r7 | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] |
| r8 | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] |
| interval | 0 [0, 0] | 0 [0, 0] | 0.00313 [0.00313, 0.00313] | 0.00208 [0.00208, 0.00208] |

Two-way interactions (Yates effect, ±1 coding) — **exploratory**.  p: paired one-sample t-test over seeds; p (Holm): adjusted over all 60 interaction contrasts of this workload.  **Bold**: Holm-adjusted p < 0.05 *and* |effect| ≥ 0.001 (0.1 percentage point / 0.001 log10).  An effect identical in every seed (zero-width CI) is deterministic for this workload generator; its p = 0 says nothing about other workloads:

| pair | effect [95 % CI] | p | p (Holm) |
|---|---|---|---|
| atoms×r6 | **-0.0321 [-0.0325, -0.0317]** | 3.1e-09 | 1.6e-07 |
| atoms×interval | **0.00313 [0.00313, 0.00313]** | 0 | 0 |
| r6×interval | **-0.00313 [-0.00313, -0.00313]** | 0 | 0 |
| atoms×r7 | 0 [0, 0] | 1 | 1 |
| atoms×r8 | 0 [0, 0] | 1 | 1 |
| r6×r7 | 0 [0, 0] | 1 | 1 |
| r6×r8 | 0 [0, 0] | 1 | 1 |
| r7×r8 | 0 [0, 0] | 1 | 1 |
| r7×interval | 0 [0, 0] | 1 | 1 |
| r8×interval | 0 [0, 0] | 1 | 1 |

Minimal component sets reaching 95 % of the full improvement (mean over seeds): `fixed+r6`, `fixed+atoms+interval`

### Component effects on `static_safe` (share decided statically safe; higher is better)

Total `all − fixed`: 0.29 [0.29, 0.291].  Shapley values add up to this total.

| component | added to fixed | removed from all (LOO) | factorial main effect | Shapley |
|---|---|---|---|---|
| atoms | 0.0141 [0.0139, 0.0143] | 0 [0, 0] | 0.00779 [0.00768, 0.00789] | 0.00754 [0.00743, 0.00764] |
| r6 | 0.0171 [0.0169, 0.0173] | 0 [0, 0] | 0.0093 [0.0092, 0.00941] | 0.00905 [0.00895, 0.00915] |
| r7 | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] |
| r8 | 0.273 [0.273, 0.274] | 0.273 [0.273, 0.274] | 0.273 [0.273, 0.274] | 0.273 [0.273, 0.274] |
| interval | 0 [0, 0] | 0 [0, 0] | 0.000758 [0.000758, 0.000758] | 0.000505 [0.000505, 0.000505] |

Two-way interactions (Yates effect, ±1 coding) — **exploratory**.  p: paired one-sample t-test over seeds; p (Holm): adjusted over all 60 interaction contrasts of this workload.  **Bold**: Holm-adjusted p < 0.05 *and* |effect| ≥ 0.001 (0.1 percentage point / 0.001 log10).  An effect identical in every seed (zero-width CI) is deterministic for this workload generator; its p = 0 says nothing about other workloads:

| pair | effect [95 % CI] | p | p (Holm) |
|---|---|---|---|
| atoms×r6 | **-0.00779 [-0.00789, -0.00768]** | 3.1e-09 | 1.6e-07 |
| atoms×interval | 0.000758 [0.000758, 0.000758] | 0 | 0 |
| r6×interval | -0.000758 [-0.000758, -0.000758] | 0 | 0 |
| atoms×r7 | 0 [0, 0] | 1 | 1 |
| atoms×r8 | 0 [0, 0] | 1 | 1 |
| r6×r7 | 0 [0, 0] | 1 | 1 |
| r6×r8 | 0 [0, 0] | 1 | 1 |
| r7×r8 | 0 [0, 0] | 1 | 1 |
| r7×interval | 0 [0, 0] | 1 | 1 |
| r8×interval | 0 [0, 0] | 1 | 1 |

Minimal component sets reaching 95 % of the full improvement (mean over seeds): `fixed+r6+r8`, `fixed+atoms+r8`

### Component effects on `static_violation` (share decided statically violating; higher is better)

Total `all − fixed`: 0.00712 [0.00466, 0.00958].  Shapley values add up to this total.

| component | added to fixed | removed from all (LOO) | factorial main effect | Shapley |
|---|---|---|---|---|
| atoms | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] |
| r6 | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] |
| r7 | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] |
| r8 | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] |
| interval | 0.00712 [0.00466, 0.00958] | 0.00712 [0.00466, 0.00958] | 0.00712 [0.00466, 0.00958] | 0.00712 [0.00466, 0.00958] |

Two-way interactions (Yates effect, ±1 coding) — **exploratory**.  p: paired one-sample t-test over seeds; p (Holm): adjusted over all 60 interaction contrasts of this workload.  **Bold**: Holm-adjusted p < 0.05 *and* |effect| ≥ 0.001 (0.1 percentage point / 0.001 log10).  An effect identical in every seed (zero-width CI) is deterministic for this workload generator; its p = 0 says nothing about other workloads:

| pair | effect [95 % CI] | p | p (Holm) |
|---|---|---|---|
| atoms×r6 | 0 [0, 0] | 1 | 1 |
| atoms×r7 | 0 [0, 0] | 1 | 1 |
| atoms×r8 | 0 [0, 0] | 1 | 1 |
| atoms×interval | 0 [0, 0] | 1 | 1 |
| r6×r7 | 0 [0, 0] | 1 | 1 |
| r6×r8 | 0 [0, 0] | 1 | 1 |
| r6×interval | 0 [0, 0] | 1 | 1 |
| r7×r8 | 0 [0, 0] | 1 | 1 |
| r7×interval | 0 [0, 0] | 1 | 1 |
| r8×interval | 0 [0, 0] | 1 | 1 |

Minimal component sets reaching 95 % of the full improvement (mean over seeds): `fixed+interval`

### Component effects on `log10_gmean_U_over_A` (log10 of the geometric mean of certified U / true A (A > 0); lower is better)

Total `all − fixed`: -1.38 [-1.42, -1.35].  Shapley values add up to this total.

| component | added to fixed | removed from all (LOO) | factorial main effect | Shapley |
|---|---|---|---|---|
| atoms | -0.428 [-0.463, -0.392] | -0.299 [-0.308, -0.29] | -0.369 [-0.384, -0.353] | -0.367 [-0.382, -0.351] |
| r6 | -0.371 [-0.416, -0.326] | -0.00535 [-0.00569, -0.00502] | -0.193 [-0.217, -0.17] | -0.192 [-0.215, -0.168] |
| r7 | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] |
| r8 | -0.709 [-0.723, -0.694] | -0.876 [-0.895, -0.856] | -0.794 [-0.811, -0.776] | -0.793 [-0.81, -0.776] |
| interval | -0.0599 [-0.0812, -0.0387] | 0 [0, 0] | -0.0338 [-0.0459, -0.0218] | -0.0326 [-0.0441, -0.021] |

Two-way interactions (Yates effect, ±1 coding) — **exploratory**.  p: paired one-sample t-test over seeds; p (Holm): adjusted over all 60 interaction contrasts of this workload.  **Bold**: Holm-adjusted p < 0.05 *and* |effect| ≥ 0.001 (0.1 percentage point / 0.001 log10).  An effect identical in every seed (zero-width CI) is deterministic for this workload generator; its p = 0 says nothing about other workloads:

| pair | effect [95 % CI] | p | p (Holm) |
|---|---|---|---|
| atoms×r6 | **0.15 [0.132, 0.169]** | 2.4e-05 | 0.0011 |
| atoms×r8 | **-0.0821 [-0.0847, -0.0795]** | 1e-07 | 4.8e-06 |
| r6×interval | 0.0338 [0.0218, 0.0459] | 0.0014 | 0.065 |
| atoms×interval | -0.00387 [-0.00524, -0.00249] | 0.0014 | 0.065 |
| r6×r8 | **-0.00148 [-0.00164, -0.00132]** | 1.3e-05 | 0.00063 |
| atoms×r7 | 0 [0, 0] | 1 | 1 |
| r6×r7 | 0 [0, 0] | 1 | 1 |
| r7×r8 | 0 [0, 0] | 1 | 1 |
| r7×interval | 0 [0, 0] | 1 | 1 |
| r8×interval | 0 [0, 0] | 1 | 1 |

Minimal component sets reaching 95 % of the full improvement (mean over seeds): `fixed+atoms+r6+r8`, `fixed+atoms+r8+interval`

## Workload `imdb` — seeds [20261205, 20261206] (factorial complete for 2)

### Soundness over all seeds and all configurations

| configuration group | certified_underestimations | incorrect_static_safe | incorrect_static_violation | lower_bound_overestimations | inconsistent_certificates |
|---|---|---|---|---|---|
| all 32 extended configurations | 0 | 0 | 0 | 0 | 0 |
| original | 0 | 0 | 0 | 0 | 0 |

### Named configurations: mean [95 % CI] over seeds

| configuration | static_coverage | stmt_static_decided | stmt_static_execute | static_safe | static_violation | median_U_over_A | log10_gmean_U_over_A | static_ms_median |
|---|---|---|---|---|---|---|---|---|
| original | 0.00937 [0.00937, 0.00937] | 0.0375 [0.0375, 0.0375] | 0.0375 [0.0375, 0.0375] | 0.00937 [0.00937, 0.00937] | 0 [0, 0] | 1.43e+03 [737, 2.12e+03] | 3.32 [2.97, 3.68] | 0.763 [0.49, 1.04] |
| fixed | 0.0781 [0.0781, 0.0781] | 0.0375 [0.0375, 0.0375] | 0.0375 [0.0375, 0.0375] | 0.0781 [0.0781, 0.0781] | 0 [0, 0] | 1.43e+03 [737, 2.12e+03] | 3.32 [2.97, 3.68] | 3.7 [1.23, 6.17] |
| fixed+atoms | 0.0835 [0.0805, 0.0865] | 0.0553 [0.0196, 0.091] | 0.0553 [0.0196, 0.091] | 0.0835 [0.0805, 0.0865] | 0 [0, 0] | 773 [-983, 2.53e+03] | 3.04 [2.76, 3.32] | 4.23 [2.39, 6.07] |
| fixed+r6 | 0.0898 [0.0868, 0.0927] | 0.0803 [0.0446, 0.116] | 0.0803 [0.0446, 0.116] | 0.0898 [0.0868, 0.0927] | 0 [0, 0] | 87.2 [0.213, 174] | 2.56 [2.47, 2.66] | 4.37 [3.35, 5.4] |
| fixed+r7 | 0.0781 [0.0781, 0.0781] | 0.0375 [0.0375, 0.0375] | 0.0375 [0.0375, 0.0375] | 0.0781 [0.0781, 0.0781] | 0 [0, 0] | 1.43e+03 [737, 2.12e+03] | 3.32 [2.97, 3.68] | 4.27 [-1.61, 10.2] |
| fixed+r8 | 0.157 [0.152, 0.162] | 0.0375 [0.0375, 0.0375] | 0.0375 [0.0375, 0.0375] | 0.157 [0.152, 0.162] | 0 [0, 0] | 1.43e+03 [737, 2.12e+03] | 3.32 [2.96, 3.68] | 4.6 [0.991, 8.2] |
| fixed+interval | 0.0828 [0.0729, 0.0927] | 0.0563 [0.0165, 0.096] | 0.05 [0.05, 0.05] | 0.0813 [0.0813, 0.0813] | 0.00156 [-0.00836, 0.0115] | 1.01e+03 [236, 1.78e+03] | 2.96 [2.94, 2.98] | 4.69 [-2.58, 12] |
| all-minus-atoms | 0.172 [0.16, 0.184] | 0.0866 [0.0111, 0.162] | 0.0803 [0.0446, 0.116] | 0.17 [0.149, 0.192] | 0.00156 [-0.00836, 0.0115] | 87.2 [0.213, 174] | 2.56 [2.47, 2.66] | 4.12 [0.399, 7.85] |
| all-minus-r6 | 0.172 [0.16, 0.184] | 0.0866 [0.0111, 0.162] | 0.0803 [0.0446, 0.116] | 0.17 [0.149, 0.192] | 0.00156 [-0.00836, 0.0115] | 204 [-529, 937] | 2.63 [2.55, 2.72] | 4.62 [-1.65, 10.9] |
| all-minus-r7 | 0.172 [0.16, 0.184] | 0.0866 [0.0111, 0.162] | 0.0803 [0.0446, 0.116] | 0.17 [0.149, 0.192] | 0.00156 [-0.00836, 0.0115] | 87.2 [0.213, 174] | 2.5 [2.4, 2.6] | 4.76 [-3.48, 13] |
| all-minus-r8 | 0.0913 [0.0844, 0.0983] | 0.0866 [0.0111, 0.162] | 0.0803 [0.0446, 0.116] | 0.0898 [0.0868, 0.0927] | 0.00156 [-0.00836, 0.0115] | 87.2 [0.213, 174] | 2.5 [2.4, 2.6] | 4.51 [2.58, 6.43] |
| all-minus-interval | 0.17 [0.149, 0.192] | 0.0803 [0.0446, 0.116] | 0.0803 [0.0446, 0.116] | 0.17 [0.149, 0.192] | 0 [0, 0] | 87.2 [0.213, 174] | 2.5 [2.4, 2.6] | 4.14 [1.91, 6.38] |
| all | 0.172 [0.16, 0.184] | 0.0866 [0.0111, 0.162] | 0.0803 [0.0446, 0.116] | 0.17 [0.149, 0.192] | 0.00156 [-0.00836, 0.0115] | 87.2 [0.213, 174] | 2.5 [2.4, 2.6] | 4.5 [1.76, 7.23] |

### Statement-level outcomes by threshold K (mean [95 % CI] over seeds)

Check-level coverage (`static_coverage` above) counts (statement, relation, K) checks.  Here the unit is the statement: for each K the invariants are "at most K rows changed" on every relation the statement can change; the statement is executed statically if every check is certified satisfied, blocked statically if any check is certified violated, and sent to shadow execution otherwise.

`original`

| outcome | K=0 | K=1 | K=10 | K=100 | K=1000 |
|---|---|---|---|---|---|
| static_execute | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 6.25 [6.25, 6.25] | 12.5 [12.5, 12.5] |
| static_block | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] |
| shadow | 100 [100, 100] | 100 [100, 100] | 100 [100, 100] | 93.8 [93.8, 93.8] | 87.5 [87.5, 87.5] |

`fixed`

| outcome | K=0 | K=1 | K=10 | K=100 | K=1000 |
|---|---|---|---|---|---|
| static_execute | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 6.25 [6.25, 6.25] | 12.5 [12.5, 12.5] |
| static_block | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] |
| shadow | 100 [100, 100] | 100 [100, 100] | 100 [100, 100] | 93.8 [93.8, 93.8] | 87.5 [87.5, 87.5] |

`all`

| outcome | K=0 | K=1 | K=10 | K=100 | K=1000 |
|---|---|---|---|---|---|
| static_execute | 0.156 [-1.83, 2.14] | 0.625 [-3.35, 4.6] | 0.625 [-3.35, 4.6] | 19.4 [15.4, 23.3] | 19.4 [15.4, 23.3] |
| static_block | 0.625 [-3.35, 4.6] | 0.625 [-3.35, 4.6] | 0.625 [-3.35, 4.6] | 0.625 [-3.35, 4.6] | 0.625 [-3.35, 4.6] |
| shadow | 99.2 [93.3, 105] | 98.8 [90.8, 107] | 98.8 [90.8, 107] | 80 [72.1, 87.9] | 80 [72.1, 87.9] |

### Component effects on `static_coverage` (share of invariant checks decided statically (safe + violation); higher is better)

Total `all − fixed`: 0.0939 [0.082, 0.106].  Shapley values add up to this total.

| component | added to fixed | removed from all (LOO) | factorial main effect | Shapley |
|---|---|---|---|---|
| atoms | 0.00539 [0.00241, 0.00837] | 0 [0, 0] | 0.00395 [-0.0035, 0.0114] | 0.00353 [-0.00193, 0.00899] |
| r6 | 0.0116 [0.00866, 0.0146] | 0 [0, 0] | 0.00707 [-0.000375, 0.0145] | 0.00665 [0.00119, 0.0121] |
| r7 | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] |
| r8 | 0.0788 [0.0739, 0.0838] | 0.0807 [0.0618, 0.0996] | 0.0802 [0.0673, 0.0931] | 0.0801 [0.0692, 0.091] |
| interval | 0.00469 [-0.00524, 0.0146] | 0.00156 [-0.00836, 0.0115] | 0.00391 [-0.00602, 0.0138] | 0.00365 [-0.00628, 0.0136] |

Two-way interactions (Yates effect, ±1 coding) — **exploratory**.  p: paired one-sample t-test over seeds; p (Holm): adjusted over all 60 interaction contrasts of this workload.  **Bold**: Holm-adjusted p < 0.05 *and* |effect| ≥ 0.001 (0.1 percentage point / 0.001 log10).  An effect identical in every seed (zero-width CI) is deterministic for this workload generator; its p = 0 says nothing about other workloads:

| pair | effect [95 % CI] | p | p (Holm) |
|---|---|---|---|
| atoms×r6 | -0.00395 [-0.0114, 0.0035] | 0.094 | 1 |
| r6×interval | **-0.00234 [-0.00234, -0.00234]** | 0 | 0 |
| atoms×interval | 0.000781 [0.000781, 0.000781] | 0 | 0 |
| atoms×r8 | 0.000469 [-0.00549, 0.00642] | 0.5 | 1 |
| r6×r8 | 0.000469 [-0.00549, 0.00642] | 0.5 | 1 |
| atoms×r7 | 0 [0, 0] | 1 | 1 |
| r6×r7 | 0 [0, 0] | 1 | 1 |
| r7×r8 | 0 [0, 0] | 1 | 1 |
| r7×interval | 0 [0, 0] | 1 | 1 |
| r8×interval | 0 [0, 0] | 1 | 1 |

Minimal component sets reaching 95 % of the full improvement (mean over seeds): `fixed+r6+r8`, `fixed+atoms+r8+interval`

### Component effects on `stmt_static_decided` (statement level: share of (statement, K) pairs decided without shadow (execute + block), invariant on every relation the statement can change, mean over thresholds K; higher is better)

Total `all − fixed`: 0.0491 [-0.0264, 0.125].  Shapley values add up to this total.

| component | added to fixed | removed from all (LOO) | factorial main effect | Shapley |
|---|---|---|---|---|
| atoms | 0.0178 [-0.0179, 0.0535] | 0 [0, 0] | 0.012 [-0.00584, 0.0299] | 0.011 [-0.00688, 0.0289] |
| r6 | 0.0428 [0.00708, 0.0785] | 0 [0, 0] | 0.0245 [0.00666, 0.0424] | 0.0235 [0.00562, 0.0414] |
| r7 | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] |
| r8 | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] |
| interval | 0.0188 [-0.021, 0.0585] | 0.00625 [-0.0335, 0.046] | 0.0156 [-0.0241, 0.0553] | 0.0146 [-0.0251, 0.0543] |

Two-way interactions (Yates effect, ±1 coding) — **exploratory**.  p: paired one-sample t-test over seeds; p (Holm): adjusted over all 60 interaction contrasts of this workload.  **Bold**: Holm-adjusted p < 0.05 *and* |effect| ≥ 0.001 (0.1 percentage point / 0.001 log10).  An effect identical in every seed (zero-width CI) is deterministic for this workload generator; its p = 0 says nothing about other workloads:

| pair | effect [95 % CI] | p | p (Holm) |
|---|---|---|---|
| atoms×r6 | -0.012 [-0.0299, 0.00584] | 0.074 | 1 |
| r6×interval | **-0.00938 [-0.00938, -0.00938]** | 0 | 0 |
| atoms×interval | **0.00312 [0.00312, 0.00312]** | 0 | 0 |
| atoms×r7 | 0 [0, 0] | 1 | 1 |
| atoms×r8 | 0 [0, 0] | 1 | 1 |
| r6×r7 | 0 [0, 0] | 1 | 1 |
| r6×r8 | 0 [0, 0] | 1 | 1 |
| r7×r8 | 0 [0, 0] | 1 | 1 |
| r7×interval | 0 [0, 0] | 1 | 1 |
| r8×interval | 0 [0, 0] | 1 | 1 |

Minimal component sets reaching 95 % of the full improvement (mean over seeds): `fixed+r6+interval`, `fixed+atoms+interval`

### Component effects on `stmt_static_execute` (statement level: share of (statement, K) pairs executed statically (every relevant check certified satisfied); higher is better)

Total `all − fixed`: 0.0428 [0.00708, 0.0785].  Shapley values add up to this total.

| component | added to fixed | removed from all (LOO) | factorial main effect | Shapley |
|---|---|---|---|---|
| atoms | 0.0178 [-0.0179, 0.0535] | 0 [0, 0] | 0.012 [-0.00584, 0.0299] | 0.011 [-0.00688, 0.0289] |
| r6 | 0.0428 [0.00708, 0.0785] | 0 [0, 0] | 0.0245 [0.00666, 0.0424] | 0.0235 [0.00562, 0.0414] |
| r7 | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] |
| r8 | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] |
| interval | 0.0125 [0.0125, 0.0125] | 0 [0, 0] | 0.00937 [0.00937, 0.00937] | 0.00833 [0.00833, 0.00833] |

Two-way interactions (Yates effect, ±1 coding) — **exploratory**.  p: paired one-sample t-test over seeds; p (Holm): adjusted over all 60 interaction contrasts of this workload.  **Bold**: Holm-adjusted p < 0.05 *and* |effect| ≥ 0.001 (0.1 percentage point / 0.001 log10).  An effect identical in every seed (zero-width CI) is deterministic for this workload generator; its p = 0 says nothing about other workloads:

| pair | effect [95 % CI] | p | p (Holm) |
|---|---|---|---|
| atoms×r6 | -0.012 [-0.0299, 0.00584] | 0.074 | 1 |
| r6×interval | **-0.00937 [-0.00937, -0.00937]** | 0 | 0 |
| atoms×interval | **0.00313 [0.00313, 0.00313]** | 0 | 0 |
| atoms×r7 | 0 [0, 0] | 1 | 1 |
| atoms×r8 | 0 [0, 0] | 1 | 1 |
| r6×r7 | 0 [0, 0] | 1 | 1 |
| r6×r8 | 0 [0, 0] | 1 | 1 |
| r7×r8 | 0 [0, 0] | 1 | 1 |
| r7×interval | 0 [0, 0] | 1 | 1 |
| r8×interval | 0 [0, 0] | 1 | 1 |

Minimal component sets reaching 95 % of the full improvement (mean over seeds): `fixed+r6`, `fixed+atoms+interval`

### Component effects on `static_safe` (share decided statically safe; higher is better)

Total `all − fixed`: 0.0923 [0.0705, 0.114].  Shapley values add up to this total.

| component | added to fixed | removed from all (LOO) | factorial main effect | Shapley |
|---|---|---|---|---|
| atoms | 0.00539 [0.00241, 0.00837] | 0 [0, 0] | 0.00395 [-0.0035, 0.0114] | 0.00353 [-0.00193, 0.00899] |
| r6 | 0.0116 [0.00866, 0.0146] | 0 [0, 0] | 0.00707 [-0.000375, 0.0145] | 0.00665 [0.00119, 0.0121] |
| r7 | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] |
| r8 | 0.0788 [0.0739, 0.0838] | 0.0807 [0.0618, 0.0996] | 0.0802 [0.0673, 0.0931] | 0.0801 [0.0692, 0.091] |
| interval | 0.00313 [0.00313, 0.00313] | 0 [0, 0] | 0.00234 [0.00234, 0.00234] | 0.00208 [0.00208, 0.00208] |

Two-way interactions (Yates effect, ±1 coding) — **exploratory**.  p: paired one-sample t-test over seeds; p (Holm): adjusted over all 60 interaction contrasts of this workload.  **Bold**: Holm-adjusted p < 0.05 *and* |effect| ≥ 0.001 (0.1 percentage point / 0.001 log10).  An effect identical in every seed (zero-width CI) is deterministic for this workload generator; its p = 0 says nothing about other workloads:

| pair | effect [95 % CI] | p | p (Holm) |
|---|---|---|---|
| atoms×r6 | -0.00395 [-0.0114, 0.0035] | 0.094 | 1 |
| r6×interval | **-0.00234 [-0.00234, -0.00234]** | 0 | 0 |
| atoms×interval | 0.000781 [0.000781, 0.000781] | 0 | 0 |
| r6×r8 | 0.000469 [-0.00549, 0.00642] | 0.5 | 1 |
| atoms×r8 | 0.000469 [-0.00549, 0.00642] | 0.5 | 1 |
| atoms×r7 | 0 [0, 0] | 1 | 1 |
| r6×r7 | 0 [0, 0] | 1 | 1 |
| r7×r8 | 0 [0, 0] | 1 | 1 |
| r7×interval | 0 [0, 0] | 1 | 1 |
| r8×interval | 0 [0, 0] | 1 | 1 |

Minimal component sets reaching 95 % of the full improvement (mean over seeds): `fixed+r6+r8`, `fixed+atoms+r8+interval`

### Component effects on `static_violation` (share decided statically violating; higher is better)

Total `all − fixed`: 0.00156 [-0.00836, 0.0115].  Shapley values add up to this total.

| component | added to fixed | removed from all (LOO) | factorial main effect | Shapley |
|---|---|---|---|---|
| atoms | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] |
| r6 | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] |
| r7 | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] |
| r8 | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] |
| interval | 0.00156 [-0.00836, 0.0115] | 0.00156 [-0.00836, 0.0115] | 0.00156 [-0.00836, 0.0115] | 0.00156 [-0.00836, 0.0115] |

Two-way interactions (Yates effect, ±1 coding) — **exploratory**.  p: paired one-sample t-test over seeds; p (Holm): adjusted over all 60 interaction contrasts of this workload.  **Bold**: Holm-adjusted p < 0.05 *and* |effect| ≥ 0.001 (0.1 percentage point / 0.001 log10).  An effect identical in every seed (zero-width CI) is deterministic for this workload generator; its p = 0 says nothing about other workloads:

| pair | effect [95 % CI] | p | p (Holm) |
|---|---|---|---|
| atoms×r6 | 0 [0, 0] | 1 | 1 |
| atoms×r7 | 0 [0, 0] | 1 | 1 |
| atoms×r8 | 0 [0, 0] | 1 | 1 |
| atoms×interval | 0 [0, 0] | 1 | 1 |
| r6×r7 | 0 [0, 0] | 1 | 1 |
| r6×r8 | 0 [0, 0] | 1 | 1 |
| r6×interval | 0 [0, 0] | 1 | 1 |
| r7×r8 | 0 [0, 0] | 1 | 1 |
| r7×interval | 0 [0, 0] | 1 | 1 |
| r8×interval | 0 [0, 0] | 1 | 1 |

Minimal component sets reaching 95 % of the full improvement (mean over seeds): `fixed+interval`

### Component effects on `log10_gmean_U_over_A` (log10 of the geometric mean of certified U / true A (A > 0); lower is better)

Total `all − fixed`: -0.822 [-1.28, -0.37].  Shapley values add up to this total.

| component | added to fixed | removed from all (LOO) | factorial main effect | Shapley |
|---|---|---|---|---|
| atoms | -0.283 [-0.356, -0.21] | -0.0619 [-0.0701, -0.0537] | -0.183 [-0.233, -0.132] | -0.179 [-0.226, -0.132] |
| r6 | -0.76 [-1.21, -0.316] | -0.131 [-0.145, -0.116] | -0.456 [-0.695, -0.216] | -0.452 [-0.688, -0.216] |
| r7 | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] |
| r8 | -0.0034 [-0.007, 0.000194] | -0.000133 [-0.000379, 0.000113] | -0.00131 [-0.00275, 0.000131] | -0.00146 [-0.00306, 0.000138] |
| interval | -0.365 [-0.694, -0.0361] | 0 [0, 0] | -0.193 [-0.367, -0.0191] | -0.19 [-0.36, -0.0187] |

Two-way interactions (Yates effect, ±1 coding) — **exploratory**.  p: paired one-sample t-test over seeds; p (Holm): adjusted over all 60 interaction contrasts of this workload.  **Bold**: Holm-adjusted p < 0.05 *and* |effect| ≥ 0.001 (0.1 percentage point / 0.001 log10).  An effect identical in every seed (zero-width CI) is deterministic for this workload generator; its p = 0 says nothing about other workloads:

| pair | effect [95 % CI] | p | p (Holm) |
|---|---|---|---|
| r6×interval | 0.193 [0.0191, 0.367] | 0.045 | 1 |
| atoms×r6 | 0.121 [0.0783, 0.163] | 0.018 | 0.91 |
| atoms×interval | -0.0105 [-0.0199, -0.00104] | 0.045 | 1 |
| r6×r8 | 0.00118 [-1.74e-05, 0.00237] | 0.051 | 1 |
| atoms×r8 | 0.000459 [-2.29e-05, 0.00094] | 0.052 | 1 |
| atoms×r7 | 0 [0, 0] | 1 | 1 |
| r6×r7 | 0 [0, 0] | 1 | 1 |
| r7×r8 | 0 [0, 0] | 1 | 1 |
| r7×interval | 0 [0, 0] | 1 | 1 |
| r8×interval | 0 [0, 0] | 1 | 1 |

Minimal component sets reaching 95 % of the full improvement (mean over seeds): `fixed+atoms+r6`

