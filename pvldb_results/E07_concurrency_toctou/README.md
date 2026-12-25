# E07 concurrency toctou — Concurrency and time-of-check/time-of-use

Can a concurrent writer invalidate an admission decision (Theorem 4.5), and does the locked executor with count probe and trial-under-lock stay safe from 1 to 50 agents and 0-100 writes/s?

Produced by notebook phase(s) P5, P13 of `notebooks/30_pvldb_full_evaluation.ipynb`.

## Reports and tables in this folder

* `theorems/e2e_junit.xml`
* `extensions/e7_concurrency.json`
* `reports/STRESS_REPORT.md`
* `reports/CONTENTION_REPORT.md`

## Raw results used (in `../data/`)

* `data/extensions/contention/realdata-se-dba.jsonl`
* `data/extensions/contention/synthetic.jsonl`
* `data/extensions/stress/crash.jsonl`
* `data/extensions/stress/failures.jsonl`
* `data/extensions/stress/scaling.jsonl`
