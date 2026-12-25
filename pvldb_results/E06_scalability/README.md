# E06 scalability — Scalability under increasing database size and schema complexity

Decision time and coverage from 10^5 to 10^7+ rows, across four real databases of 1-21 GB, and with FK depth / fan-out up to 64.

Produced by notebook phase(s) P11 of `notebooks/30_pvldb_full_evaluation.ipynb`.

## Reports and tables in this folder

* `extensions/e6_scalability.json`
* `reports/figures/scalability_storage.png`
* `reports/figures/scalability_time.png`
* `reports/STRUCTURE_REPORT.md`
* `realdata/datasets.json`

## Raw results used (in `../data/`)

* `data/extensions/raw_scalability/scale-100000.jsonl`
* `data/extensions/raw_scalability/scale-100000.metadata.json`
* `data/extensions/raw_scalability/scale-1000000.jsonl`
* `data/extensions/raw_scalability/scale-1000000.metadata.json`
* `data/extensions/raw_scalability/scale-10000000.jsonl`
* `data/extensions/raw_scalability/scale-10000000.metadata.json`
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
