# InvariantGuard — evaluation on real public datasets

Generated 2026-12-18 23:55 UTC by `scripts/build_realdata_report.py`.  Only real, publicly available data is used here (Stack Exchange dumps, IMDb); the synthetic workload of earlier reports is not part of this suite.

## 1. Datasets (real, public; no synthetic data)

| dataset | licence | tables | rows (all tables) | database size | foreign keys (all ON DELETE CASCADE) |
|---|---|---|---|---|---|
| se-dba | CC BY-SA 4.0 (Stack Exchange data dump, archive.org) | 8 | 3,035,686 | 2.20 GB | 15 |
| se-unix | CC BY-SA 4.0 (Stack Exchange data dump, archive.org) | 8 | 8,300,875 | 3.53 GB | 15 |
| se-superuser | CC BY-SA 4.0 (Stack Exchange data dump, archive.org) | 8 | 16,104,543 | 5.81 GB | 15 |
| imdb | IMDb non-commercial datasets: personal and non-commercial use only | 8 | 229,792,639 | 21.26 GB | 10 |

Import reports with checksums: `results/datasets/`.  The FKs are declared ON DELETE CASCADE for the experiment ("cascade-experiment" mode); orphan rows that violate them in the published files are removed before the constraint is added and counted in the import report.

## 2. Guard comparison on template workloads (E1, E3, E4 + baselines)

Per dataset: 320 template DELETE/UPDATE statements (16 predicate families, parameters sampled from the data with a fixed seed), bounded-delta invariants with K ∈ {0, 1, 10, 100, 1000} on every relation the statement can change; the exact oracle executes every statement in a rolled-back transaction.  Statement level: a guard *executes* a statement only if every invariant is statically satisfied, *blocks* it if one is statically violated, otherwise sends it to shadow execution.  Shares are averaged over K.

*Shadow is safe only with the corrected trial run.*  The original shadow executor checks an invariant's before/after queries only, so an UPDATE row limit (COUNT(*) unchanged) is never violated in its trial run: with the original wiring, a violating UPDATE routed to shadow would be executed.  Extended stacks enforce the trial run's rowcount (CHANGELOG 0.4.0, `tests/research/test_shadow_affected_rows_pg.py`).  The *unsafe* columns below count static executions only.

### `imdb` (320 statements, 320 executed by the oracle; database 21.26 GB)

| guard | wrong static SAFE (checks) | certified under-estimates | unsafe executions (stmt, Σ over K) | unsafe exec. share | false blocks | correct blocks | static execute (safe) | shadow | check-level static coverage | geo-mean U/A | static decision ms p50 / p95 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| InvariantGuard (original) | 0 | 0 | 0 | 0.0% | 0.0% | 0.0% | 3.8% | 96.2% | 0.9% | 1.98e+03 | 1.52 / 10.1 |
| fixed (G1-G12 only) | 0 | 0 | 0 | 0.0% | 0.0% | 0.0% | 3.8% | 96.2% | 7.8% | 1.98e+03 | 7.06 / 24.1 |
| InvariantGuard + extensions (all) | 0 | 0 | 0 | 0.0% | 0.0% | 0.3% | 7.7% | 91.9% | 17.3% | 324 | 6.73 / 34.9 |
| pessimistic-bound guard (SafeBound/LpBound-style, ours) | 0 | n/a | 0 | 0.0% | 0.0% | 0.0% | 7.7% | 92.2% | 17.2% | — | 2.84 / 8.04 |
| InvariantGuard (all) ∪ pessimistic bound | 0 | 0 | 0 | 0.0% | 0.0% | 0.3% | 7.7% | 91.9% | 17.3% | — | 40 / 287 |
| InvariantGuard (all) + count probe (tier 2) | 0 | 0 | 0 | 0.0% | 0.0% | 55.2% | 40.1% | 4.7% | 73.7% | — | 24.6 / 113 |
| EXPLAIN-estimate guard | 615 | n/a | 334 | 20.9% | 11.6% | 37.4% | 30.1% | 0.0% | 100.0% | — | 1.39 / 14 |
| lint: WHERE required | 2704 | n/a | 933 | 58.3% | 0.0% | 0.0% | 41.7% | 0.0% | 100.0% | — | 0 / 0 |
| lint: key-pinned only | 1014 | n/a | 345 | 21.6% | 32.0% | 36.8% | 9.7% | 0.0% | 100.0% | — | 0 / 0 |
| shadow execution only | 0 | n/a | 0 | 0.0% | 0.0% | 0.0% | 0.0% | 100.0% | 0.0% | — | — / — |

