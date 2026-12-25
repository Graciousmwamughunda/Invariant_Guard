# InvariantGuard — PVLDB artifact

Code and one Jupyter notebook that reproduce the complete evaluation of the paper
(E01–E18), plus — after you run it — the results in `pvldb_results/`.

## Contents

| path | what |
|---|---|
| `notebooks/30_pvldb_full_evaluation.ipynb` | runs every experiment top to bottom, phases P1–P16 |
| `src/invariantguard/` | the system (certificates, cascade fixpoint, ACI, count probe, locked executor) |
| `scripts/` | one script per experiment; `pvldb_tools.py` (resource monitor), `pvldb_analysis.py` (E12/E14/E16/E17), `pvldb_collect.py` (builds `pvldb_results/`) |
| `tests/` | unit, integration, safety, property-based tests; `tests/research/test_theorem_*_pg.py` check Theorems 4.3 and 4.5 against PostgreSQL |
| `config/` | invariants, thresholds, experiment sizes |
| `datasets/ig_bench/` | IG-Bench v1–v3 scenarios |
| `datasets/bird_interact/raw/*.jsonl` | BIRD-Interact task files (CC BY-SA 4.0); the databases come from its public Docker images |
| `docs/THEOREM_CODE_AUDIT.md` | proof step → code mapping for Theorems 4.3 and 4.5 |
| `compose*.yaml` | PostgreSQL 16 instances: research (55433), tests (55432), crash tests (55434) |
| `pvldb_results/` | created by the notebook: one folder per experiment, raw data, environment, logs, checksums |

## Notebooks behind the paper's numbers

| notebook | paper |
|---|---|
| `30_pvldb_full_evaluation.ipynb` | the whole evaluation, E01–E18 (§5), and `pvldb_results/` |
| `20_realdata_suite.ipynb` | real-data suite: Stack Exchange and IMDb workloads (§5.2, §5.3) |
| `21_aci.ipynb` | anytime certified intervals, budgets and ablation (§3.4, §5.3, §5.6) |
| `22_aci_stability.ipynb` | ACI over ten workloads, three repetitions: 196,683 intervals, 84.1% within 25 ms (§5.3) |
| `23_aci_imdb.ipynb` | ACI on IMDb (§5.3) |
| `24_theorems_and_contention.ipynb` | Theorems 4.3 and 4.5 against PostgreSQL; contention, 2–50 agents (§4, §5.4) |
| `31_ollama_llm_matrix.ipynb` | SQL from five LLMs (Qwen2.5-Coder, Llama 3.1; 3B–32B) via Ollama (§5.5) |

Notebook outputs are cleared in this repository; the results they produced are in `pvldb_results/`.

## Experiments

| # | experiment |
|---|---|
| E01 | safety and soundness (unsafe admissions on synthetic data, 4 public databases, IG-Bench) |
| E02 | adversarial and edge cases (property-based tests, IG-Bench v3, OR-heavy, transactions, write types) |
| E03 | cascade completeness and effect amplification (Theorem 4.3 tests, FK depth / fan-out / diamonds / self-references) |
| E04 | admission coverage and false rejections |
| E05 | end-to-end latency and throughput under concurrent load |
| E06 | scalability (10⁵–10⁷ rows, 1–21 GB databases, FK depth to 64) |
| E07 | concurrency and time-of-check/time-of-use (Theorem 4.5 tests, 2–50 agents, contention 0–100 writes/s) |
| E08 | anytime verification and decision budget (5 ms … 1 s) |
| E09 | ablation (2⁵ factorial over seeds, ACI ablation) |
| E10 | cross-schema and cross-workload generalization (3 Stack Exchange sites, IMDb, 40 BIRD databases, template and LLM SQL) |
| E11 | comparison with existing safeguards (EXPLAIN-estimate limits, lint rules, shadow execution, pessimistic bound) |
| E12 | resource consumption (CPU, memory, database growth, verification cost per statement) |
| E13 | formal guarantee validation (theorem tests incl. premises, oracle checks of every exact count) |
| E14 | false-positive / false-negative analysis (confusion matrices, Wilson intervals) |
| E15 | failure recovery and fault injection (timeouts, killed connections, SIGKILL of PostgreSQL) |
| E16 | baseline fairness (same statements and oracle; EXPLAIN guard with oracle-tuned margin) |
| E17 | reproducibility and statistics (seeds, repetitions, bootstrap intervals, environment, checksums) |
| E18 | LLM agents: SQL written by five LLMs (Qwen2.5-Coder and Llama 3.1, 3B–32B), checked by every guard; `E18_llm_agents/LLM_OLLAMA_MATRIX.md` |

## Requirements

* Windows 10/11 or Linux, 16–32 GB RAM, ~120 GB free disk (here: drive D:), Docker Desktop.
* Python 3.11 (`scripts/install.ps1` or `scripts/install.sh`), a C/C++ compiler + CMake for
  `llama-cpp-python`.
* Downloads (done by the notebook, checksummed): Stack Exchange dumps (archive.org, CC BY-SA 4.0),
  IMDb non-commercial datasets (personal / non-commercial use only — never redistributed here),
  BIRD-Interact images (Docker Hub), Qwen2.5-Coder GGUF files (Hugging Face; 32B: Apache 2.0).

## Run

```
cd D:\InvariantGuard-PVLDB
.\.venv\Scripts\python.exe -m jupyter lab notebooks\30_pvldb_full_evaluation.ipynb
```

Edit the parameter cell, then *Run → Run All Cells*.  Every phase can be switched off and re-run;
finished outputs are skipped.

## Data not included

No database dumps, Stack Exchange archives, IMDb files, BIRD dumps, model files or pickled
statistics are in this repository; the notebook downloads them.
