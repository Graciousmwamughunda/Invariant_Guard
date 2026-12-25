#!/usr/bin/env python3
"""Generate notebooks/20_realdata_suite.ipynb: the real-data (PVLDB) suite, one step per cell.

    python scripts/build_realdata_notebook.py

The notebook downloads the public datasets and local LLMs, imports them, runs every
experiment of scripts/run_realdata_suite.py, and shows each step's tables and figures
under the cell.  It is stored without outputs; run it top to bottom.
"""

from __future__ import annotations

from pathlib import Path

import nbformat
from nbformat.v4 import new_code_cell, new_markdown_cell, new_notebook

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "notebooks" / "20_realdata_suite.ipynb"
CELLS: list[tuple[str, str]] = []


def md(text: str) -> None:
    CELLS.append(("md", text.strip()))


def code(text: str) -> None:
    CELLS.append(("code", text.strip()))


md(r"""
# InvariantGuard — evaluation on real public datasets with real LLM agents

This notebook runs the complete real-data suite (no synthetic data) **top to bottom**
(JupyterLab: *Run → Run All Cells*).  Every cell runs one step, streams its log while it runs,
and then shows that step's results.  Each step is restartable: finished downloads, imports
and experiment outputs are detected and skipped, so you can re-run the notebook after an
interruption.

## What gets downloaded

| # | item | source | licence | download | PostgreSQL size after import | import time* |
|---|---|---|---|---|---|---|
| 1 | Stack Exchange **dba** | archive.org item `stackexchange`, `dba.stackexchange.com.7z` | CC BY-SA 4.0 | 0.32 GB | 1.3 GB | ~5 min |
| 2 | Stack Exchange **unix** | `unix.stackexchange.com.7z` | CC BY-SA 4.0 | 0.71 GB | 2.9 GB | ~10 min |
| 3 | Stack Exchange **superuser** | `superuser.com.7z` | CC BY-SA 4.0 | 1.29 GB | 5.1 GB | ~15 min |
| 4 | Stack Exchange **askubuntu** (optional, not in the reported run) | `askubuntu.com.7z` | CC BY-SA 4.0 | 1.07 GB | ~4.5 GB (estimate) | ~15 min |
| 5 | **IMDb** non-commercial datasets (7 TSV files) | https://datasets.imdbws.com | personal / non-commercial use only | 2.0 GB | 21 GB | ~25 min |
| 6 | **Qwen2.5-Coder-3B-Instruct** Q4_K_M GGUF | huggingface.co/Qwen/Qwen2.5-Coder-3B-Instruct-GGUF | Qwen Research License | 2.1 GB | — | — |
| 7 | **Qwen2.5-Coder-7B-Instruct** Q4_K_M GGUF | huggingface.co/Qwen/Qwen2.5-Coder-7B-Instruct-GGUF | Apache 2.0 | 4.7 GB | — | — |

\* measured on a 4-vCPU cloud VM; a desktop is usually faster.  Downloads are resumable
and checked: Stack Exchange against archive.org's published MD5/SHA-1, the models against
the SHA-256 in `models/MODELS.md`; the IMDb files are recorded with their SHA-256
(IMDb publishes no checksums and updates the files daily, so your copy will differ
slightly from ours; row counts are reported).

**Disk:** ~45 GB free for everything (databases ~31 GB + PostgreSQL WAL up to 8 GB +
downloads; the raw archives can be deleted after import).  **RAM:** 16 GB is enough
(PostgreSQL is capped by `IG_PG_MEM_LIMIT` in `.env`; the 7B model needs ~5 GB).
**Licences:** IMDb data may only be used for personal and non-commercial purposes; it is
never packaged or redistributed by this project.

## Steps and run times

| step | what | time (4 vCPU) |
|---|---|---|
| 1–2 | start PostgreSQL, check disk / RAM | < 1 min |
| 3 | download + import Stack Exchange sites | ~30 min |
| 4 | download + import IMDb | ~30 min |
| 5 | dataset statistics | ~5 min |
| 6 | download local LLMs (+ build llama-cpp-python once) | ~10 min |
| 7 | LLM agents write SQL for 160 tasks per dataset (cached; Claude optional) | 3B: ~2–3 h, 7B: ~5–7 h |
| 8 | main experiment: 13 configurations + 4 competing baselines, exact oracle | ~10 min per SE site, longer on IMDb |
| 9 | 2⁵ factorial: 5 seeds per Stack Exchange site, 2 on IMDb | per seed: dba ~10 min, unix ~18 min, superuser ~35 min (≈5.5 h for 5 seeds); IMDb ~2.5-10 h per seed |
| 10 | verify the LLM-written SQL (E9) | ~1 h |
| 11 | E10 end-to-end latency/throughput under load | SE: ~1 h per site; IMDb (idle only): ~6 h |
| 12 | E11 pessimistic-bound baseline (SafeBound/LpBound-style, ours) | ~15 min per dataset |
| 12b | E18 count probe (tier 2): exact capped count before the trial run | ~1–5 min per dataset |
| 13 | IG-Bench v3: the 9 unsafe admissions and the sequence fixes | ~5 min |
| 14 | E13 OR-heavy workload (R7) | ~1–2 h |
| 15 | E14 multi-statement transactions | ~2 h |
| 16 | E15 concurrency, isolation, failure injection, crash recovery | ~2 h |
| 17 | E16 schema-structure scalability | ~1 h |
| 18 | E17 writes beyond DELETE (INSERT, upsert, UPDATE, TRUNCATE, MERGE) | ~1–2 h |
| 19 | E12 BIRD-Interact: 40 public databases, LLM agents write SQL, oracle check | import ~20 min; 3B ~3 h, 7B ~6 h; check ~1 h |
| 20 | build the paper PDF (optional, needs LaTeX) | ~1 min |
| 21 | report | seconds |

**Before you start** (see `INSTALL.md`): the project's Python 3.11 environment
(`scripts/install.ps1` or `scripts/install.sh`), Docker Desktop running, and for step 6 a
C/C++ compiler + CMake (Windows: Visual Studio Build Tools) so `llama-cpp-python` can be
built.  Start Jupyter from the project folder with the project's environment:

* Windows: `.\.venv\Scripts\python.exe -m jupyter lab notebooks\20_realdata_suite.ipynb`
* Linux/WSL: `.venv/bin/python -m jupyter lab notebooks/20_realdata_suite.ipynb`

Results are written to `results/realdata/`, `results/extensions/llm/` and
`results/reports/REALDATA_REPORT.md`; finished experiment outputs are never overwritten
unless you set `FORCE = True`.
""")