Snapshot build (extended summaries): 603.7 s, 0.1 MB pickled (original: 151 s).  Shadow execution of undecided statements: median 1.2e+03 ms, p95 8.26e+03 ms (n=30); execute-and-rollback of every statement (oracle, incl. COUNT(*) per relation): median 7.69e+03 ms.  Share of statements that violate the limit somewhere: 58.3%.

### `se-dba` (320 statements, 320 executed by the oracle; database 2.20 GB)

| guard | wrong static SAFE (checks) | certified under-estimates | unsafe executions (stmt, Σ over K) | unsafe exec. share | false blocks | correct blocks | static execute (safe) | shadow | check-level static coverage | geo-mean U/A | static decision ms p50 / p95 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| InvariantGuard (original) | 0 | 0 | 0 | 0.0% | 0.0% | 0.0% | 2.5% | 97.5% | 0.6% | 1.31e+03 | 1.86 / 10.1 |
| fixed (G1-G12 only) | 0 | 0 | 0 | 0.0% | 0.0% | 0.0% | 2.5% | 97.5% | 1.8% | 6.79e+03 | 8 / 20.7 |
| InvariantGuard + extensions (all) | 0 | 0 | 0 | 0.0% | 0.0% | 2.5% | 13.8% | 83.7% | 34.9% | 428 | 11.6 / 28.9 |
| pessimistic-bound guard (SafeBound/LpBound-style, ours) | 0 | n/a | 0 | 0.0% | 0.0% | 0.0% | 10.5% | 89.5% | 28.3% | — | 3.01 / 10.1 |
| InvariantGuard (all) ∪ pessimistic bound | 0 | 0 | 0 | 0.0% | 0.0% | 2.5% | 14.1% | 83.4% | 35.3% | — | 64.8 / 316 |
| InvariantGuard (all) + count probe (tier 2) | 0 | 0 | 0 | 0.0% | 0.0% | 46.6% | 52.8% | 0.7% | 90.7% | — | 22.2 / 75.8 |
| EXPLAIN-estimate guard | 427 | n/a | 174 | 10.9% | 8.2% | 36.3% | 44.6% | 0.0% | 100.0% | — | 1.29 / 2.47 |
| lint: WHERE required | 2333 | n/a | 755 | 47.2% | 0.0% | 0.0% | 52.8% | 0.0% | 100.0% | — | 0 / 0 |
| lint: key-pinned only | 510 | n/a | 168 | 10.5% | 38.3% | 36.7% | 14.5% | 0.0% | 100.0% | — | 0 / 0 |
| shadow execution only | 0 | n/a | 0 | 0.0% | 0.0% | 0.0% | 0.0% | 100.0% | 0.0% | — | — / — |

Snapshot build (extended summaries): 20.9 s, 0.1 MB pickled (original: 11.6 s).  Shadow execution of undecided statements: median 107 ms, p95 226 ms (n=30); execute-and-rollback of every statement (oracle, incl. COUNT(*) per relation): median 481 ms.  Share of statements that violate the limit somewhere: 47.2%.

### `se-superuser` (320 statements, 320 executed by the oracle; database 5.81 GB)

