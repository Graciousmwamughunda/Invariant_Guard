# BIRD-Interact (public agent-task benchmark used in E12)

Source: BIRD-Interact, ICLR 2026 — https://github.com/bird-bench/BIRD-Interact
Task files and knowledge bases: Hugging Face `birdsql/bird-interact-lite` and `birdsql/bird-interact-full`.
Databases: per-table `pg_dump` files inside the Docker images `shawnxxh/bird-interact-postgresql:v1`
and `shawnxxh/bird-interact-postgresql-full:v1` (copied out with `docker create` + `docker cp`; the
images are not run).  **Licence of the data: CC BY-SA 4.0** (attribution: the BIRD team).

`raw/bird-interact-{lite,full}.jsonl` and `raw/hf-*/<db>_kb.jsonl` are the unmodified published files.
Ground-truth SQL and test cases are withheld by the authors and are not used: InvariantGuard's
evaluation needs no gold SQL, only the exact oracle.  Import: `python scripts/import_bird_interact.py`.
Only the 295 tasks of category "Management" are used (lite 105, full 190); see
`src/invariantguard/experiments/research/llm_workload.py::bird_tasks` for how a task text is formed.