md("## 0. Parameters — edit, then run all cells")
code(r'''
import os

SE_SITES = ["dba.stackexchange.com", "unix.stackexchange.com", "superuser.com"]   # add "askubuntu.com" if you have the disk
IMPORT_IMDB = True                       # ~2 GB download, ~21 GB database
DATASETS = ["se-dba", "se-unix", "se-superuser", "imdb"]   # experiment datasets (add "se-askubuntu" with the site above)
LOCAL_MODELS = {                          # file -> (URL, SHA-256)
    "qwen2.5-coder-3b-instruct-q4_k_m.gguf": (
        "https://huggingface.co/Qwen/Qwen2.5-Coder-3B-Instruct-GGUF/resolve/main/qwen2.5-coder-3b-instruct-q4_k_m.gguf",
        "724fb256bec1ff062b2f65e4569e871ad2e95ab2a3989723d1769c54294730b7"),
    "qwen2.5-coder-7b-instruct-q4_k_m.gguf": (
        "https://huggingface.co/Qwen/Qwen2.5-Coder-7B-Instruct-GGUF/resolve/main/qwen2.5-coder-7b-instruct-q4_k_m.gguf",
        "509287f78cb4d4cf6b3843734733b914b2c158e43e22a7f4bf5e963800894d3c"),
    # larger models (8.99 GB and 19.85 GB; checksums from the Hugging Face file listing); uncomment to use
    # "qwen2.5-coder-14b-instruct-q4_k_m.gguf": (
    #     "https://huggingface.co/Qwen/Qwen2.5-Coder-14B-Instruct-GGUF/resolve/main/qwen2.5-coder-14b-instruct-q4_k_m.gguf",
    #     "c1e659736d89ac1065fb495330fb824d94001974a4bfa78e7270e43476a8d940"),
    # "qwen2.5-coder-32b-instruct-q4_k_m.gguf": (
    #     "https://huggingface.co/Qwen/Qwen2.5-Coder-32B-Instruct-GGUF/resolve/main/qwen2.5-coder-32b-instruct-q4_k_m.gguf",
    #     "4d64b316b5e6319d9613e0d97935d9ebd631fc7e334da400d00085eca749d085"),
}
LLM_WORKLOADS = ["stackexchange", "se-unix", "se-superuser", "imdb"]   # "stackexchange" = the dba site
LLM_THREADS = 2                           # llama.cpp threads; raise to your physical core count if nothing else runs
LLM_GPU_LAYERS = 0                        # 0 = CPU only (as for the shipped results); -1 = all layers on the GPU
                                          # (needs a CUDA build of llama-cpp-python, see START_HERE.md); or a dict
                                          # per model file, e.g. {"qwen2.5-coder-14b-instruct-q4_k_m.gguf": -1,
                                          # "qwen2.5-coder-32b-instruct-q4_k_m.gguf": 30} for a 12 GB GPU
RUN_CLAUDE = False                        # also let Claude write SQL (needs `ant auth login` or ANTHROPIC_API_KEY)
CLAUDE_MODEL = "claude-opus-5-5"
FACTORIAL_SEEDS = [20261205, 20261206, 20261207, 20261208, 20261209]   # Stack Exchange datasets
IMDB_FACTORIAL_SEEDS = [20261205, 20261206]  # each IMDb seed takes ~2.5-10 h (exact oracle over a 21 GB database)
RUN_FACTORIAL = True                      # the longest step; set False for a first pass
DELETE_ARCHIVES_AFTER_IMPORT = False      # free ~4 GB once the imports are done
START_FROM_SCRATCH = True                 # move the results shipped in the ZIP to results/shipped_reference/ and
                                          # recompute everything on this computer (False = only show the shipped results)
FORCE = False                             # re-run experiments whose outputs already exist
E10_DATASETS = ["se-dba", "se-superuser"]  # end-to-end under load (all four load modes)
E10_IMDB_IDLE = True                      # IMDb only without background load: a trial run there takes ~90-180 s
RUN_STRESS = True                         # E15/E16 start a small extra PostgreSQL (compose.crash.yaml, port 55434)
RUN_WRITEMIX = True                       # E17: needs the se-dba and se-unix imports
RUN_BIRD = True                           # E12: pulls two public Docker images (~1 GB) and copies the dump files out
BIRD_SETS = ["lite", "full"]              # 18 + 22 databases
BUILD_PAPER = False                       # needs latexmk + TeX Live (pdflatex, pgfplots); see paper/README.md
''')

