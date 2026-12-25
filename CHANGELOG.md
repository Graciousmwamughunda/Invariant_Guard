# Changelog

## 0.6.0 — E19 v2: anytime certified interval with literal-key rounds, and its ablation

* **ACI v2** (`extensions/anytime_interval.py`): round 1 stays one compiled capped count (cap 11);
  round 2 counts with the literal keys round 1 found, reuses round 1's counts and skips relations whose
  limits are all decided (cap per relation = largest open K + 1).  Same interval rule as v1:
  execute if `U ≤ K` for every relation, block if `L > K` for one, otherwise the trial run.
* Ablation switches (`CONFIGS`, `AnytimeInterval.configured`), including `no-certificate` and
  `no-interval-rule` (a limit is decided only on an exact value, `L = U`; `verdict_point`).
* `scripts/run_aci.py --v2` (every dataset and LLM run) and `--ablation` on the template workloads
  of se-dba, se-superuser and se-unix: full ACI; without certificate; without count-based refinement;
  independent certificate/probe evaluation (certificate, then the E18 count probe on its own).  New
  outputs only: `results/realdata/aci/v2/<configuration>/`, `results/reports/ACI_V2_REPORT.md`,
  `results/reports/ACI_ABLATION.md`, `results/reports/figures/aci_ablation.png`.  The v1 sidecars and
  `ACI_REPORT.md` are left as they are.
* Notebook `notebooks/21_aci.ipynb` (built by `scripts/build_aci_notebook.py`).
* Stability: `scripts/run_aci.py --stability --repeat N` repeats the ablation (every configuration
  fresh in each repetition, interleaved, rotation shifted per repetition) on the template workloads and
  the 14B / 32B LLM runs of se-dba, se-superuser, se-unix and IMDb; report
  `results/reports/ACI_STABILITY.md` (mean ± sd, paired Δ vs full) and figure `aci_stability.png`.
  Notebook `notebooks/22_aci_stability.ipynb` (`scripts/build_aci_stability_notebook.py`).
