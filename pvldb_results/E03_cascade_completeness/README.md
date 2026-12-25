# E03 cascade completeness — Cascade completeness and effect amplification

Do the cascade bounds contain every row PostgreSQL deletes or modifies (Theorem 4.3), and how much does the effect grow with FK depth, fan-out, diamonds and self-references?

Produced by notebook phase(s) P5, P11 of `notebooks/30_pvldb_full_evaluation.ipynb`.

## Reports and tables in this folder

* `theorems/cascade_junit.xml`
* `theorems/cascade_paths.json`
* `reports/STRUCTURE_REPORT.md`
* `reports/WRITEMIX_REPORT.md`

## Raw results used (in `../data/`)

* `data/extensions/structure/cycle-1-probe.jsonl`
* `data/extensions/structure/cycle-1.jsonl`
* `data/extensions/structure/cycle-1.metadata.json`
* `data/extensions/structure/cycle-2-probe.jsonl`
* `data/extensions/structure/cycle-2.jsonl`
* `data/extensions/structure/cycle-2.metadata.json`
* `data/extensions/structure/cycle-4-probe.jsonl`
* `data/extensions/structure/cycle-4.jsonl`
* `data/extensions/structure/cycle-4.metadata.json`
* `data/extensions/structure/cycle-8-probe.jsonl`
* `data/extensions/structure/cycle-8.jsonl`
* `data/extensions/structure/cycle-8.metadata.json`
* `data/extensions/structure/depth-1-probe.jsonl`
* `data/extensions/structure/depth-1.jsonl`
* `data/extensions/structure/depth-1.metadata.json`
* `data/extensions/structure/depth-16-probe.jsonl`
* `data/extensions/structure/depth-16.jsonl`
* `data/extensions/structure/depth-16.metadata.json`
* `data/extensions/structure/depth-2-probe.jsonl`
* `data/extensions/structure/depth-2.jsonl`
* `data/extensions/structure/depth-2.metadata.json`
* `data/extensions/structure/depth-32-probe.jsonl`
* `data/extensions/structure/depth-32.jsonl`
* `data/extensions/structure/depth-32.metadata.json`
* `data/extensions/structure/depth-4-probe.jsonl`
* `data/extensions/structure/depth-4.jsonl`
* `data/extensions/structure/depth-4.metadata.json`
* `data/extensions/structure/depth-64-probe.jsonl`
* `data/extensions/structure/depth-64.jsonl`
* `data/extensions/structure/depth-64.metadata.json`
* `data/extensions/structure/depth-8-probe.jsonl`
* `data/extensions/structure/depth-8.jsonl`
* `data/extensions/structure/depth-8.metadata.json`
* `data/extensions/structure/fanout-1-probe.jsonl`
* `data/extensions/structure/fanout-1.jsonl`
* `data/extensions/structure/fanout-1.metadata.json`
* `data/extensions/structure/fanout-16-probe.jsonl`
* `data/extensions/structure/fanout-16.jsonl`
* `data/extensions/structure/fanout-16.metadata.json`
* `data/extensions/structure/fanout-2-probe.jsonl`
* `data/extensions/structure/fanout-2.jsonl`
* `data/extensions/structure/fanout-2.metadata.json`
* `data/extensions/structure/fanout-32-probe.jsonl`
* `data/extensions/structure/fanout-32.jsonl`
* `data/extensions/structure/fanout-32.metadata.json`
* `data/extensions/structure/fanout-4-probe.jsonl`
* `data/extensions/structure/fanout-4.jsonl`
* `data/extensions/structure/fanout-4.metadata.json`
* `data/extensions/structure/fanout-64-probe.jsonl`
* `data/extensions/structure/fanout-64.jsonl`
* `data/extensions/structure/fanout-64.metadata.json`
* `data/extensions/structure/fanout-8-probe.jsonl`
* `data/extensions/structure/fanout-8.jsonl`
* `data/extensions/structure/fanout-8.metadata.json`
* `data/extensions/structure/preds-1-probe.jsonl`
* `data/extensions/structure/preds-1.jsonl`
* `data/extensions/structure/preds-1.metadata.json`
* `data/extensions/structure/preds-16-probe.jsonl`
* `data/extensions/structure/preds-16.jsonl`
* `data/extensions/structure/preds-16.metadata.json`
* `data/extensions/structure/preds-2-probe.jsonl`
* `data/extensions/structure/preds-2.jsonl`
* `data/extensions/structure/preds-2.metadata.json`
* `data/extensions/structure/preds-32-probe.jsonl`
* `data/extensions/structure/preds-32.jsonl`
* `data/extensions/structure/preds-32.metadata.json`
* `data/extensions/structure/preds-4-probe.jsonl`
* `data/extensions/structure/preds-4.jsonl`
* `data/extensions/structure/preds-4.metadata.json`
* `data/extensions/structure/preds-64-probe.jsonl`
* `data/extensions/structure/preds-64.jsonl`
* `data/extensions/structure/preds-64.metadata.json`
* `data/extensions/structure/preds-8-probe.jsonl`
* `data/extensions/structure/preds-8.jsonl`
* `data/extensions/structure/preds-8.metadata.json`
* `data/theorems/cascade_junit.xml`
* `data/theorems/cascade_paths.json`
* `data/theorems/e2e_junit.xml`