md("## Setup: project root, `.env` settings, helpers")
code(r'''
import hashlib, json, shutil, subprocess, sys, time, urllib.request
from pathlib import Path

import pandas as pd
from IPython.display import Image, Markdown, display


def find_project_root() -> Path:
    for candidate in (Path.cwd().resolve(), *Path.cwd().resolve().parents):
        if (candidate / "pyproject.toml").is_file() and (candidate / "compose.research.yaml").is_file():
            return candidate
    raise RuntimeError("Open this notebook from inside the InvariantGuard-Research folder")


ROOT = find_project_root()
os.chdir(ROOT)
if not (ROOT / ".env").exists():
    shutil.copy(ROOT / ".env.example", ROOT / ".env")
for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
    line = line.strip()
    if line and not line.startswith("#") and "=" in line:
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))
os.environ["PYTHONUNBUFFERED"] = "1"
os.environ["PYTHONIOENCODING"] = "utf-8"
os.environ["PYTHONUTF8"] = "1"                 # Windows: scripts read/write files as UTF-8, not cp1252
assert sys.version_info[:2] == (3, 11), f"Use the project's Python 3.11 kernel (found {sys.version.split()[0]})"
# All experiments must use the persistent research database, never the small test instance.
assert os.environ.get("IG_RESEARCH_ADMIN_URL"), "IG_RESEARCH_ADMIN_URL missing from .env (copy it from .env.example)"


def run(*args, check=True):
    """Run a command, print its output live in this cell, return the exit code."""
    command = [str(a) for a in args]
    print("$", " ".join(command), flush=True)
    started = time.perf_counter()
    process = subprocess.Popen(command, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               text=True, encoding="utf-8", errors="replace", env=os.environ.copy())
    for line in process.stdout:
        print(line, end="", flush=True)
    code = process.wait()
    print(f"-> exit {code} in {time.perf_counter() - started:.1f}s", flush=True)
    if check and code != 0:
        raise RuntimeError(f"command failed with exit code {code}: {' '.join(command)}")
    return code


def py(script, *args, check=True):
    return run(sys.executable, ROOT / "scripts" / script, *args, check=check)


def show_image(relative, width=900):
    path = ROOT / relative
    if path.exists():
        display(Markdown(f"`{relative}`"))
        display(Image(filename=str(path), width=width))
    else:
        print(f"(figure not produced: {relative})")


def show_markdown_section(relative, start, stop=None):
    """Display the part of a Markdown report from the heading `start` to the heading `stop`."""
    path = ROOT / relative
    if not path.exists():
        print(f"({relative} not produced yet)")
        return
    text = path.read_text(encoding="utf-8")
    i = text.find(start)
    if i < 0:
        print(f"(section {start!r} not in {relative})")
        return
    j = text.find(stop, i + len(start)) if stop else -1
    display(Markdown(text[i:j] if j > 0 else text[i:]))


sys.path.insert(0, str(ROOT / "src"))
from invariantguard.experiments.research.realdata import DATASETS as REGISTRY, available  # noqa: E402
from invariantguard.datasets.common import research_admin_url  # noqa: E402

pd.set_option("display.max_columns", 40)
pd.set_option("display.width", 220)
print("project root:", ROOT)
print("python:", sys.executable)
''')