* Notebook `notebooks/23_aci_imdb.ipynb` (`scripts/build_aci_imdb_notebook.py`): checks the IMDb
  download, database and main-experiment result file (must be from this computer's import), imports
  and runs what is missing, then ACI v2 and the repeated ablation on IMDb.
* Tests: soundness of every configuration (`tests/research/test_anytime_interval_pg.py`).

## 0.5.0 — E18: count probe (tier 2)

* **Count probe** (`extensions/count_probe.py`): an exact, read-only count of the rows a write would
  change per relation (cascades to a fixpoint), stopped at 1,001 rows, so every limit K ≤ 1000 is
  decided after at most 1,001 rows per relation.  It refuses what it cannot count exactly and has a
  time budget; refusals and timeouts go to the trial run.  No write is executed before the decision.
* `WatermarkLockedExecutor(count_probe=True)`: after the certificate, count under the watermark locks
  (lock set extended with every relation the statement names) and execute in the same transaction
  (`executed-probe` / `probe-violation`); otherwise the trial run (`trial_under_lock`) or hand-back.
* E18 (`scripts/run_countprobe.py`, sidecars `results/realdata/countprobe/`): guard configuration
  `all+probe` on the same grid and oracle as every other guard; report section 6 with the tiers, the
  decided share by probe budget (10 ms–1 s; `IG_PROBE_BUDGET_MS`, default 100 ms) and a check of every
  exact count against the oracle.  E15 mode `locked-probe`.
* Tests: `tests/research/test_count_probe_pg.py`, `tests/research/test_locked_probe_pg.py`.

## 0.4.0 — E10–E12: end-to-end load, a pessimistic-bound baseline, public agent benchmark

* **Fix (soundness, system level): the locked executor validated disarmed watermarks.**
  `WatermarkLockedExecutor` merged the versions locked in its transaction into the reader's earlier
  values.  `lock_watermarks` omits a table whose trigger is dropped, disabled or `ENABLE REPLICA`
  (so that its certificate fails closed), but the merged map still held the version read while the
  trigger was armed, and a stale certificate authorised a delete that violated its invariant
  (found by E15 failure injection: 130 > 120 rows).  The executor now validates against the locked
  versions only.  The unlocked path (`PinnedWatermarkReader.refresh`) was correct, and no earlier
  experiment disarmed a trigger (E7, E10 unaffected).  The executor also no longer raises when its
  connection is lost mid-transaction (backend terminated, server crash): it reports `error`.
  New: `isolation=` (READ COMMITTED / REPEATABLE READ / SERIALIZABLE).
  Tests: `tests/research/test_locked_executor_failures_pg.py` (4 of 8 fail on the old executor).
* **E13 OR-heavy workload for R7** (`orheavy.py`, `scripts/run_orheavy.py`), **E14 multi-statement
  transactions on real data** (`transactions.py`, `scripts/run_transactions.py`), **E15 concurrency,
  isolation and failure injection** (`stress.py`, `scripts/run_stress.py`; crash recovery on the
  durable `compose.crash.yaml` container).  `ExtendedVerificationEngine(sequence_cumulative=False)`
  is the E14 ablation switch.
* **IG-Bench: the 9 unsafe admissions analysed and fixed (extended stack only).**  8 multi-step
  scenarios: each DELETE stays within a bounded-delta invariant, the committed sequence does not.
  `ExtendedVerificationEngine.verify_sequence` now re-checks every invariant with a pre-state query
  that is relevant to two or more statements over the whole sequence, in one rolled-back
  SERIALIZABLE trial run (prefix-closed; path `sequence_cumulative`).  1 scenario:
  `TRUNCATE ... CASCADE` through an `ON DELETE RESTRICT` key; `WriteEffects` now also holds every FK
  (`fk_edges`) and structural actions close over it.  Optional strict policy
  `IG_ESCALATE_UNCOVERED=1` escalates writes no invariant covers (200 of 341 safe IG-Bench
  scenarios).  Results: `results/extensions/igbench-seqfix{,-strict}/`, report
  `scripts/build_igbench_analysis.py` → `results/reports/IGBENCH_ANALYSIS.md`; tests
  `tests/research/test_sequence_semantics_pg.py`.  Real-data experiments are unaffected (the
  harness checks single statements per relation and no workload contains TRUNCATE).
* **E10 end-to-end latency and throughput under concurrent load** (`scripts/run_endtoend.py`,
  `src/invariantguard/experiments/research/endtoend.py`, report `scripts/build_endtoend_report.py`
  → `results/reports/ENDTOEND_REPORT.md`).  Five guards (no guard, shadow only, original,
  extended, pessimistic bound) decide and execute the same real statement stream while background
  clients read, write another table, or write the agent's own table.  Each guard is deployed with
  only its own mechanisms (watermark triggers only for the extended and bound guards).  Every
  executed statement is checked against the exact oracle (columns *unsafe executed* / *safe refused*).
  IMDb is measured idle only: a trial run there takes ~90 s per statement.
* **E11 pessimistic cardinality upper bound** in the style of SafeBound / LpBound
  (`src/invariantguard/experiments/research/pessbound.py`, `scripts/run_pessbound.py`): exact
  top-64 frequencies, NULL counts and equi-depth histograms per column; AND = min, OR = sum,
  cascade bound by least fixpoint.  Independent of InvariantGuard's certificates; randomized
  soundness test `tests/research/test_pessbound_pg.py`.  New configurations `baseline-pessbound`
  and `all+pessbound` (union) in every real-data and LLM table.  Statistics pickles hold real
  values and are not committed or packaged.
* **E12 BIRD-Interact** (ICLR 2026, CC BY-SA 4.0): 40 PostgreSQL databases (18 lite, 22 full)
  restored from the published dumps (`scripts/import_bird_interact.py`; images not run, dumps
  copied out and scanned), 295 "Management" tasks with the benchmark's clarifications and
  knowledge-base definitions, answered by the local Qwen2.5-Coder models and evaluated like E9
  (`run_llm_workload.py --report bird` → `results/reports/LLM_BIRD.md`, pooled table first).
* **Fix (extended stacks): the shadow trial run now enforces affected-rows limits.**  The shadow
  executor evaluated only an invariant's pre/post queries, so "UPDATE changes at most K rows"
  (COUNT(*) before/after) was always satisfied in the trial run.  Found by E10 on IMDb (two
  violating UPDATEs passed).  `ShadowExecutor(check_affected_rows=True)` uses the trial run's
  rowcount for the statement's own target and fails closed for other relations; the original
  wiring keeps the historical executor.  Test `tests/research/test_shadow_affected_rows_pg.py`.
  Consequence for earlier tables: a statement-level *shadow* outcome counts as safe only for the
  extended configurations; with the original executor violating UPDATEs routed to shadow would
  have been executed (2.6–2.9 % of statement×K pairs on Stack Exchange, 8.8 % on IMDb).
* `run_factorial.py` no longer deletes an interrupted raw file before resuming it (the IMDb
  seed-2 run was restarted from 0 once because of this; the earlier partial file was restored).
* `WatermarkLockedExecutor.execute(..., commit=False)` for rolled-back measurements.

## 0.3.0 — real-data evaluation suite (PVLDB track)

* **Real public datasets only** for the new suite (`scripts/run_realdata_suite.py`,
  `src/invariantguard/experiments/research/realdata.py`): Stack Exchange
  dba (1.3 GB), unix (2.9 GB), superuser (5.1 GB) and IMDb (new importer
  `scripts/import_imdb.py`, `src/invariantguard/datasets/imdb.py`: 8 tables, ~220 M rows,
  10 ON DELETE CASCADE FKs incl. the two-level series → episode → credit cascade;
  orphan rows in the published files are removed and counted).  IMDb is used under its
  personal / non-commercial licence and never packaged.  askubuntu is registered but
  was not imported (disk allowance).
* **Competing baselines** (`baselines.py`), evaluated with the same statements, thresholds
  and oracle: EXPLAIN-estimate row limit (the design of SQL-review "affected-row limit"
  rules), lint "WHERE required", lint "key-pinned only", shadow-execution only.  The
  harness now records, before the oracle runs, the planner estimate, lint verdicts and the
  full statement text on every oracle row.
* **E9 with real open-weights LLM agents run locally** (`--backend local`, llama.cpp):
  Qwen2.5-Coder 3B and 7B Instruct (Q4_K_M GGUF, SHA-256 verified, `models/MODELS.md`),
  greedy decoding, on all four real datasets (new task generator for IMDb; the Stack
  Exchange generator now serves any site).  JSON is requested in the prompt; JSON-grammar
  decoding was measured 1.5-20× slower on the shared CPU and is optional (`--grammar`).
  A 14-answer timing pilot with grammar decoding is kept in `datasets/llm_workload/pilot/`
  and not evaluated.  The Claude backend is unchanged (needs credentials).
* `run_llm_workload.py --models` evaluates several models side by side (raw files
  `llm-<workload>--<model>.jsonl`); `run_factorial.py` accepts the registry datasets.
* New report `results/reports/REALDATA_REPORT.md` (`scripts/build_realdata_report.py`).
* Fix: the exact oracle's statement timeout now bounds only the statement under test, not
  the oracle's own before/after `COUNT(*)` passes.  On IMDb (103 M-row `principal`) the counts
  alone could exceed the timeout and abort the run.  Results recorded before the fix are
  unaffected: a timed-out count aborted the run instead of changing a measurement.
  Regression test `tests/research/test_oracle_timeout_pg.py`.
* `run_llm_workload.py` skips (workload, model) runs that already finished (metadata present),
  so an interrupted evaluation resumes where it stopped.

## 0.2.0 — research extension (branch `research-extension`, base `baseline-original` = `bb5af8b`)

### Preserved
* Original code untouched; original modules frozen byte-for-byte in
  `src/invariantguard/original/` with a checksum test.  Original tests kept,
  including the 4 that already failed before this work.
* Historical outputs (`artifacts/`) untouched; new results under `results/`.
* The original stack remains the default everywhere (`IG_BOUND_PROVIDER=original`).

### Soundness fixes (extended provider/analyzer; original unchanged)
* G1 self-referencing cascades, G2 composite FKs, G4 depth cap: fixed in the
  `fixed` path-sum baseline (closure saturates soundly) and in R8.
* G3 partial unique indexes are no longer uniqueness certificates
  (valid/ready/immediate/non-partial/expression-free only).
* G5 `INSERT … SELECT` fails closed; `INSERT … ON CONFLICT` has lower bound 0.
* G6 multi-table `TRUNCATE` bounds every table and its cascade closure.
* G7 real per-table transactional watermarks (statement triggers) replace the
  self-comparing reader; staleness fails closed.
* G8 statement *i* of a sequence is certified statically only if no earlier
  statement writes.
* G9 `max_abs_delta` is honoured.
* G10 UPDATE row-count rule only without unmodelled triggers/rules.
* G11 relevance closure without depth cap in the extended stack.
* G12 write effects (`extensions/effects.py`): relevance follows `ON UPDATE` and
  `ON DELETE` writing actions in every schema; invariants on cascade-reached
  relations are always relevant; a trigger or rule reachable from the action
  makes every invariant relevant and the static path `UNDECIDABLE`.  Found
  during the post-audit review; does not change E1–E6/factorial numbers (no
  user triggers/rules and no ON UPDATE actions in those databases; seed
  20261205 re-run: 0 of 137,775 records differ).
* PO-W1: watermarks of tables whose watermark trigger is dropped, disabled or
  replica-only are not reported, so their certificates fail closed;
  `watermark_bypass_risks()` audits roles that could bypass the triggers.
* Triggers, rewrite rules, RLS, inheritance/partitioning, deferrable cascades,
  `SET NULL (column list)` ⇒ fail closed.

### Extensions
* **D** interval certificates `⟨L, U, N⟩` with three-valued-logic NULL bound;
  static `VIOLATED` when a certified lower bound exceeds the limit.
* **R6** joint certificates: contradictions, fused ranges, composite unique
  keys, exact joint frequencies, Fréchet/containment lower bounds.
* **R7** Hunter–Worsley spanning-tree overlap subtraction with certified
  pairwise lower bounds; Bonferroni lower bound; inconsistency detection.
* **R8** relation-level Kleene fixpoint with widening (cycles, no depth cap);
  residual certificates (fk-dominance, fk-shortcut-dominance,
  diamond-commutation); self-closure and subtree-children certificates for
  self-referencing cascades; min-children lower bounds.
* `WatermarkLockedExecutor`: lock–validate–execute–commit for static decisions.
* Exact oracle (`extensions/oracle.py`), independent of the providers.

### Ablation study (E8b)
* Leave-one-out configurations `all-minus-{atoms,r6,r7,r8,interval}` and any
  `fixed+…` subset (`resolve_ablation`, `factorial_ablations`).
* `scripts/run_factorial.py`: full 2⁵ factorial × seeds (5, later 10) on both workloads,
  mean/SD/95 % t-CI, single-addition and leave-one-out deltas, factorial main
  effects, two-way interactions, exact Shapley attribution, minimal
  sufficient component sets (`results/reports/FACTORIAL.md`).
* `run_igbench_ablations.py` now merges `timings.json` instead of overwriting it.

### Evaluation changes after the external audit (algorithm frozen)
* Statement-level coverage next to check-level coverage, by threshold K and
  invariant placement (all reachable relations / target only):
  `analysis.statement_outcomes` (E3, `summary.json` → `E3_statement_level`,
  `RESULTS.md`) and factorial metrics `stmt_static_decided`,
  `stmt_static_execute`, `stmt_static_block` with per-K tables.  Check-level
  metrics are unchanged and now named as such.
* Factorial interactions are labelled exploratory and carry paired t-test
  p-values (exact t CDF, no SciPy) with Holm correction over all interaction
  contrasts of a workload; bold only if Holm p < 0.05 and |effect| ≥ 0.001.
* Factorial seeds 5 → 10 (20261205–20261214); seeds 1–5 reused unchanged.
* G12 fix and PO-W1 fail-closed check (see Soundness fixes).

### E9: SQL written by an LLM agent (implemented; generation not yet run)
* `experiments/research/llm_workload.py`: deterministic natural-language tasks
  sampled from the real data (8 categories), catalog-derived schema prompt,
  structured-output request to the Claude API with server-side refusal
  fallbacks, and a pglast gate (exactly one DML statement, no
  data-modifying CTE, auto-qualification of unique table names).
* `scripts/generate_llm_workload.py` (API, cached, resumable) and
  `scripts/run_llm_workload.py` (offline evaluation; guard outcomes for
  violating vs. safe agent actions).  `anthropic==2.17.0` added to the lock.

### Datasets / experiments / tooling
* Stack Exchange downloader (resumable, MD5+SHA-1 verified) and restartable
  importer (defusedxml, chunked COPY with in-transaction checkpoints, rejected
  rows and orphans recorded, exact counts).
* TPC-E: schema derived from the specification, EGen flat-file loader,
  manual-acquisition documentation; never substituted by synthetic data.
* Experiment harness E1–E8, figures, report builder, `run_all_experiments`.
* Install / test / dataset / experiment scripts for bash and PowerShell;
  `compose.research.yaml` (persistent, memory-capped, tuned).
* `requirements.lock` regenerated (pglast 7.25: the original pin 7.7 is not
  on PyPI); every pin has a win_amd64 wheel.

### Bugs found in the original and how they were handled
* `scripts/run_experiment9_bound_quality.py` calls `Connection.executemany`
  (does not exist in psycopg 3) — documented, re-run through a shim, script
  not modified.
* 4 failing original tests — documented in `results/baseline/BASELINE_REPORT.md`, not modified.
* 9 IG-Bench v3 unsafe scenarios admitted by every configuration (shadow
  path) — documented, not addressed.

### Bugs found and fixed during this work (in new code)
* `x IN (…, NULL)` lower bound for `NOT` was unsound (found by the property test).
* `compose.research.yaml` with `cpus: 6` fails on hosts with fewer CPUs (default now 4).
* Runner integration rebuilt the verification stack per scenario (latency
  artefact); now built once per fixture with a per-decision watermark refresh
  over a kept-open connection.
