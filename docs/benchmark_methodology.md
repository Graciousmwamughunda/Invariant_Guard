# Benchmark methodology

## Workloads

| name | source | what it is | used for |
|---|---|---|---|
| `synthetic-<rows>` | generated (`experiments/research/workloads.py`) | schema `synth`: skewed/correlated/NULL-bearing `items`; cascade graph with a chain (`accounts → orders → lines`), a shortcut diamond (`accounts → orders → audit`, `accounts → audit`), a self-referencing forest (`tree`), a composite FK (`cparent → cchild`), a `SET NULL` edge. Built server-side by deterministic formulas. 60 % single-table statements in 7 predicate families, 40 % cascade/insert statements in 9 families. | E1–E5, E6, E8 |
| `stackexchange-dba` | **real data**: official Stack Exchange data dump, dba.stackexchange.com (archive.org item `stackexchange`, CC BY-SA), imported by `scripts/import_stackexchange.py` | 8 tables, 3.04 M rows; documented references with the experiment `ON DELETE` actions (`datasets/stackexchange/SCHEMA_MAPPING.md`); 16 statement families with literals sampled from the data | E1–E5, E8 |
| `tpce` | official EGen output (manual licensed download) | spec schema (33 tables, NO ACTION FKs) | **not run** — EGen not available in the build environment |
| IG-Bench v3 | original benchmark (`datasets/ig_bench/releases/ig_bench_v3.jsonl`, 455 evaluatable scenarios, 5 fixtures) | end-to-end decisions through the original Experiment 1 runner | ablations of the decision pipeline |
| E7 | `acct` table, 1000 rows | concurrency schedules | E7 |

Synthetic data is always labelled `synthetic`; nothing synthetic is called TPC-E.

## Oracle

`extensions/oracle.py::run_oracle`: `BEGIN`; `count(*)` of every relation
reachable from the target by FK (catalog recursive query); `SAVEPOINT`;
execute; `count(*)` again; `ROLLBACK`.  Deleted/inserted rows per relation and
the statement rowcount are the ground truth.  It never reads optimizer
statistics and shares no code with the providers.  Statements that fail
(e.g. `RESTRICT`) are recorded with `success = false`.

## Metrics

* **E1** certified under-estimate: `certified ∧ U < A_total`; per-relation
  under-estimate: `U_R < A_R` for any relation; lower over-estimate:
  `lower_certified ∧ L > A`; inconsistent certificates; incorrect static safe:
  analyzer `SATISFIED` while the oracle shows the invariant violated;
  incorrect static violation: `VIOLATED` while the oracle succeeded and the
  invariant held.  Decisions are evaluated for bounded-delta invariants on the
  target **and every FK-reachable relation**, thresholds {0, 1, 10, 100, 1000}
  (UPDATE: `max_affected_rows` on the target).
* **E2** `U/A` for certified bounds with `A > 0` (median, mean, p90, p95, p99,
  worst, fraction exact); `A = 0` reported separately (how often `U = 0`).
  Per-family tables expose the hard cases.
* **E3** share of invariant checks decided statically (safe / violation) vs.
  sent to shadow; bound certification status counts by fail reason.
* **E4** certificate construction, watermark check, compile, static analysis
  per statement (sum over its invariant checks), snapshot creation, shadow
  execution (original `ShadowExecutor`, sampled on undecided statements),
  oracle execute-and-rollback.  Median/p95/p99.
* **E5** pickled certificate size, Python RSS delta during snapshot
  construction and peak, PostgreSQL container memory (`docker stats`), database
  size (`pg_database_size`), dataset import sizes and durations.
* **E6** E1/E2/E4/E5 at growing synthetic sizes (100 k, 1 M, 10 M items; 50 M
  optional) with a free-disk check before each size.
* **E7** see `experiments/research/concurrency.py`.
* **E8** ablations `original, fixed, fixed+atoms, fixed+r6, fixed+r7,
  fixed+r8, fixed+interval, all`.  `fixed` = original rules with the
  soundness gaps closed; each `fixed+X` adds one extension; `all` = everything.

## Reproducibility

Seeds: workloads `20261205`, E7 `7`, IG-Bench runner `1729`.  Every raw file
has a `.metadata.json` with git commit, Python/PostgreSQL versions, settings,
CPU/RAM, snapshot summary and timings.  `results/reports/RESULTS.md` lists
SHA-256 prefixes of all result files.

## Measured sizes (this environment)

| item | size |
|---|---|
| dba.stackexchange.com download | 319,345,462 bytes (`.7z`) |
| dba.stackexchange.com in PostgreSQL | ~1.27 GB with indexes; import 104 s |
| synthetic 100 k / 1 M items | 23 MB / 154 MB database |
| stackoverflow.com (not imported) | compressed tables 34 GB without PostHistory (38 GB more with it); expect ~10× when uncompressed and loaded |

## Threats to validity

* The synthetic workload is designed to exercise the rules; its numbers are
  not representative of real workloads.  The Stack Exchange workload is real
  data with a *modified* schema (experiment cascade actions).
* Statement families are fixed by us; other predicate shapes may behave
  differently.
* Latencies were measured on a 4-vCPU / 15 GB cloud container with PostgreSQL
  on tmpfs, not on the target 32 GB Windows machine.
* TPC-E was not run.