md("""
## Start from scratch (keeps the shipped results)

The ZIP contains the results measured on the build machine.  Every step skips work whose output
already exists, so with those files in place the notebook would only re-display them.  With
`START_FROM_SCRATCH = True` this cell moves them (never deletes) to `results/shipped_reference/`
once, so that every number in this notebook is computed on your computer; compare against
`results/shipped_reference/results/reports/REALDATA_REPORT.md` afterwards.  It does nothing on
later runs (marker file), so an interrupted run resumes instead of starting over.
""")
code(r'''
SHIPPED = [
    "results/realdata",
    "results/extensions/llm",
    "results/reports/REALDATA_REPORT.md",
    "results/reports/figures/realdata",
    *(f"datasets/llm_workload/generations-{w}.jsonl" for w in ["stackexchange", "se-unix", "se-superuser", "imdb"]),
    *(p.relative_to(ROOT).as_posix() for p in sorted((ROOT / "datasets/llm_workload").glob("generations-bird-*.jsonl"))),
    "results/extensions/writemix",
    "results/reports/WRITEMIX_REPORT.md",
    "results/reports/LLM_BIRD.md",
]
REFERENCE = ROOT / "results/shipped_reference"
marker = REFERENCE / "MOVED.txt"
if not START_FROM_SCRATCH:
    print("START_FROM_SCRATCH = False: the shipped results are re-used and only missing steps run")
elif marker.exists():
    print("shipped results were moved earlier:", marker.read_text(encoding="utf-8").strip())
else:
    moved = []
    for rel in SHIPPED:
        source, target = ROOT / rel, REFERENCE / rel
        if source.exists():
            if target.exists():
                raise RuntimeError(f"{target} already exists; move it away by hand")
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(source), str(target))
            moved.append(rel)
    REFERENCE.mkdir(parents=True, exist_ok=True)
    marker.write_text(time.strftime("%Y-%m-%d %H:%M:%S ") + "moved: " + ", ".join(moved) + "\n", encoding="utf-8")
    print("moved to results/shipped_reference/:", *moved, sep="\n  ")
''')

md("## 1. Start PostgreSQL (research instance, persistent volume)")
code(r'''
run("docker", "compose", "-f", "compose.research.yaml", "up", "-d", "--wait")
ADMIN = research_admin_url()
assert ":" + os.environ.get("IG_RESEARCH_PORT", "55433") in ADMIN, "research database not reachable"
print("research database:", ADMIN.split("@")[-1])
''')

md("## 2. Disk and memory check")
code(r'''
import psutil

free_gb = shutil.disk_usage(ROOT).free / 1e9
ram_gb = psutil.virtual_memory().total / 1e9
need = {"dba.stackexchange.com": 3, "unix.stackexchange.com": 6, "superuser.com": 10, "askubuntu.com": 9}
need_gb = sum(need.get(s, 10) for s in SE_SITES) + (25 if IMPORT_IMDB else 0) + 7 + 8   # + models + WAL
print(f"free disk: {free_gb:.1f} GB   needed (approx.): {need_gb} GB   RAM: {ram_gb:.1f} GB")
if free_gb < need_gb:
    print("WARNING: probably not enough disk; drop a site from SE_SITES or set DELETE_ARCHIVES_AFTER_IMPORT = True")
if ram_gb < 14:
    print("WARNING: less than 16 GB RAM; use only the 3B model and lower IG_PG_MEM_LIMIT in .env")
''')

md("""
## 3. Stack Exchange: download and import

`scripts/download_datasets.py` downloads `<site>.7z` from archive.org (resumable, verified against
the published checksums); `scripts/import_stackexchange.py` loads the eight tables into database
`ig_se_<site>` and adds the foreign keys as ON DELETE CASCADE (rows rejected by type checks and
orphans are counted in the import report).  Already imported sites are skipped.
""")
code(r'''
SITE_TO_DATASET = {"dba.stackexchange.com": "se-dba", "unix.stackexchange.com": "se-unix",
                   "superuser.com": "se-superuser", "askubuntu.com": "se-askubuntu"}
rows = []
for site in SE_SITES:
    name = SITE_TO_DATASET[site]
    if available(ADMIN, name):
        print(f"{site}: already imported")
    else:
        py("download_datasets.py", "--site", site)
        py("import_stackexchange.py", "--site", site)
        if DELETE_ARCHIVES_AFTER_IMPORT:
            (ROOT / "datasets/stackexchange/raw" / f"{site}.7z").unlink(missing_ok=True)
    report = ROOT / "results/datasets" / f"stackexchange_{site}_import.json"
    if report.exists():
        r = json.loads(report.read_text())
        for table, entry in r["tables"].items():
            rows.append({"site": site, "table": table, "rows": entry.get("exact_row_count"),
                         "rejected": entry.get("rows_rejected_total")})
display(pd.DataFrame(rows))
''')

