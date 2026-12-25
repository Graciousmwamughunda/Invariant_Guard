# Installation

Target machine: Windows 10/11, 32 GB RAM, 1 TB SSD, Docker Desktop, no GPU.
Linux/macOS/WSL work the same way with the `.sh` scripts.

## 1. Prerequisites

* **Python 3.11** (64-bit) — <https://www.python.org/downloads/>, tick "Add python.exe to PATH".
  The `py` launcher is used if present (`py -3.11`).
* **Docker Desktop** — Settings → Resources: give it **at least 16 GB memory**
  (default research database cap is 12 GB, leaving room for Windows and Python)
  and put its disk image on the 1 TB SSD.
* **Git** (optional; the ZIP already contains the repository history).

## 2. Install (PowerShell)

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
cd C:\path\to\InvariantGuard-Research
.\scripts\install.ps1 -Research
```

This creates `.venv`, installs the exact versions in `requirements.lock`
(every pin has a Windows wheel), installs the package in editable mode, copies
`.env.example` to `.env`, starts the test database (`compose.yaml`, port 55432,
in-memory) and, with `-Research`, the persistent tuned research database
(`compose.research.yaml`, port 55433, volume `ig_research_pgdata`), then runs
`scripts/check_environment.py`.

Linux / WSL: `bash scripts/install.sh --research`.

To run the large experiments on the persistent database, make sure `.env`
contains `IG_RESEARCH_ADMIN_URL=postgresql://invariantguard:invariantguard_dev_only@127.0.0.1:55433/invariantguard`
(it does by default when copied from `.env.example`).  Without it, everything
uses `DATABASE_URL` (the in-memory test database, which loses data on restart).

## 3. Memory and CPU settings

All in `.env` (see `.env.example`), applied by `compose.research.yaml`:

| variable | default | meaning |
|---|---|---|
| `IG_PG_MEM_LIMIT` | `12g` | container memory cap (never all 32 GB) |
| `IG_PG_SHARED_BUFFERS` | `4GB` | PostgreSQL buffer cache |
| `IG_PG_EFFECTIVE_CACHE_SIZE` | `10GB` | planner hint |
| `IG_PG_WORK_MEM` / `IG_PG_MAINTENANCE_WORK_MEM` | `64MB` / `1GB` | per-sort / index builds |
| `IG_PG_CPUS`, `IG_PG_MAX_PARALLEL_WORKERS`, `IG_PG_PARALLEL_PER_GATHER` | 4 / 4 / 2 | worker counts (`IG_PG_CPUS` must not exceed the CPUs given to Docker Desktop) |

After editing: `docker compose -f compose.research.yaml up -d --wait`.

## 4. Verify

```powershell
.\scripts\run_tests.ps1
```

Expected: all research tests pass; 4 tests of the *original* suite fail exactly
as they did before any change (see `results/baseline/BASELINE_REPORT.md`).

## 5. Datasets

```powershell
.\scripts\download_datasets.ps1 --site dba.stackexchange.com      # 0.32 GB download, ~4 GB free needed
.\scripts\prepare_databases.ps1
```

Downloads resume after interruption (HTTP range requests) and are verified
against archive.org's published MD5 and SHA-1.  The importer resumes after the
last committed chunk.

| dataset | download | free disk needed | PostgreSQL size |
|---|---|---|---|
| dba.stackexchange.com | 0.32 GB | ~4 GB | measured: 1.27 GB (3,035,686 rows, import 108 s) |
| stackoverflow.com (Users, Posts, Comments, Votes, Badges, PostLinks, Tags) | ~34 GB | ~420 GB (factor 8 check + 7z extraction + tables + indexes) | ~150–250 GB (estimate, not measured) |
| synthetic 10 M / 50 M items | – | ~6 / ~26 GB (checked by `run_scalability.py`: 260 B/row × 2) | measured: 1.47 GB (10 M), 7.3 GB (50 M) |
| TPC-E | manual (see `datasets/tpce/README.md`) | ~2.5 × flat-file size | depends on customers |

Stack Overflow: `.\scripts\download_datasets.ps1 --site stackoverflow.com --tables Users Posts Comments Votes Badges PostLinks Tags`
then `.\scripts\prepare_databases.ps1`.  The downloader refuses to start if
free space is below 8 × the compressed size (`--space-factor` to change).

TPC-E: EGen must be obtained manually from the TPC (license acceptance and
personal details are required); see `datasets/tpce/README.md`.

## 6. Claude API credentials (only for E9 step 1)

Only `scripts/generate_llm_workload.py` calls the Claude API; everything
else, including the E9 evaluation, runs offline.  Sign in once with the
Anthropic CLI, `ant auth login` (a Claude Console account; the SDK picks
the credential up automatically), or set `ANTHROPIC_API_KEY` in the shell
that runs the script.  If Claude Code warns that its own `/login` is expiring
or has ended, run `/login` before continuing, or Claude Code can switch to
this sign-in without asking: the conversation so far is then sent to, and
billed to, the Console organization.  About 320 requests; with the default
model the cost is a few US dollars (see the token totals in
`results/reports/LLM_WORKLOAD.md`).

## 7. Local LLMs (E9 without an API key)

`pip install llama-cpp-python` (compiles llama.cpp; needs a C/C++ compiler and CMake —
on Windows the Visual Studio Build Tools), then download the GGUF files listed in
`models/MODELS.md` into `models/` and check their SHA-256.  CPU only; 16 GB RAM is
enough for the 7B model next to PostgreSQL.

## Troubleshooting

* `pip` fails on `pglast`: make sure the interpreter is 64-bit CPython 3.11.
* Docker cannot pull `postgres:16.4-bookworm`: see `docs/README_original.md`
  (offline `docker load`).
* Port in use: change `POSTGRES_PORT`/`IG_RESEARCH_PORT` and the URLs in `.env`.

## Running in Jupyter

See `RUN_EXPERIMENTS.md` → *Jupyter notebook*: `.\.venv\Scripts\python.exe -m jupyter lab notebooks\10_research_extension.ipynb` (JupyterLab is already in `requirements.lock`; the kernel is the project's `.venv`).
