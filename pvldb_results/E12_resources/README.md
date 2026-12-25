# E12 resources — Resource consumption (CPU, memory, verification cost)

CPU seconds, peak memory of harness and PostgreSQL, database growth per step, and the verification time per statement of each guard; certificate storage.

Produced by notebook phase(s) P14 of `notebooks/30_pvldb_full_evaluation.ipynb`.

## Reports and tables in this folder

* `pvldb/analysis/E12_resources.csv`
* `pvldb/analysis/E12_verification_cost.csv`
* `reports/figures/certificate_storage.png`
* `reports/figures/scalability_storage.png`
* `reports/figures/latency_stackexchange-dba.png`
* `reports/figures/latency_synthetic-100000.png`

## Raw results used (in `../data/`)

* `data/pvldb/resources/E1-E5-synthetic-correctness.json`
* `data/pvldb/resources/E13-orheavy.json`
* `data/pvldb/resources/E14-transactions.json`
* `data/pvldb/resources/E15-stress-failures-crash.json`
* `data/pvldb/resources/E16-structure.json`
* `data/pvldb/resources/E17-writemix.json`
* `data/pvldb/resources/E2-precision.json`
* `data/pvldb/resources/E20-contention-realdata.json`
* `data/pvldb/resources/E20-contention-report.json`
* `data/pvldb/resources/E20-contention-synthetic.json`
* `data/pvldb/resources/E6-scalability.json`
* `data/pvldb/resources/E7-concurrency.json`
* `data/pvldb/resources/aci-ablation.json`
* `data/pvldb/resources/aci-report.json`
* `data/pvldb/resources/aci-soundness-tests.json`
* `data/pvldb/resources/aci-stability.json`
* `data/pvldb/resources/aci-v2.json`
* `data/pvldb/resources/collect.json`
* `data/pvldb/resources/count-probe.json`
* `data/pvldb/resources/dataset-stats.json`
* `data/pvldb/resources/docker-crash.json`
* `data/pvldb/resources/docker-research.json`
* `data/pvldb/resources/docker-test.json`
* `data/pvldb/resources/endtoend-imdb.json`
* `data/pvldb/resources/endtoend-report.json`
* `data/pvldb/resources/endtoend-se.json`
* `data/pvldb/resources/factorial-analysis.json`
* `data/pvldb/resources/factorial-imdb.json`
* `data/pvldb/resources/factorial-se.json`
* `data/pvldb/resources/igbench-analysis.json`
* `data/pvldb/resources/igbench-strict.json`
* `data/pvldb/resources/igbench.json`
* `data/pvldb/resources/import-bird.json`
* `data/pvldb/resources/llm-check-bird.json`
* `data/pvldb/resources/llm-check.json`
* `data/pvldb/resources/main-realdata.json`
* `data/pvldb/resources/pessimistic-bound.json`
* `data/pvldb/resources/pip-llama.json`
* `data/pvldb/resources/pvldb-analysis.json`
* `data/pvldb/resources/pytest-full.json`
* `data/pvldb/resources/report-realdata.json`
* `data/pvldb/resources/report-research.json`
* `data/pvldb/resources/theorem-4.4-cascade.json`
* `data/pvldb/resources/theorem-4.7-locked-executor.json`