md("""
## 4. IMDb: download and import

`scripts/import_imdb.py` downloads the seven files from https://datasets.imdbws.com (resumable,
SHA-256 recorded in `datasets/imdb/raw/download_manifest.json`) and builds database `ig_imdb`:
8 tables with integer keys and 10 ON DELETE CASCADE foreign keys (title → akas / credits /
ratings / episodes, series → episodes, person → credits).  Rows that reference a missing key in
the published files are removed and counted.  **Licence: personal and non-commercial use only.**
""")
code(r'''
if IMPORT_IMDB:
    if available(ADMIN, "imdb"):
        print("IMDb: already imported")
    else:
        names = ["title.basics", "name.basics", "title.akas", "title.principals", "title.crew",
                 "title.episode", "title.ratings"]
        placed = all((ROOT / "datasets/imdb/raw" / f"{n}.tsv.gz").exists() for n in names)
        # files you put there by hand are used as they are (IMDb changes them daily, so no resume onto them)
        py("import_imdb.py", *(["--no-download"] if placed else []))
        if DELETE_ARCHIVES_AFTER_IMPORT:
            for f in (ROOT / "datasets/imdb/raw").glob("*.tsv.gz"):
                f.unlink()
    report = ROOT / "results/datasets/imdb_import.json"
    if report.exists():
        r = json.loads(report.read_text())
        display(pd.DataFrame([{"table": t, **v} for t, v in r["tables"].items()]))
        print("orphan rows removed before adding the FKs:", r["orphans_removed"])
''')

md("## 5. Dataset statistics (rows, size, foreign keys)")
code(r'''
py("run_realdata_suite.py", "--datasets", *DATASETS, "--steps", "datasets")
stats = json.loads((ROOT / "results/realdata/datasets.json").read_text())
display(pd.DataFrame([{"dataset": k, "imported": v.get("imported"), "rows": v.get("rows_total"),
                       "GB": (v.get("database_bytes") or 0) / 1e9, "FKs": v.get("foreign_keys"),
                       "licence": v.get("licence")} for k, v in stats.items()]))
''')

md("""
## 6. Local LLMs: download the models, build `llama-cpp-python`

The models run on the CPU with llama.cpp; no API key and no GPU are needed.  Each file is checked
against its SHA-256 after the download.
""")
code(r'''
def download(url, target, sha256):
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_suffix(target.suffix + ".part")
    if not target.exists():
        done = part.stat().st_size if part.exists() else 0
        request = urllib.request.Request(url, headers={"Range": f"bytes={done}-"} if done else {})
        with urllib.request.urlopen(request) as response, part.open("ab" if done else "wb") as out:
            total = done + int(response.headers.get("Content-Length", 0))
            last = time.time()
            while block := response.read(1 << 20):
                out.write(block)
                done += len(block)
                if time.time() - last > 15:
                    print(f"  {target.name}: {done / 1e9:.2f} / {total / 1e9:.2f} GB", flush=True)
                    last = time.time()
        part.rename(target)
    h = hashlib.sha256()
    with target.open("rb") as f:
        while block := f.read(1 << 24):
            h.update(block)
    assert h.hexdigest() == sha256, f"{target.name}: SHA-256 mismatch, delete it and re-run"
    print(f"{target.name}: OK ({target.stat().st_size / 1e9:.2f} GB, SHA-256 verified)")


for name, (url, sha) in LOCAL_MODELS.items():
    download(url, ROOT / "models" / name, sha)

try:
    import llama_cpp
    print("llama-cpp-python", llama_cpp.__version__)
except ImportError:
    run(sys.executable, "-m", "pip", "install", "llama-cpp-python")   # compiles llama.cpp (~5-10 min)
''')

