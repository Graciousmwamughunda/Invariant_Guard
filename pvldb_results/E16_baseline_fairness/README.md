# E16 baseline fairness — Baseline fairness and strong comparison

Every baseline sees the same statements, invariants and oracle; the EXPLAIN guard is also given its oracle-tuned safety margin (best case for the baseline).

Produced by notebook phase(s) P14 of `notebooks/30_pvldb_full_evaluation.ipynb`.

## Reports and tables in this folder

* `pvldb/analysis/E16_explain_margin_sweep.csv`
* `reports/PVLDB_ANALYSIS.md`
* `realdata/guard_comparison.csv`

## Raw results used (in `../data/`)

* `data/realdata/pessbound/imdb.jsonl.gz`
* `data/realdata/pessbound/se-dba.jsonl.gz`
* `data/realdata/pessbound/se-superuser.jsonl.gz`
* `data/realdata/pessbound/se-unix.jsonl.gz`
* `data/realdata/raw/imdb.jsonl`
* `data/realdata/raw/imdb.metadata.json`
* `data/realdata/raw/se-dba.jsonl`
* `data/realdata/raw/se-dba.metadata.json`
* `data/realdata/raw/se-superuser.jsonl`
* `data/realdata/raw/se-superuser.metadata.json`
* `data/realdata/raw/se-unix.jsonl`
* `data/realdata/raw/se-unix.metadata.json`
