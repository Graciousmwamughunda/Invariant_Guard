# InvariantGuard — PVLDB evaluation results

Collected 2026-12-25 16:47 by `scripts/pvldb_collect.py` from one run of `notebooks/30_pvldb_full_evaluation.ipynb`.  Hardware and software: `environment.json`; every command, its exit code and log: `run_log.jsonl`, `logs/`; resource use: `resources/`.

Each folder below holds the reports and tables of one experiment and a README listing the raw files (in `data/`, mirroring the `results/` tree of the run) it is computed from.  Datasets, database dumps and model files are not included; see the main README for how to obtain them.

| experiment | question | files | status |
|---|---|---|---|
| [E01_safety_soundness](E01_safety_soundness/README.md) | Safety and soundness | 8 reports, 44 raw | complete |
| [E02_adversarial_edge_cases](E02_adversarial_edge_cases/README.md) | Adversarial and edge-case testing | 6 reports, 44 raw | complete |
| [E03_cascade_completeness](E03_cascade_completeness/README.md) | Cascade completeness and effect amplification | 4 reports, 78 raw | complete |
| [E04_admission_coverage](E04_admission_coverage/README.md) | Admission coverage and false-rejection analysis | 7 reports, 13 raw | complete |
| [E05_endtoend_latency_throughput](E05_endtoend_latency_throughput/README.md) | End-to-end latency and throughput | 3 reports, 45 raw | complete |
| [E06_scalability](E06_scalability/README.md) | Scalability under increasing database size and schema complexity | 5 reports, 81 raw | complete |
| [E07_concurrency_toctou](E07_concurrency_toctou/README.md) | Concurrency and time-of-check/time-of-use | 4 reports, 5 raw | complete |
| [E08_anytime_budget](E08_anytime_budget/README.md) | Anytime verification and decision budget | 5 reports, 115 raw | complete |
| [E09_ablation](E09_ablation/README.md) | Ablation of the individual components | 24 reports, 143 raw | complete |
| [E10_generalization](E10_generalization/README.md) | Cross-schema and cross-workload generalization | 12 reports, 426 raw | complete |
| [E11_comparison_existing_safeguards](E11_comparison_existing_safeguards/README.md) | Comparison with existing database safeguards | 3 reports, 12 raw | complete |
| [E12_resources](E12_resources/README.md) | Resource consumption (CPU, memory, verification cost) | 6 reports, 44 raw | complete |
| [E13_formal_guarantees](E13_formal_guarantees/README.md) | Formal correctness and guarantee validation | 4 reports, 3 raw | complete |
| [E14_false_positive_negative](E14_false_positive_negative/README.md) | False-positive and false-negative analysis | 2 reports, 8 raw | complete |
| [E15_failure_recovery](E15_failure_recovery/README.md) | Failure recovery and fault injection | 1 reports, 3 raw | complete |
| [E16_baseline_fairness](E16_baseline_fairness/README.md) | Baseline fairness and strong comparison | 3 reports, 12 raw | complete |
| [E17_reproducibility_statistics](E17_reproducibility_statistics/README.md) | Reproducibility and statistical robustness | 4 reports, 125 raw | complete |
| [E18_llm_agents](E18_llm_agents/README.md) | LLM agents (largest Qwen2.5-Coder models) — added | 6 reports, 418 raw | complete |