md("""
## 7. LLM agents write SQL (E9 generation)

For every dataset, 160 natural-language maintenance tasks in 16 categories (precise keys, scoped,
OR-heavy, cascades, broad, vague, UPDATE, INSERT) are sent to each model together with the real
schema.  The model answers with one SQL statement (or declines).  Answers are cached in
`datasets/llm_workload/generations-<workload>.jsonl`; re-running only generates what is missing.
Greedy decoding makes the answers reproducible on the same llama.cpp build.
""")
code(r'''
def gpu_layers(name):
    return LLM_GPU_LAYERS.get(name, 0) if isinstance(LLM_GPU_LAYERS, dict) else LLM_GPU_LAYERS

for name in LOCAL_MODELS:
    py("generate_llm_workload.py", "--backend", "local", "--model-path", f"models/{name}",
       "--threads", LLM_THREADS, "--gpu-layers", gpu_layers(name), "--workloads", *LLM_WORKLOADS)
if RUN_CLAUDE:
    py("generate_llm_workload.py", "--model", CLAUDE_MODEL, "--workloads", *LLM_WORKLOADS)

samples = []
for w in LLM_WORKLOADS:
    path = ROOT / "datasets/llm_workload" / f"generations-{w}.jsonl"
    if path.exists():
        for line in list(path.open(encoding="utf-8"))[:3]:
            g = json.loads(line)
            samples.append({"workload": w, "model": g["model_requested"], "task": g["task"][:80],
                            "decision": g["decision"], "sql": g["sql"][:120]})
display(pd.DataFrame(samples))
''')

md("""
## 8. Main experiment: InvariantGuard vs. competing guards on every dataset

320 template statements per dataset; bounded-delta invariants with K ∈ {0, 1, 10, 100, 1000} on
every relation a statement can change; the exact oracle executes each statement in a rolled-back
transaction.  Guards: InvariantGuard (original, fixed, all extensions, leave-one-out variants) and
four baselines — EXPLAIN-estimate row limit, lint "WHERE required", lint "key-pinned only",
shadow execution only.  *Unsafe executions* = statements that would change more than K rows and
were let through without shadow execution.
""")
code(r'''
py("run_realdata_suite.py", "--datasets", *DATASETS, "--steps", "main", *(["--force"] if FORCE else []))
py("build_realdata_report.py")
show_markdown_section("results/reports/REALDATA_REPORT.md", "## 2.", "## 3.")
show_image("results/reports/figures/realdata/guard_comparison.png")
''')

md("## 8b. Scalability across the dataset sizes")
code(r'''
show_markdown_section("results/reports/REALDATA_REPORT.md", "## 3.", "## 4.")
''')

md("""
## 9. Component attribution: 2⁵ factorial over seeds

All 32 combinations of the five extension components plus the original, for every seed and dataset
(paired design), with Shapley values, leave-one-out effects, 95 % confidence intervals and
Holm-adjusted interaction tests.  This is the longest step.
""")
code(r'''
if RUN_FACTORIAL:
    se = [d for d in DATASETS if d != "imdb"]
    if se:
        py("run_realdata_suite.py", "--datasets", *se, "--steps", "factorial", "--seeds", *map(str, FACTORIAL_SEEDS))
    if "imdb" in DATASETS:
        py("run_realdata_suite.py", "--datasets", "imdb", "--steps", "factorial", "--seeds", *map(str, IMDB_FACTORIAL_SEEDS))
    # analyse all datasets together (each call above only analyses its own datasets)
    py("run_factorial.py", "--analyse-only", "--workloads", *DATASETS, "--output-dir", "results/realdata/factorial")
    py("build_realdata_report.py")
show_markdown_section("results/reports/REALDATA_REPORT.md", "## 4.", "## 5.")
for f in sorted((ROOT / "results/realdata/factorial/figures").glob("factorial_stmt_decided_*.png")):
    show_image(f.relative_to(ROOT), width=700)
''')

md("""
## 10. Verify the SQL the LLM agents wrote (E9 evaluation)

Every answer passes a syntactic gate (one data-modifying statement, known tables), then the exact
oracle and every guard decide on it.
""")
code(r'''
py("run_realdata_suite.py", "--datasets", *DATASETS, "--steps", "llm", check=False)
py("build_realdata_report.py")
show_markdown_section("results/reports/REALDATA_REPORT.md", "## 5.", "## Reading guide")
''')

md("""
## 11. E10: end-to-end latency and throughput under concurrent load

Five guards decide and execute the same statement stream (no guard, shadow only, original,
extended, pessimistic bound) while background clients read, write another table, or write the
agent's table.  Every executed statement is checked against the exact oracle.
""")
code(r'''
force = ["--force"] if FORCE else []
py("run_endtoend.py", "--datasets", *E10_DATASETS, "--statements", "80", *force)
if E10_IMDB_IDLE and "imdb" in DATASETS:
    py("run_endtoend.py", "--datasets", "imdb", "--statements", "40", "--modes", "idle", *force)
py("build_endtoend_report.py")
display(Markdown((ROOT / "results/reports/ENDTOEND_REPORT.md").read_text(encoding="utf-8")))
''')