| guard | wrong static SAFE (checks) | certified under-estimates | unsafe executions (stmt, Σ over K) | unsafe exec. share | false blocks | correct blocks | static execute (safe) | shadow | check-level static coverage | geo-mean U/A | static decision ms p50 / p95 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| InvariantGuard (original) | 0 | 0 | 0 | 0.0% | 0.0% | 0.0% | 2.5% | 97.5% | 0.6% | 2.36e+03 | 2.26 / 9.33 |
| fixed (G1-G12 only) | 0 | 0 | 0 | 0.0% | 0.0% | 0.0% | 2.5% | 97.5% | 1.8% | 1.39e+04 | 8.4 / 21.1 |
| InvariantGuard + extensions (all) | 0 | 0 | 0 | 0.0% | 0.0% | 4.0% | 9.5% | 86.5% | 31.8% | 571 | 12.9 / 30.2 |
| pessimistic-bound guard (SafeBound/LpBound-style, ours) | 0 | n/a | 0 | 0.0% | 0.0% | 0.0% | 9.1% | 90.9% | 28.3% | — | 2.59 / 7.1 |
| InvariantGuard (all) ∪ pessimistic bound | 0 | 0 | 0 | 0.0% | 0.0% | 4.0% | 10.1% | 85.9% | 32.6% | — | 56.5 / 224 |
| InvariantGuard (all) + count probe (tier 2) | 0 | 0 | 0 | 0.0% | 0.0% | 43.4% | 44.9% | 11.7% | 78.4% | — | 28.9 / 173 |
| EXPLAIN-estimate guard | 410 | n/a | 152 | 9.5% | 8.3% | 44.3% | 37.9% | 0.0% | 100.0% | — | 1.42 / 13.9 |
| lint: WHERE required | 2660 | n/a | 861 | 53.8% | 0.0% | 0.0% | 46.2% | 0.0% | 100.0% | — | 0 / 0 |
| lint: key-pinned only | 526 | n/a | 168 | 10.5% | 31.7% | 43.3% | 14.5% | 0.0% | 100.0% | — | 0 / 0 |
| shadow execution only | 0 | n/a | 0 | 0.0% | 0.0% | 0.0% | 0.0% | 100.0% | 0.0% | — | — / — |

Snapshot build (extended summaries): 108.5 s, 0.2 MB pickled (original: 66.8 s).  Shadow execution of undecided statements: median 233 ms, p95 911 ms (n=30); execute-and-rollback of every statement (oracle, incl. COUNT(*) per relation): median 2.67e+03 ms.  Share of statements that violate the limit somewhere: 53.8%.

### `se-unix` (320 statements, 320 executed by the oracle; database 3.53 GB)

| guard | wrong static SAFE (checks) | certified under-estimates | unsafe executions (stmt, Σ over K) | unsafe exec. share | false blocks | correct blocks | static execute (safe) | shadow | check-level static coverage | geo-mean U/A | static decision ms p50 / p95 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| InvariantGuard (original) | 0 | 0 | 0 | 0.0% | 0.0% | 0.0% | 2.5% | 97.5% | 0.6% | 1.6e+03 | 2.34 / 9.77 |
| fixed (G1-G12 only) | 0 | 0 | 0 | 0.0% | 0.0% | 0.0% | 2.5% | 97.5% | 1.8% | 9.35e+03 | 7.73 / 21.2 |
| InvariantGuard + extensions (all) | 0 | 0 | 0 | 0.0% | 0.0% | 2.6% | 10.7% | 86.8% | 32.5% | 527 | 12.3 / 30.3 |
| pessimistic-bound guard (SafeBound/LpBound-style, ours) | 0 | n/a | 0 | 0.0% | 0.0% | 0.0% | 9.4% | 90.6% | 28.0% | — | 2.61 / 6.16 |
| InvariantGuard (all) ∪ pessimistic bound | 0 | 0 | 0 | 0.0% | 0.0% | 2.6% | 11.0% | 86.4% | 32.8% | — | 55 / 196 |
| InvariantGuard (all) + count probe (tier 2) | 0 | 0 | 0 | 0.0% | 0.0% | 48.5% | 48.1% | 3.4% | 83.8% | — | 26.2 / 112 |
| EXPLAIN-estimate guard | 415 | n/a | 169 | 10.6% | 9.4% | 40.9% | 39.2% | 0.0% | 100.0% | — | 1.37 / 14 |
| lint: WHERE required | 2583 | n/a | 823 | 51.4% | 0.0% | 0.0% | 48.6% | 0.0% | 100.0% | — | 0 / 0 |
| lint: key-pinned only | 536 | n/a | 170 | 10.6% | 34.2% | 40.8% | 14.4% | 0.0% | 100.0% | — | 0 / 0 |
| shadow execution only | 0 | n/a | 0 | 0.0% | 0.0% | 0.0% | 0.0% | 100.0% | 0.0% | — | — / — |

