# E11 comparison existing safeguards — Comparison with existing database safeguards

EXPLAIN-estimate row limits, SQL lint rules (WHERE required / key-pinned), shadow execution only, and a SafeBound/LpBound-style pessimistic bound, on the same statements and oracle.

Produced by notebook phase(s) P6, P10 of `notebooks/30_pvldb_full_evaluation.ipynb`.

## Reports and tables in this folder

* `reports/REALDATA_REPORT.md`
* `realdata/guard_comparison.csv`
* `reports/ENDTOEND_REPORT.md`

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