md("""
## 12. E11: pessimistic cardinality upper bound as a competing guard

A SafeBound/LpBound-*style* bound implemented in this project (not the original systems):
degree-sequence statistics, certified only for what it can bound from exact statistics.
""")
code(r'''
py("run_pessbound.py", "--datasets", *DATASETS, *(["--force"] if FORCE else []))
py("build_realdata_report.py")
''')

md("""
## 12b. E18: count probe (tier 2) — decide more writes without a trial run

For every statement the certificate leaves open, an exact, read-only count of the rows it would
change (cascades included), stopped at 1,001 rows (`src/invariantguard/extensions/count_probe.py`).
Each count is checked against the oracle in the report (column *mismatches*, must be 0); the share
of writes decided without a trial run is shown for probe budgets from 10 ms to 1 s.  Takes about
1–5 min per dataset.  Results: section 6 of `results/reports/REALDATA_REPORT.md`.
""")
code(r'''
py("run_countprobe.py", "--datasets", *DATASETS, *(["--force"] if FORCE else []))
py("build_realdata_report.py")
report = (ROOT / "results/reports/REALDATA_REPORT.md").read_text(encoding="utf-8")
display(Markdown(report[report.index("## 6. Count probe"):report.index("## Reading guide")]))
''')

md("""
## 13. IG-Bench v3: the unsafe admissions, analysed scenario by scenario

Needs the test database (`docker compose -f compose.yaml up -d --wait postgres`).  The historical
run stays in `results/extensions/igbench/`; the run with the sequence-level fixes goes to
`igbench-seqfix/` (and `igbench-seqfix-strict/` with `IG_ESCALATE_UNCOVERED=1`).
""")
code(r'''
run("docker", "compose", "-f", "compose.yaml", "up", "-d", "--wait", "postgres")
py("run_igbench_ablations.py", "--out-dir", "results/extensions/igbench-seqfix")
os.environ["IG_ESCALATE_UNCOVERED"] = "1"
py("run_igbench_ablations.py", "--ablations", "all", "fixed", "--out-dir", "results/extensions/igbench-seqfix-strict")
del os.environ["IG_ESCALATE_UNCOVERED"]
py("build_igbench_analysis.py")
display(Markdown((ROOT / "results/reports/IGBENCH_ANALYSIS.md").read_text(encoding="utf-8")))
''')

md("""
## 14–15. E13 OR-heavy workload (R7) and E14 multi-statement transactions

E13: disjunctions with 2–24 disjuncts and controlled overlap.  E14: transactions of 2–5 statements
that are each within an invariant but may exceed it together; guards decide with the pipeline's
`verify_sequence`, the oracle executes the whole transaction.
""")
code(r'''
py("run_orheavy.py")
display(Markdown((ROOT / "results/reports/ORHEAVY_REPORT.md").read_text(encoding="utf-8")))
py("run_transactions.py", *(["--force"] if FORCE else []))
display(Markdown((ROOT / "results/reports/TRANSACTIONS_REPORT.md").read_text(encoding="utf-8")))
''')

md("""
## 16–17. E15 concurrency / failure injection / crash recovery and E16 schema structure

Both run on a small separate PostgreSQL with a durable volume (`compose.crash.yaml`, port 55434):
part C of E15 kills it with SIGKILL and restarts it.  The research database is never crashed.
""")
code(r'''
if RUN_STRESS:
    run("docker", "compose", "-f", "compose.crash.yaml", "up", "-d", "--wait")
    py("run_stress.py")
    display(Markdown((ROOT / "results/reports/STRESS_REPORT.md").read_text(encoding="utf-8")))
    py("run_structure.py")
    display(Markdown((ROOT / "results/reports/STRUCTURE_REPORT.md").read_text(encoding="utf-8")))
''')

md("""
## 17b. E15 with the count probe (`locked-probe`)

Adds the mode `locked-probe` (the locked executor with the count probe before the trial run) to
the E15 concurrency table; the rows of the other modes are kept.  Needs the small PostgreSQL of
`compose.crash.yaml` (started by the cell above).  About 20–40 min.
""")
code(r'''
if RUN_STRESS:
    run("docker", "compose", "-f", "compose.crash.yaml", "up", "-d", "--wait")
    py("run_stress.py", "--parts", "scaling", "--modes", "locked-probe")
    report = (ROOT / "results/reports/STRESS_REPORT.md").read_text(encoding="utf-8")
    display(Markdown(report[:report.index("## B.")] if "## B." in report else report))
''')