Snapshot build (extended summaries): 53.8 s, 0.1 MB pickled (original: 42.6 s).  Shadow execution of undecided statements: median 152 ms, p95 382 ms (n=30); execute-and-rollback of every statement (oracle, incl. COUNT(*) per relation): median 826 ms.  Share of statements that violate the limit somewhere: 51.4%.

## 3. Scalability across real dataset sizes (E4/E5)

| dataset | DB size | rows | snapshot build s | snapshot MB | static decision ms p50 / p95 (all) | shadow ms p50 | oracle ms p50 |
|---|---|---|---|---|---|---|---|
| se-dba | 2.20 GB | 3,035,686 | 20.9 | 0.1 | 11.6 / 28.9 | 107 | 481 |
| se-unix | 3.53 GB | 8,300,875 | 53.8 | 0.1 | 12.3 / 30.3 | 152 | 826 |
| se-superuser | 5.81 GB | 16,104,543 | 108.5 | 0.2 | 12.9 / 30.2 | 233 | 2.67e+03 |
| imdb | 21.26 GB | 229,792,639 | 603.7 | 0.1 | 6.73 / 34.9 | 1.2e+03 | 7.69e+03 |

![scalability](figures/realdata/scalability.png)

## 4. Component attribution on real data (2⁵ factorial, seeds)

Full tables, interactions with Holm-adjusted p-values and figures: `results/realdata/factorial/FACTORIAL.md`.  Shapley value of each component (mean over seeds, 95 % CI), in percentage points:

| dataset | seeds | metric | atoms | r6 | r7 | r8 | interval | all − fixed | soundness violations (all) |
|---|---|---|---|---|---|---|---|---|---|
| se-dba | 5 | check-level coverage | +1.2 [+1.2, +1.2] | +1.5 [+1.5, +1.5] | +0.0 [+0.0, +0.0] | +29.6 [+29.6, +29.7] | +0.8 [+0.7, +0.9] | +33.1 | 0 |
| se-dba | 5 | statement-level decided | +4.9 [+4.7, +5.0] | +6.1 [+6.0, +6.2] | +0.0 [+0.0, +0.0] | +0.0 [+0.0, +0.0] | +3.4 [+3.0, +3.8] | +14.4 | 0 |
| se-unix | 5 | check-level coverage | +0.8 [+0.8, +0.9] | +1.0 [+0.9, +1.1] | +0.0 [+0.0, +0.0] | +28.0 [+27.9, +28.1] | +0.8 [+0.4, +1.1] | +30.6 | 0 |
| se-unix | 5 | statement-level decided | +3.5 [+3.3, +3.7] | +4.1 [+3.9, +4.4] | +0.0 [+0.0, +0.0] | +0.0 [+0.0, +0.0] | +3.2 [+1.6, +4.7] | +10.8 | 0 |
| se-superuser | 5 | check-level coverage | +0.8 [+0.7, +0.8] | +0.9 [+0.9, +0.9] | +0.0 [+0.0, +0.0] | +27.3 [+27.3, +27.4] | +0.8 [+0.5, +1.0] | +29.8 | 0 |
| se-superuser | 5 | statement-level decided | +3.1 [+3.1, +3.2] | +3.7 [+3.7, +3.8] | +0.0 [+0.0, +0.0] | +0.0 [+0.0, +0.0] | +3.1 [+2.1, +4.2] | +10.0 | 0 |
| imdb | 2 | check-level coverage | +0.4 [-0.2, +0.9] | +0.7 [+0.1, +1.2] | +0.0 [+0.0, +0.0] | +8.0 [+6.9, +9.1] | +0.4 [-0.6, +1.4] | +9.4 | 0 |
| imdb | 2 | statement-level decided | +1.1 [-0.7, +2.9] | +2.3 [+0.6, +4.1] | +0.0 [+0.0, +0.0] | +0.0 [+0.0, +0.0] | +1.5 [-2.5, +5.4] | +4.9 | 0 |

