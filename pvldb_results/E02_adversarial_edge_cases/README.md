# E02 adversarial edge cases — Adversarial and edge-case testing

Property-based and adversarial tests, IG-Bench v3 scenarios, OR-heavy predicates, multi-statement transactions and write types beyond DELETE.

Produced by notebook phase(s) P5, P12 of `notebooks/30_pvldb_full_evaluation.ipynb`.

## Reports and tables in this folder

* `tests/full_suite_junit.xml`
* `tests/full_suite_summary.json`
* `reports/IGBENCH_ANALYSIS.md`
* `reports/ORHEAVY_REPORT.md`
* `reports/TRANSACTIONS_REPORT.md`
* `reports/WRITEMIX_REPORT.md`

## Raw results used (in `../data/`)

* `data/extensions/igbench-seqfix-strict/all.jsonl`
* `data/extensions/igbench-seqfix-strict/all.metadata.json`
* `data/extensions/igbench-seqfix-strict/fixed.jsonl`
* `data/extensions/igbench-seqfix-strict/fixed.metadata.json`
* `data/extensions/igbench-seqfix-strict/timings.json`
* `data/extensions/igbench-seqfix/all-minus-atoms.jsonl`
* `data/extensions/igbench-seqfix/all-minus-atoms.metadata.json`
* `data/extensions/igbench-seqfix/all-minus-interval.jsonl`
* `data/extensions/igbench-seqfix/all-minus-interval.metadata.json`
* `data/extensions/igbench-seqfix/all-minus-r6.jsonl`
* `data/extensions/igbench-seqfix/all-minus-r6.metadata.json`
* `data/extensions/igbench-seqfix/all-minus-r7.jsonl`
* `data/extensions/igbench-seqfix/all-minus-r7.metadata.json`
* `data/extensions/igbench-seqfix/all-minus-r8.jsonl`
* `data/extensions/igbench-seqfix/all-minus-r8.metadata.json`
* `data/extensions/igbench-seqfix/all.jsonl`
* `data/extensions/igbench-seqfix/all.metadata.json`
* `data/extensions/igbench-seqfix/fixed+atoms.jsonl`
* `data/extensions/igbench-seqfix/fixed+atoms.metadata.json`
* `data/extensions/igbench-seqfix/fixed+interval.jsonl`
* `data/extensions/igbench-seqfix/fixed+interval.metadata.json`
* `data/extensions/igbench-seqfix/fixed+r6.jsonl`
* `data/extensions/igbench-seqfix/fixed+r6.metadata.json`
* `data/extensions/igbench-seqfix/fixed+r7.jsonl`
* `data/extensions/igbench-seqfix/fixed+r7.metadata.json`
* `data/extensions/igbench-seqfix/fixed+r8.jsonl`
* `data/extensions/igbench-seqfix/fixed+r8.metadata.json`
* `data/extensions/igbench-seqfix/fixed.jsonl`
* `data/extensions/igbench-seqfix/fixed.metadata.json`
* `data/extensions/igbench-seqfix/original.jsonl`
* `data/extensions/igbench-seqfix/original.metadata.json`
* `data/extensions/igbench-seqfix/timings.json`
* `data/extensions/orheavy/se-dba.jsonl`
* `data/extensions/orheavy/se-dba.metadata.json`
* `data/extensions/orheavy/se-unix.jsonl`
* `data/extensions/orheavy/se-unix.metadata.json`
* `data/extensions/orheavy/synthetic.jsonl`
* `data/extensions/orheavy/synthetic.metadata.json`
* `data/extensions/transactions/se-dba.jsonl`
* `data/extensions/transactions/se-unix.jsonl`
* `data/extensions/writemix/se-dba-onupdate.jsonl`
* `data/extensions/writemix/se-dba-onupdate.metadata.json`
* `data/extensions/writemix/se-unix.jsonl`
* `data/extensions/writemix/se-unix.metadata.json`