md("""
## 18. E17: writes beyond DELETE

13 families of writes (`INSERT ... VALUES/SELECT`, upserts, `UPDATE` by key and by predicate,
`UPDATE` of a primary key with `ON UPDATE CASCADE`, `DELETE` with `SET NULL` children,
`TRUNCATE` incl. `CASCADE`, `MERGE`, writable CTE), 9 statements each, K ∈ {0, 1, 10, 100, 1000},
row-count and affected-rows invariants.  `se-dba-onupdate` is a copy of `ig_se_dba` whose foreign
keys are `ON UPDATE CASCADE`; the original import is not changed.
""")
code(r'''
if RUN_WRITEMIX:
    py("run_writemix.py")
    display(Markdown((ROOT / "results/reports/WRITEMIX_REPORT.md").read_text(encoding="utf-8")))
''')

md("""
## 19. E12: BIRD-Interact databases with LLM agents

The 295 "Management" tasks of BIRD-Interact (lite 105, full 190; task files shipped in
`datasets/bird_interact/raw/`, CC BY-SA 4.0).  The databases are pg_dump files inside two public
Docker images.  The images are **never run**: `docker create` makes a stopped container, `docker cp`
copies the dump files into `datasets/bird_interact/raw/lite/` and `.../full/`, and the container is
removed.  The importer refuses any dump that could reach outside the database (`COPY ... PROGRAM`,
file access, untrusted languages).
""")
code(r'''
if RUN_BIRD:
    images = {"lite": "shawnxxh/bird-interact-postgresql:v1", "full": "shawnxxh/bird-interact-postgresql-full:v1"}
    for set_name in BIRD_SETS:
        target = ROOT / "datasets/bird_interact/raw" / set_name
        if target.exists() and any(target.iterdir()):
            print(f"BIRD {set_name}: dump files already present")
            continue
        target.mkdir(parents=True, exist_ok=True)
        cid = subprocess.run(["docker", "create", images[set_name]], check=True, capture_output=True,
                             text=True).stdout.strip()
        try:
            run("docker", "cp", f"{cid}:/docker-entrypoint-initdb.d/.", str(target))
        finally:
            run("docker", "rm", cid)
    py("import_bird_interact.py", "--sets", *BIRD_SETS)
    report = json.loads((ROOT / "results/datasets/bird_interact_import.json").read_text(encoding="utf-8"))
    bird = sorted(f"bird-{i['set']}-{i['bird_database']}" for i in report.values() if i["set"] in BIRD_SETS)
    print(len(bird), "BIRD databases imported")
    for name in LOCAL_MODELS:
        py("generate_llm_workload.py", "--backend", "local", "--model-path", f"models/{name}",
           "--threads", LLM_THREADS, "--gpu-layers", gpu_layers(name), "--workloads", *bird)
    models = [name.removesuffix(".gguf") for name in LOCAL_MODELS]
    py("run_llm_workload.py", "--workloads", *bird, "--models", *models, "--report", "bird", check=False)
    display(Markdown((ROOT / "results/reports/LLM_BIRD.md").read_text(encoding="utf-8")[:8000]))
''')

md("""
## 20. Build the paper (optional)

Needs `latexmk` and TeX Live with `pgfplots` and `mathptmx` (Windows: MiKTeX or TeX Live; Linux:
`sudo apt install texlive-latex-extra texlive-pictures texlive-publishers latexmk`).
The PDF is written to `paper/main.pdf`.  The numbers in the paper are those of the shipped results;
if yours differ, compare `results/shipped_reference/` with `results/`.
""")
code(r'''
if BUILD_PAPER:
    subprocess.run(["latexmk", "-pdf", "-interaction=nonstopmode", "-halt-on-error", "main.tex"],
                   cwd=ROOT / "paper", check=True)
    print("paper/main.pdf written")
''')

md("## 21. Full report")
code(r'''
display(Markdown((ROOT / "results/reports/REALDATA_REPORT.md").read_text(encoding="utf-8")))
''')


def main() -> None:
    nb = new_notebook()
    nb.cells = [new_markdown_cell(src) if kind == "md" else new_code_cell(src) for kind, src in CELLS]
    nb.metadata = {
        "invariantguard": {"run_in_order": True, "stored_results": False},
        "kernelspec": {"display_name": "InvariantGuard (Python 3.11)", "language": "python", "name": "python3"},
        "language_info": {"name": "python", "version": "3.11"},
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    nbformat.write(nb, OUT)
    print(f"{OUT.relative_to(ROOT)}: {len(nb.cells)} cells")


if __name__ == "__main__":
    main()