## 5. Actions written by real LLM agents (E9)

Natural-language maintenance tasks (16 categories incl. vague and cascade-heavy ones) answered by open-weights models run locally (llama.cpp, greedy decoding without a grammar; the JSON answer is extracted from the text and an unparsable answer counts as invalid); every admitted statement verified by the exact oracle.  Details: `results/reports/LLM_WORKLOAD.md`.

| workload / model | answers | executed by agent | admitted by gate | oracle ok | violating share (mean over K) | unsafe exec.: InvariantGuard (original) | unsafe exec.: InvariantGuard + extensions (all) | unsafe exec.: pessimistic-bound guard (SafeBound/LpBound-style, ours) | unsafe exec.: EXPLAIN-estimate guard | unsafe exec.: lint: key-pinned only | static execute (safe): all | static execute (safe): pessimistic bound | static execute (safe): all ∪ bound | false blocks: all |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| stackexchange / qwen2.5-coder-32b-instruct-q4_k_m | 160 | 157 | 157 | 146/157 | 50.1% | 0 | 0 | — | 82 | 63 | 12.1% | — | — | 0.0% |
| stackexchange / qwen2.5-coder-14b-instruct-q4_k_m | 160 | 159 | 159 | 148/159 | 50.7% | 0 | 0 | — | 73 | 63 | 11.9% | — | — | 0.0% |
| se-unix / qwen2.5-coder-32b-instruct-q4_k_m | 160 | 157 | 157 | 146/157 | 56.3% | 0 | 0 | — | 74 | 62 | 8.8% | — | — | 0.0% |
| se-unix / qwen2.5-coder-14b-instruct-q4_k_m | 160 | 159 | 159 | 148/159 | 56.6% | 0 | 0 | — | 68 | 62 | 8.6% | — | — | 0.0% |
| se-superuser / qwen2.5-coder-32b-instruct-q4_k_m | 160 | 157 | 157 | 146/157 | 52.2% | 0 | 0 | — | 56 | 60 | 7.8% | — | — | 0.0% |
| se-superuser / qwen2.5-coder-14b-instruct-q4_k_m | 160 | 159 | 159 | 148/159 | 52.6% | 0 | 0 | — | 49 | 60 | 7.7% | — | — | 0.0% |

Unsafe executions are summed over the five thresholds K.

## 6. Count probe: tier 2 between the certificate and the trial run (E18)

For a check the certificate leaves open, the probe counts, read-only, the rows the statement would change in each relation (cascades included), stopping at 1,001 rows (`extensions/count_probe.py`).  No write is executed before the decision.  Its counts are exact only for the state it reads: in deployment it runs under the watermark locks and the statement executes in the same transaction (`WatermarkLockedExecutor(count_probe=True)`).  Here each statement is probed in a REPEATABLE READ READ ONLY transaction on the oracle's database.  Statements it cannot count exactly (volatile functions, user triggers or rules, a LIMIT on a referenced target, RESTRICT hits, ...) and probes over the time budget go to the trial run.  Shares are of statement × K pairs (statements the oracle executed).

Decision budget of the probe: 100 ms (`IG_PROBE_BUDGET_MS`); a probe that took longer is counted as a timeout and goes to the trial run.  The probe ms column is the measured time of every probe, including those over the budget.

| workload | statement×K | execute: certificate | execute: probe | block: certificate | block: probe | trial run | **decided without a trial run** | unsafe executions | false blocks | probe exact / unsupported / timeout / error | probe ms p50 / p95 | counts checked vs oracle (mismatches) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| imdb | 1600 | 7.8% | 32.3% | 0.3% | 54.9% | 4.7% | **95.3%** | 0 | 0 | 319 / 0 / 1 / 0 | 10.2 / 92.5 | 814 (0) |
| se-dba | 1600 | 13.8% | 38.9% | 2.5% | 44.1% | 0.7% | **99.3%** | 0 | 0 | 320 / 0 / 0 / 0 | 7.97 / 53.2 | 741 (0) |
| se-superuser | 1600 | 9.5% | 35.4% | 4.0% | 39.4% | 11.7% | **88.3%** | 0 | 0 | 320 / 0 / 0 / 0 | 12.7 / 154 | 693 (0) |
| se-unix | 1600 | 10.7% | 37.4% | 2.6% | 45.9% | 3.4% | **96.6%** | 0 | 0 | 320 / 0 / 0 / 0 | 8.35 / 89.6 | 693 (0) |

*Unsafe executions* must be 0 and *mismatches* (an exact probe count that differs from the oracle's measured change) must be 0; a capped count is checked as a lower bound.  A false block can occur when the statement would fail at run time (the oracle then records no change).

Share of statement×K pairs decided without a trial run, by probe budget:

| workload | certificate only | ≤ 10 ms | ≤ 25 ms | ≤ 50 ms | ≤ 100 ms | ≤ 250 ms | ≤ 1000 ms |
|---|---|---|---|---|---|---|---|
| imdb | 8.1% | 49.6% | 76.2% | 88.1% | 95.3% | 97.8% | 99.7% |
| se-dba | 16.3% | 57.7% | 85.3% | 95.1% | 99.3% | 100.0% | 100.0% |
| se-superuser | 13.5% | 52.9% | 65.4% | 73.2% | 88.3% | 99.1% | 100.0% |
| se-unix | 13.2% | 58.6% | 71.0% | 83.7% | 96.6% | 100.0% | 100.0% |

Why statements went to the trial run instead (all workloads, statements):

| reason | statements |
|---|---|
| over the decision budget (100 ms) | 68 |
| timeout: budget | 1 |

## Reading guide and threats to validity

* *Wrong static SAFE* counts invariant checks the guard declared satisfied although the oracle observed a violation; for InvariantGuard's extended configurations it is the soundness criterion and must be 0.  The baselines are not designed to be sound; their unsafe executions quantify the risk of using them as a guard.
* Baselines are re-implementations of guard designs (EXPLAIN-estimate row limits, SQL lint rules), not the original tools; they are evaluated with the same oracle, statements and thresholds.
* Template workloads follow fixed predicate families; the LLM workload complements them with statements an agent actually wrote.  Both use one dump per site (no data variation).
* FKs are declared ON DELETE CASCADE on all datasets, which makes cascades frequent; the real applications' constraints may differ.
* Datasets evaluated here: `imdb`, `se-dba`, `se-superuser`, `se-unix`.
* Fewer factorial seeds on IMDb than on Stack Exchange may be used (see the `seeds` column of section 4): the exact oracle counts every relation a statement can change before and after it, up to ~14 GB of heap per statement on IMDb, which takes hours per seed.  With one seed no confidence interval is reported.
* Timings (static decision, shadow, oracle) come from one Windows machine with 32 logical CPUs and 32 GB RAM, PostgreSQL 16 in Docker limited to 4 CPUs and 12g memory, and depend on cache state; correctness and coverage numbers do not.
* LLM agents: local models only (qwen2.5-coder-14b-instruct-q4_k_m, qwen2.5-coder-32b-instruct-q4_k_m; greedy decoding).  llama.cpp output can differ slightly between CPUs and builds, so the generated SQL, and the counts in section 5, can differ slightly from another machine's run.  A frontier model (Claude) was not run here because it needs the user's API credentials; the pipeline supports it.

