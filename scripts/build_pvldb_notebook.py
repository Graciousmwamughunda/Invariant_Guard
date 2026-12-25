#!/usr/bin/env python3
"""Write notebooks/30_pvldb_full_evaluation.ipynb (the complete PVLDB evaluation, E01-E18)."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "notebooks/30_pvldb_full_evaluation.ipynb"
cells: list[dict] = []


def md(text: str) -> None:
    cells.append({"cell_type": "markdown", "metadata": {}, "source": text.strip("\n")})


def code(text: str) -> None:
    cells.append({"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [],
                  "source": text.strip("\n")})


md(r"""
# InvariantGuard — complete PVLDB evaluation (E01–E18)

One notebook that runs **every experiment of the paper on this computer** and writes the results
into this folder only.  Run it top to bottom (*Run → Run All Cells*); every phase can be switched
off in the parameter cell and re-run later — finished outputs are detected and skipped.

**Where the results go.**  This folder is a fresh copy of the code (from the ZIP), so its
`results/` starts empty and nothing here touches the results of your earlier checkout.  At the end,
phase P16 copies everything into **`pvldb_results/`**, one folder per experiment plus `data/`
(raw files), `environment.json`, logs, resource use and `MANIFEST.sha256` — that folder is what
you push to the public repository.

| # | experiment | phases | main scripts |
|---|---|---|---|
| E01 | Safety and soundness | P6, P7, P12 | `run_correctness.py`, `run_realdata_suite.py --steps main`, IG-Bench |
| E02 | Adversarial and edge cases | P4, P12 | pytest (property-based, adversarial), IG-Bench v3, OR-heavy, transactions, write mix |
| E03 | Cascade completeness and effect amplification | P5, P11 | Theorem 4.4 tests, `run_structure.py` (depth/fan-out/diamonds/self-reference) |
| E04 | Admission coverage and false rejections | P6 | main experiment + count probe |
| E05 | End-to-end latency and throughput | P10 | `run_endtoend.py` (4 load modes × 5 guards) |
| E06 | Scalability (size and schema complexity) | P11 | `run_scalability.py` (10⁵–10⁷ rows), 4 real databases (1–21 GB), `run_structure.py` |
| E07 | Concurrency and TOCTOU | P5, P13 | Theorem 4.7 tests, `run_concurrency.py`, `run_stress.py`, `run_contention.py` |
| E08 | Anytime verification and decision budget | P8 | `run_aci.py --v2`, count-probe budgets |
| E09 | Ablation of the components | P8, P9 | 2⁵ factorial over seeds, ACI ablation |
| E10 | Cross-schema / cross-workload generalization | P2, P3, P7 | 3 Stack Exchange sites, IMDb, 40 BIRD-Interact databases, template + LLM SQL |
| E11 | Comparison with existing safeguards | P6, P10 | EXPLAIN-estimate, lint rules, shadow only, pessimistic bound (SafeBound/LpBound-style) |
| E12 | Resource consumption | every phase, P14 | resource monitor around every command; verification cost per statement |
| E13 | Formal guarantee validation | P4, P5 | Theorem 4.4 / 4.7 tests incl. premises; oracle checks of count probe and ACI |
| E14 | False positives / false negatives | P14 | `pvldb_analysis.py` (confusion matrices, Wilson intervals) |
| E15 | Failure recovery and fault injection | P13 | `run_stress.py` parts *failures* and *crash* (SIGKILL of PostgreSQL) |
| E16 | Baseline fairness | P14 | same statements/oracle for all; EXPLAIN guard with oracle-tuned margin |
| E17 | Reproducibility and statistics | P9, P14 | seeds, ACI repetitions, bootstrap intervals, environment + checksums |
| E18 | LLM agents with the largest Qwen2.5-Coder models (added) | P3, P7 | `generate_llm_workload.py --backend local`, `run_llm_workload.py` |

### Before you start

1. **Unzip on drive D:**, e.g. `D:\InvariantGuard-PVLDB\` (the parameter cell checks this).
2. **Docker Desktop** running, with its disk image on D: (*Settings → Resources → Advanced → Disk image
   location*), and at most ~12–14 GB of memory for Docker (do not give it all of the RAM).
3. **Python 3.11 environment.**  Either re-use the one of your earlier checkout (it has every
   package, incl. `llama-cpp-python`):

   `D:\InvariantGuard-Research\.venv\Scripts\python.exe -m jupyter lab notebooks\30_pvldb_full_evaluation.ipynb`

   started **from this folder**, or create a new one here with `scripts\install.ps1`.  The setup
   cell puts this folder's `src/` first on `PYTHONPATH`, so the code of this folder is the one that
   runs (it checks that).
4. **Re-use instead of re-download.**  `PREVIOUS_REPO` (below) points to your earlier checkout:
   already imported databases are found in the same PostgreSQL volume; model files, BIRD dump files
   and, if you want, the cached LLM answers are read from there (read-only).

### Time (rough, 16-core desktop; the LLM generation dominates)

| phase | what | time |
|---|---|---|
| P1–P2 | PostgreSQL, datasets (skipped if imported) | minutes (import from scratch: ~1.5 h) |
| P3 | Qwen2.5-Coder-32B + 14B write SQL, 4 databases × 160 tasks (cached; re-used if present) | CPU: 1–3 days for 32B; GPU: hours |
| P4–P5 | test suite, theorem tests | 1–2 h |
| P6–P7 | synthetic E1–E5, main real-data experiment, pessimistic bound, count probe, LLM SQL check | 3–6 h (IMDb is the longest) |
| P8 | ACI v2 + ablation | 2–4 h |
| P9 | 2⁵ factorial (5 seeds SE, 2 IMDb) + ACI stability | 12–30 h |
| P10 | end-to-end under load | 3–8 h |
| P11–P13 | scalability, structure, adversarial workloads, concurrency, fault injection, contention | 8–12 h |
| P14–P16 | analyses, reports, collection | < 30 min |
""")

md("## 0. Parameters — edit, then run all cells")
code(r'''
import os

# --- where things are ---------------------------------------------------------------------------
REQUIRED_DRIVE = "D:"                          # this folder, temporary files and pip cache must be on D:
PREVIOUS_REPO = r"D:\InvariantGuard-Research"  # earlier checkout: read-only source of downloads/models/answers ("" = none)
MODELS_DIR = r"D:\InvariantGuard-Research\models"   # GGUF files (downloaded here if missing)

# --- datasets -----------------------------------------------------------------------------------
SE_SITES = ["dba.stackexchange.com", "unix.stackexchange.com", "superuser.com"]
IMPORT_IMDB = True                             # ~2 GB download, ~21 GB database (personal / non-commercial use only)
DATASETS = ["se-dba", "se-unix", "se-superuser", "imdb"]
RUN_BIRD = True                                # 40 BIRD-Interact databases (dump files from PREVIOUS_REPO or Docker image)
BIRD_SETS = ["lite", "full"]

# --- LLM agents: the largest Qwen2.5-Coder models -------------------------------------------------
LOCAL_MODELS = {                               # file -> (URL, SHA-256); the 32B model is the largest Qwen2.5-Coder
    "qwen2.5-coder-32b-instruct-q4_k_m.gguf": (
        "https://huggingface.co/Qwen/Qwen2.5-Coder-32B-Instruct-GGUF/resolve/main/qwen2.5-coder-32b-instruct-q4_k_m.gguf",
        "4d64b316b5e6319d9613e0d97935d9ebd631fc7e334da400d00085eca749d085"),
    "qwen2.5-coder-14b-instruct-q4_k_m.gguf": (
        "https://huggingface.co/Qwen/Qwen2.5-Coder-14B-Instruct-GGUF/resolve/main/qwen2.5-coder-14b-instruct-q4_k_m.gguf",
        "c1e659736d89ac1065fb495330fb824d94001974a4bfa78e7270e43476a8d940"),
}
LLM_WORKLOADS = ["stackexchange", "se-unix", "se-superuser", "imdb"]   # "stackexchange" = the dba site
REUSE_LLM_ANSWERS = True       # copy cached answers from PREVIOUS_REPO/datasets/llm_workload first (only missing ones are generated)
LLM_ON_BIRD = False            # also let the models write SQL for the 40 BIRD databases (very long with 32B on a CPU)
LLM_THREADS = 8                # llama.cpp threads (physical cores minus what PostgreSQL needs)
LLM_GPU_LAYERS = 0             # 0 = CPU; -1 = all layers on the GPU (CUDA build of llama-cpp-python);
                               # or per file, e.g. {"qwen2.5-coder-32b-instruct-q4_k_m.gguf": 30}
MODEL_TAGS = ["template", "14b", "32b"]       # workloads used by ACI stability and contention

# --- phases (True = run) ------------------------------------------------------------------------
RUN = {
    "P2_datasets": True, "P3_llm_generation": True, "P4_test_suite": True, "P5_theorems": True,
    "P6_main": True, "P7_llm_check": True, "P8_aci": True, "P9_factorial": True, "P9_aci_stability": True,
    "P10_endtoend": True, "P11_scalability": True, "P12_adversarial": True, "P13_concurrency": True,
}
# --- sizes (the values of the paper) ------------------------------------------------------------
SYNTHETIC_ROWS, SYNTHETIC_STATEMENTS, SE_STATEMENTS = 100_000, 400, 320
SCALE_ROWS = ["100000", "1000000", "10000000"]        # add "50000000" if you have ~40 GB more disk
SCALE_STATEMENTS = 120
CONCURRENCY_TRIALS = 30
THEOREM_CASES = 200                                   # random cases per generator in the Theorem 4.4 tests
FACTORIAL_SEEDS = [20261205, 20261206, 20261207, 20261208, 20261209]
IMDB_FACTORIAL_SEEDS = [20261205, 20261206]
ACI_BUDGET_MS = 1000                                  # recording budget; reports read 5 ms ... 1 s from it
ACI_ABLATION_DATASETS = ["se-dba", "se-superuser", "se-unix"]
STABILITY_REPEAT = 3
E10_DATASETS = ["se-dba", "se-superuser"]; E10_IMDB_IDLE = True
CONTENTION = dict(dataset="se-dba", statements=120, rates=[0, 1, 10, 100], agents=[1, 4, 16], budget_ms=100)
BOOTSTRAP = 1000
FORCE = False                                         # re-run steps whose outputs exist
''')

md("## Setup: project root, drive D:, `.env`, helpers, resource monitor")
code(r'''
import hashlib, json, shutil, subprocess, sys, time, urllib.request
from pathlib import Path

import pandas as pd
from IPython.display import Image, Markdown, display


def find_project_root() -> Path:
    for candidate in (Path.cwd().resolve(), *Path.cwd().resolve().parents):
        if (candidate / "pyproject.toml").is_file() and (candidate / "scripts" / "pvldb_tools.py").is_file():
            return candidate
    raise RuntimeError("Open this notebook from inside the unzipped InvariantGuard-PVLDB folder")


ROOT = find_project_root()
os.chdir(ROOT)
if os.name == "nt" and REQUIRED_DRIVE:
    assert str(ROOT).upper().startswith(REQUIRED_DRIVE.upper()), f"unzip this folder on {REQUIRED_DRIVE} (found {ROOT})"
PREV = Path(PREVIOUS_REPO) if PREVIOUS_REPO else None
if PREV and PREV.resolve() == ROOT:
    raise RuntimeError("PREVIOUS_REPO must be your earlier checkout, not this folder")
if PREV and not PREV.exists():
    print(f"PREVIOUS_REPO {PREV} not found: everything is downloaded/generated here")
    PREV = None

# temporary files and caches on the same drive as this folder
TMP = ROOT / ".tmp"; TMP.mkdir(exist_ok=True)
for key in ("TMP", "TEMP", "TMPDIR"):
    os.environ[key] = str(TMP)
os.environ["PIP_CACHE_DIR"] = str(ROOT / ".pip-cache")

# .env: this folder's own, else a copy of the earlier checkout's (your memory settings), else the example
if not (ROOT / ".env").exists():
    shutil.copy(PREV / ".env" if PREV and (PREV / ".env").exists() else ROOT / ".env.example", ROOT / ".env")
for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
    line = line.strip()
    if line and not line.startswith("#") and "=" in line:
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))
os.environ.update(PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
# this folder's code first, also for pytest and every script (an editable install of the earlier checkout is shadowed)
os.environ["PYTHONPATH"] = os.pathsep.join([str(ROOT / "src"), str(ROOT / "scripts")] +
                                           ([os.environ["PYTHONPATH"]] if os.environ.get("PYTHONPATH") else []))
assert sys.version_info[:2] == (3, 11), f"Use the project's Python 3.11 kernel (found {sys.version.split()[0]})"
assert os.environ.get("IG_RESEARCH_ADMIN_URL"), "IG_RESEARCH_ADMIN_URL missing from .env"
mem = os.environ.get("IG_PG_MEM_LIMIT", "12g")
print("PostgreSQL memory limit (IG_PG_MEM_LIMIT):", mem)

sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts")]
where = subprocess.run([sys.executable, "-c", "import invariantguard; print(invariantguard.__file__)"],
                       capture_output=True, text=True, env=os.environ.copy()).stdout.strip()
assert where and Path(where).resolve().is_relative_to(ROOT), f"invariantguard imported from {where}, not from {ROOT}"

from pvldb_tools import Runner, environment_snapshot  # noqa: E402
from invariantguard.datasets.common import research_admin_url  # noqa: E402

R = Runner(ROOT, admin_url=os.environ["IG_RESEARCH_ADMIN_URL"])
force = ["--force"] if FORCE else []


def py(label, script, *args, check=True, env=None):
    """Run scripts/<script> with live output; log, exit code and resource use go to results/pvldb/."""
    return R.py(label, script, *args, check=check, env=env)


def run(label, *args, check=True, env=None):
    return R.run(label, *args, check=check, env=env)


def show(relative, start=None, stop=None, limit=12000):
    path = ROOT / relative
    if not path.exists():
        print(f"({relative} not produced yet)"); return
    text = path.read_text(encoding="utf-8")
    if start:
        i = text.find(start)
        if i < 0:
            print(f"(section {start!r} not in {relative})"); return
        j = text.find(stop, i + len(start)) if stop else -1
        text = text[i:j] if j > 0 else text[i:]
    display(Markdown(text[:limit] + ("\n\n*(truncated; full file: `" + relative + "`)*" if len(text) > limit else "")))


def show_image(relative, width=850):
    path = ROOT / relative
    if path.exists():
        display(Markdown(f"`{relative}`")); display(Image(filename=str(path), width=width))
    else:
        print(f"(figure not produced: {relative})")


def phase(name):
    if RUN.get(name, True):
        return True
    print(f"{name} switched off (RUN[{name!r}] = False)")
    return False


pd.set_option("display.max_columns", 40); pd.set_option("display.width", 220)
print("project root:", ROOT)
print("python:", sys.executable)
print("invariantguard from:", where)
print("earlier checkout:", PREV)
''')

md("## P1. PostgreSQL (research instance, test instance, crash-test instance) and environment record")
code(r'''
import psutil

if subprocess.run(["docker", "info"], capture_output=True).returncode != 0:
    raise RuntimeError("Docker is not running: start Docker Desktop and re-run this cell")
run("docker-research", "docker", "compose", "-f", "compose.research.yaml", "up", "-d", "--wait")
run("docker-test", "docker", "compose", "-f", "compose.yaml", "up", "-d", "--wait", "postgres", check=False)
ADMIN = research_admin_url()
assert ":" + os.environ.get("IG_RESEARCH_PORT", "55433") in ADMIN, "research database not reachable"
TEST_URL = os.environ.get("DATABASE_URL", "postgresql://invariantguard:invariantguard_dev_only@127.0.0.1:55432/invariantguard")
TEST_ENV = {**os.environ, "DATABASE_URL": TEST_URL}

free = shutil.disk_usage(ROOT).free / 1e9
print(f"free on {ROOT.drive or ROOT.anchor}: {free:.0f} GB   RAM: {psutil.virtual_memory().total / 1e9:.0f} GB")
if free < 120:
    print("WARNING: the full run needs roughly 120 GB free (databases already imported: ~60 GB)")
snap = environment_snapshot(ADMIN, extra={"parameters": {k: v for k, v in globals().items()
                                                        if k.isupper() and "URL" not in k and isinstance(v, (int, float, str, list, dict, bool))}})
print("environment recorded:", snap["platform"], "|", snap["logical_cpus"], "CPUs |", snap["postgresql_version"])
''')

md(r"""
## P2. Datasets (E10): Stack Exchange ×3, IMDb, BIRD-Interact — imported once, re-used afterwards

Databases already in the PostgreSQL volume (from your earlier checkout) are detected and **not**
imported again.  Their import reports (row counts, checksums, rejected rows) are copied from the
earlier checkout into `results/datasets/` as dataset provenance.  Licences: Stack Exchange and
BIRD-Interact CC BY-SA 4.0; IMDb personal and non-commercial use only — never put IMDb files in
the public repository (the collector leaves them out).
""")
code(r'''
from invariantguard.experiments.research.realdata import available

if phase("P2_datasets"):
    (ROOT / "results/datasets").mkdir(parents=True, exist_ok=True)
    if PREV and (PREV / "results/datasets").exists():
        for f in (PREV / "results/datasets").glob("*.json"):
            if not (ROOT / "results/datasets" / f.name).exists():
                shutil.copy2(f, ROOT / "results/datasets" / f.name)
    SITE_TO_DATASET = {"dba.stackexchange.com": "se-dba", "unix.stackexchange.com": "se-unix",
                       "superuser.com": "se-superuser", "askubuntu.com": "se-askubuntu"}
    for site in SE_SITES:
        if available(ADMIN, SITE_TO_DATASET[site]):
            print(f"{site}: already imported"); continue
        raw = ROOT / "datasets/stackexchange/raw"
        if PREV and (PREV / "datasets/stackexchange/raw" / f"{site}.7z").exists() and not (raw / f"{site}.7z").exists():
            raw.mkdir(parents=True, exist_ok=True)
            shutil.copy2(PREV / "datasets/stackexchange/raw" / f"{site}.7z", raw / f"{site}.7z")
        py(f"download-{site}", "download_datasets.py", "--site", site)
        py(f"import-{site}", "import_stackexchange.py", "--site", site)
    if IMPORT_IMDB:
        if available(ADMIN, "imdb"):
            print("IMDb: already imported")
        else:
            names = ["title.basics", "name.basics", "title.akas", "title.principals", "title.crew", "title.episode", "title.ratings"]
            raw = ROOT / "datasets/imdb/raw"; raw.mkdir(parents=True, exist_ok=True)
            if PREV:
                for n in names:
                    src = PREV / "datasets/imdb/raw" / f"{n}.tsv.gz"
                    if src.exists() and not (raw / src.name).exists():
                        shutil.copy2(src, raw / src.name)
            placed = all((raw / f"{n}.tsv.gz").exists() for n in names)
            py("import-imdb", "import_imdb.py", *(["--no-download"] if placed else []))
    if RUN_BIRD:
        images = {"lite": "shawnxxh/bird-interact-postgresql:v1", "full": "shawnxxh/bird-interact-postgresql-full:v1"}
        for set_name in BIRD_SETS:
            target = ROOT / "datasets/bird_interact/raw" / set_name
            if target.exists() and any(target.iterdir()):
                continue
            if PREV and (PREV / "datasets/bird_interact/raw" / set_name).exists():
                shutil.copytree(PREV / "datasets/bird_interact/raw" / set_name, target, dirs_exist_ok=True)
                continue
            target.mkdir(parents=True, exist_ok=True)   # the images are never run: docker create + docker cp only
            cid = subprocess.run(["docker", "create", images[set_name]], check=True, capture_output=True, text=True).stdout.strip()
            try:
                run(f"bird-copy-{set_name}", "docker", "cp", f"{cid}:/docker-entrypoint-initdb.d/.", str(target))
            finally:
                subprocess.run(["docker", "rm", cid], capture_output=True)
        py("import-bird", "import_bird_interact.py", "--sets", *BIRD_SETS)
    py("dataset-stats", "run_realdata_suite.py", "--datasets", *DATASETS, "--steps", "datasets")
    stats = json.loads((ROOT / "results/realdata/datasets.json").read_text())
    display(pd.DataFrame([{"dataset": k, "imported": v.get("imported"), "rows": v.get("rows_total"),
                           "GB": round((v.get("database_bytes") or 0) / 1e9, 2), "FKs": v.get("foreign_keys"),
                           "licence": v.get("licence")} for k, v in stats.items()]))
''')

md(r"""
## P3. LLM agents write SQL (E10, E18): Qwen2.5-Coder-32B-Instruct and -14B-Instruct

160 natural-language maintenance tasks per database (16 categories), the real schema in the prompt,
greedy decoding (reproducible on the same llama.cpp build).  Answers are cached in
`datasets/llm_workload/generations-<workload>.jsonl`; with `REUSE_LLM_ANSWERS` the cached answers of
your earlier checkout are copied first and only missing ones are generated.  Model files are read
from `MODELS_DIR` (downloaded there if missing, SHA-256 checked).
""")
code(r'''
def download(url, target, sha256):
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_suffix(target.suffix + ".part")
    if not target.exists():
        done = part.stat().st_size if part.exists() else 0
        request = urllib.request.Request(url, headers={"Range": f"bytes={done}-"} if done else {})
        with urllib.request.urlopen(request) as response, part.open("ab" if done else "wb") as out:
            total, last = done + int(response.headers.get("Content-Length", 0)), time.time()
            while block := response.read(1 << 20):
                out.write(block); done += len(block)
                if time.time() - last > 30:
                    print(f"  {target.name}: {done / 1e9:.2f} / {total / 1e9:.2f} GB", flush=True); last = time.time()
        part.rename(target)
    h = hashlib.sha256()
    with target.open("rb") as f:
        while block := f.read(1 << 24):
            h.update(block)
    assert h.hexdigest() == sha256, f"{target.name}: SHA-256 mismatch, delete it and re-run"
    print(f"{target.name}: OK ({target.stat().st_size / 1e9:.2f} GB, SHA-256 verified)")


def gpu_layers(name):
    return LLM_GPU_LAYERS.get(name, 0) if isinstance(LLM_GPU_LAYERS, dict) else LLM_GPU_LAYERS


if phase("P3_llm_generation"):
    for name, (url, sha) in LOCAL_MODELS.items():
        download(url, Path(MODELS_DIR) / name, sha)
    try:
        import llama_cpp
        print("llama-cpp-python", llama_cpp.__version__)
    except ImportError:
        run("pip-llama", sys.executable, "-m", "pip", "install", "llama-cpp-python")
    gen = ROOT / "datasets/llm_workload"; gen.mkdir(parents=True, exist_ok=True)
    if REUSE_LLM_ANSWERS and PREV and (PREV / "datasets/llm_workload").exists():
        for f in (PREV / "datasets/llm_workload").glob("generations-*.jsonl"):
            if not (gen / f.name).exists():
                shutil.copy2(f, gen / f.name)
        print("cached answers copied from", PREV / "datasets/llm_workload")
    workloads = list(LLM_WORKLOADS)
    if LLM_ON_BIRD and RUN_BIRD and (ROOT / "results/datasets/bird_interact_import.json").exists():
        report = json.loads((ROOT / "results/datasets/bird_interact_import.json").read_text(encoding="utf-8"))
        workloads += sorted(f"bird-{i['set']}-{i['bird_database']}" for i in report.values() if i["set"] in BIRD_SETS)
    for name in LOCAL_MODELS:
        py(f"llm-generate-{name.split('-instruct')[0]}", "generate_llm_workload.py", "--backend", "local",
           "--model-path", Path(MODELS_DIR) / name, "--threads", LLM_THREADS, "--gpu-layers", gpu_layers(name),
           "--workloads", *workloads)
    samples = []
    for w in LLM_WORKLOADS:
        path = gen / f"generations-{w}.jsonl"
        if path.exists():
            rows = [json.loads(l) for l in path.open(encoding="utf-8")]
            for m in sorted({r["model_requested"] for r in rows}):
                mine = [r for r in rows if r["model_requested"] == m]
                samples.append({"workload": w, "model": m, "answers": len(mine),
                                **{f"decision={d}": n for d, n in pd.Series([r.get("decision") for r in mine]).value_counts().items()}})
    display(pd.DataFrame(samples))
''')

md(r"""
## P4. Test suite (E02, E13): unit, integration, safety, property-based and adversarial tests

Runs every test against the disposable test PostgreSQL (`compose.yaml`).  Four tests fail in the
original code and are kept (not removed); anything else that fails is listed.
""")
code(r'''
import xml.etree.ElementTree as ET

KNOWN_ORIGINAL_FAILURES = {
    "tests/integration/test_m4_ground_truth.py::test_reference_ground_truth_resolves_every_candidate_category",
    "tests/integration/test_m4_ground_truth.py::test_oracle_evaluates_only_invariants_relevant_to_the_action",
    "tests/unit/test_m2_engine.py::test_irrelevant_invariants_are_not_checked",
    "tests/unit/test_m6_runner_gate.py::test_experiment_runner_rejects_pending_candidates_before_database_access",
}


def junit_table(path):
    rows = []
    for case in ET.parse(path).getroot().iter("testcase"):
        status = "passed"
        for tag in ("failure", "error", "skipped"):
            node = case.find(tag)
            if node is not None:
                msg = (node.get("message") or "") + (node.get("type") or "")
                status = "xfailed" if "xfail" in msg.lower() else tag
                break
        rows.append({"test": case.get("classname", "").replace(".", "/") + ".py::" + case.get("name", ""),
                     "status": status, "seconds": float(case.get("time", 0))})
    return pd.DataFrame(rows)


if phase("P4_test_suite"):
    junit = ROOT / "results/tests/full_suite_junit.xml"; junit.parent.mkdir(parents=True, exist_ok=True)
    run("pytest-full", sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", f"--junitxml={junit}",
        "--ignore=tests/research/test_theorem_cascade_pg.py", "--ignore=tests/research/test_theorem_e2e_pg.py",
        check=False, env=TEST_ENV)
    t = junit_table(junit)
    failed = set(t[t.status.isin(["failure", "error"])].test)
    unexpected = sorted(failed - KNOWN_ORIGINAL_FAILURES)
    summary = {"passed": int((t.status == "passed").sum()), "failed": len(failed),
               "pre-existing (original code)": len(failed & KNOWN_ORIGINAL_FAILURES),
               "unexpected": len(unexpected), "skipped": int((t.status == "skipped").sum()), "xfailed": int((t.status == "xfailed").sum())}
    (ROOT / "results/tests/full_suite_summary.json").write_text(json.dumps({**summary, "unexpected_tests": unexpected}, indent=2))
    display(pd.DataFrame([summary]))
    print("UNEXPECTED FAILURES:", *unexpected, sep="\n  ") if unexpected else print("OK: only the pre-existing original failures")
''')

md(r"""
## P5. Theorems 4.4 and 4.7 against PostgreSQL (E03, E07, E13)

* **Theorem 4.4** (`tests/research/test_theorem_cascade_pg.py`): random FK graphs with cycles,
  cyclic data, commuting and non-commuting diamonds, dominance and shortcut residuals, self-referencing
  forests (shallow, deep, cyclic, two self edges), 7–9 incoming edges, forced early widening; every
  per-relation bound is checked against the rows PostgreSQL actually deleted / modified.
* **Theorem 4.7** (`tests/research/test_theorem_e2e_pg.py`): writers that commit before the lock,
  are in flight, start after the lock, cascade in from an unlocked parent, move rows into the
  predicate, or write a table read in a sub-query — × 4 executor configurations × 3 isolation levels.
  Two *premise* tests are expected to fail (xfail): DDL after the snapshot, and an invariant that
  reads an undeclared table — they show why the theorem states these premises.
""")
code(r'''
if phase("P5_theorems"):
    TH = ROOT / "results/theorems"; TH.mkdir(parents=True, exist_ok=True)
    env = {**TEST_ENV, "IG_THEOREM_CASES": str(THEOREM_CASES)}
    run("theorem-4.4-cascade", sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-p", "no:randomly",
        "--junitxml", TH / "cascade_junit.xml", "tests/research/test_theorem_cascade_pg.py", check=False, env=env)
    run("theorem-4.7-locked-executor", sys.executable, "-m", "pytest", "-q", "-rxX", "-p", "no:cacheprovider",
        "--junitxml", TH / "e2e_junit.xml", "tests/research/test_theorem_e2e_pg.py", check=False, env=TEST_ENV)
    for name in ("cascade", "e2e"):
        path = TH / f"{name}_junit.xml"
        if path.exists():
            t = junit_table(path)
            t["group"] = t.test.str.extract(r"::test_([a-z0-9_]+?)(?:\[|$)")[0]
            display(Markdown(f"**{name}**"), t.groupby(["group", "status"]).size().unstack(fill_value=0))
    if (TH / "cascade_paths.json").exists():
        tally = json.loads((TH / "cascade_paths.json").read_text(encoding="utf-8"))
        display(pd.Series(tally["tally"]).to_frame("cases exercising this code path"))
        print("bound violations recorded:", len(tally["failures"]))
''')

md(r"""
## P6. Safety, coverage and comparison with existing safeguards (E01, E04, E11)

* Synthetic + Stack Exchange correctness, precision, coverage, latency, storage (E1–E5, E8 of the
  extension; `run_correctness.py`, `run_precision.py`).
* **Main real-data experiment**: 320 template statements per database, invariants with
  K ∈ {0, 1, 10, 100, 1000} on every relation a statement can change, the exact oracle executes every
  statement in a rolled-back transaction.  Guards: InvariantGuard configurations and the baselines
  EXPLAIN-estimate row limit, lint *WHERE required*, lint *key-pinned only*, shadow execution only.
* Pessimistic cardinality bound (SafeBound/LpBound-*style*, implemented in this project) and the
  count probe (tier 2, checked against the oracle: the *mismatches* column must be 0).
""")
code(r'''
if phase("P6_main"):
    py("E1-E5-synthetic-correctness", "run_correctness.py", "--synthetic-rows", SYNTHETIC_ROWS,
       "--synthetic-statements", SYNTHETIC_STATEMENTS, "--se-statements", SE_STATEMENTS, check=False)
    py("E2-precision", "run_precision.py", check=False)
    py("main-realdata", "run_realdata_suite.py", "--datasets", *DATASETS, "--steps", "main", *force)
    py("pessimistic-bound", "run_pessbound.py", "--datasets", *DATASETS, *force)
    py("count-probe", "run_countprobe.py", "--datasets", *DATASETS, *force)
    py("report-realdata", "build_realdata_report.py")
    show("results/reports/REALDATA_REPORT.md", "## 2.", "## 3.")
    show_image("results/reports/figures/realdata/guard_comparison.png")
    show("results/reports/REALDATA_REPORT.md", "## 6. Count probe", "## Reading guide")
''')

md("## P7. SQL written by the LLM agents, checked by every guard and the oracle (E10, E18)")
code(r'''
if phase("P7_llm_check"):
    models = [n.removesuffix(".gguf") for n in LOCAL_MODELS]
    imported = [w for w, d in {"stackexchange": "se-dba", "se-unix": "se-unix", "se-superuser": "se-superuser",
                               "imdb": "imdb"}.items() if w in LLM_WORKLOADS and available(ADMIN, d)]
    py("llm-check", "run_llm_workload.py", "--workloads", *imported, "--models", *models, check=False)
    if RUN_BIRD and LLM_ON_BIRD and (ROOT / "results/datasets/bird_interact_import.json").exists():
        report = json.loads((ROOT / "results/datasets/bird_interact_import.json").read_text(encoding="utf-8"))
        bird = sorted(f"bird-{i['set']}-{i['bird_database']}" for i in report.values() if i["set"] in BIRD_SETS)
        models = [n.removesuffix(".gguf") for n in LOCAL_MODELS]
        py("llm-check-bird", "run_llm_workload.py", "--workloads", *bird, "--models", *models, "--report", "bird", check=False)
    py("report-realdata", "build_realdata_report.py")
    show("results/reports/REALDATA_REPORT.md", "## 5.", "## 6.")
''')

md(r"""
## P8. Anytime verification and decision budget (E08) and the ACI ablation (E09)

ACI v2 on every dataset and every LLM run (recording budget `ACI_BUDGET_MS`; the report reads every
budget from 5 ms up), then the ablation *full / no certificate / no counting / independent
evaluation* on the three Stack Exchange template workloads.  Soundness tests of every configuration
run first.
""")
code(r'''
if phase("P8_aci"):
    run("aci-soundness-tests", sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
        "tests/research/test_anytime_interval_pg.py", "tests/research/test_count_probe_pg.py", check=False, env=TEST_ENV)
    py("aci-v2", "run_aci.py", "--v2", "--datasets", *DATASETS, "--budget-ms", ACI_BUDGET_MS, *force)
    py("aci-ablation", "run_aci.py", "--ablation", "--datasets", *ACI_ABLATION_DATASETS, "--budget-ms", ACI_BUDGET_MS, *force)
    py("aci-report", "run_aci.py", "--report-only", check=False)
    show("results/reports/ACI_V2_REPORT.md")
    show("results/reports/ACI_ABLATION.md")
''')

md(r"""
## P9. Component ablation over seeds (E09, E17) and ACI stability (E17)

All 32 combinations of the five components plus the original, per seed and dataset (paired design):
Shapley values, leave-one-out effects, 95 % intervals, Holm-adjusted interaction tests.  Then
`STABILITY_REPEAT` independent repetitions of the ACI ablation on templates and the 14B/32B runs.
This is the longest phase.
""")
code(r'''
if phase("P9_factorial"):
    se = [d for d in DATASETS if d != "imdb"]
    if se:
        py("factorial-se", "run_realdata_suite.py", "--datasets", *se, "--steps", "factorial", "--seeds", *FACTORIAL_SEEDS)
    if "imdb" in DATASETS:
        py("factorial-imdb", "run_realdata_suite.py", "--datasets", "imdb", "--steps", "factorial", "--seeds", *IMDB_FACTORIAL_SEEDS)
    py("factorial-analysis", "run_factorial.py", "--analyse-only", "--workloads", *DATASETS, "--output-dir", "results/realdata/factorial")
    py("report-realdata", "build_realdata_report.py")
    show("results/reports/REALDATA_REPORT.md", "## 4.", "## 5.")
if phase("P9_aci_stability"):
    py("aci-stability", "run_aci.py", "--stability", "--repeat", STABILITY_REPEAT, "--datasets", *DATASETS,
       "--models", *MODEL_TAGS, "--budget-ms", ACI_BUDGET_MS, *force)
    py("aci-report", "run_aci.py", "--report-only", check=False)
    show("results/reports/ACI_STABILITY.md")
''')

md(r"""
## P10. End-to-end latency and throughput under concurrent load (E05, E11)

Five guards (no guard, shadow only, original, extended, pessimistic bound) decide and execute the
same statement stream while background clients read, write another table, or write the agent's
table; every executed statement is checked against the oracle.
""")
code(r'''
if phase("P10_endtoend"):
    py("endtoend-se", "run_endtoend.py", "--datasets", *E10_DATASETS, "--statements", "80", *force)
    if E10_IMDB_IDLE and "imdb" in DATASETS:
        py("endtoend-imdb", "run_endtoend.py", "--datasets", "imdb", "--statements", "40", "--modes", "idle", *force)
    py("endtoend-report", "build_endtoend_report.py")
    show("results/reports/ENDTOEND_REPORT.md")
''')

md(r"""
## P11. Scalability and schema structure (E06, E03)

`run_scalability.py`: 10⁵ → 10⁷ rows (test PostgreSQL).  `run_structure.py`: FK depth, fan-out,
diamonds and self-referencing chains up to depth 64 on the crash-test PostgreSQL
(`compose.crash.yaml`, port 55434) — effect amplification and bound tightness with and without the
cascade fixpoint.
""")
code(r'''
if phase("P11_scalability"):
    py("E6-scalability", "run_scalability.py", "--rows", *SCALE_ROWS, "--statements", SCALE_STATEMENTS, check=False, env=TEST_ENV)
    for f in ("scalability_time.png", "scalability_storage.png"):
        show_image(f"results/reports/figures/{f}", 700)
    run("docker-crash", "docker", "compose", "-f", "compose.crash.yaml", "up", "-d", "--wait")
    py("E16-structure", "run_structure.py")
    show("results/reports/STRUCTURE_REPORT.md")
''')

md(r"""
## P12. Adversarial and edge-case workloads (E02, E01)

IG-Bench v3 (sequence-level scenarios; strict mode escalates uncovered statements), OR-heavy
predicates with 2–24 disjuncts and controlled overlap, multi-statement transactions that are each
within an invariant but exceed it together, and 13 write families beyond DELETE (INSERT … SELECT,
upserts, UPDATE of keys with ON UPDATE CASCADE, SET NULL children, TRUNCATE CASCADE, MERGE, writable CTEs).
""")
code(r'''
if phase("P12_adversarial"):
    py("igbench", "run_igbench_ablations.py", "--out-dir", "results/extensions/igbench-seqfix", env=TEST_ENV)
    py("igbench-strict", "run_igbench_ablations.py", "--ablations", "all", "fixed",
       "--out-dir", "results/extensions/igbench-seqfix-strict", env={**TEST_ENV, "IG_ESCALATE_UNCOVERED": "1"})
    py("igbench-analysis", "build_igbench_analysis.py", check=False)
    show("results/reports/IGBENCH_ANALYSIS.md")
    py("E13-orheavy", "run_orheavy.py")
    show("results/reports/ORHEAVY_REPORT.md")
    py("E14-transactions", "run_transactions.py", *force)
    show("results/reports/TRANSACTIONS_REPORT.md")
    py("E17-writemix", "run_writemix.py")
    show("results/reports/WRITEMIX_REPORT.md")
''')

md(r"""
## P13. Concurrency, TOCTOU, fault injection and crash recovery, ACI under contention (E07, E15)

* `run_concurrency.py`: racing writers between check and execution (test PostgreSQL).
* `run_stress.py`: 2–50 agents × every executor mode (original, extended, locked, locked-trial,
  locked-probe) × 3 isolation levels; statement timeouts, killed connections, lock waits; SIGKILL of
  the crash-test PostgreSQL during guarded execution and recovery checks.  The research database is
  never crashed.
* `run_contention.py`: the count probe in the same contended region, and ACI + certificate
  staleness on a **copy** of SE-dba with 0–100 background writes/s and 1–16 agents.
""")
code(r'''
if phase("P13_concurrency"):
    py("E7-concurrency", "run_concurrency.py", "--trials", CONCURRENCY_TRIALS, check=False, env=TEST_ENV)
    run("docker-crash", "docker", "compose", "-f", "compose.crash.yaml", "up", "-d", "--wait")
    py("E15-stress-failures-crash", "run_stress.py")
    show("results/reports/STRESS_REPORT.md")
    py("E20-contention-synthetic", "run_contention.py", "--parts", "synthetic")
    py("E20-contention-realdata", "run_contention.py", "--parts", "realdata", "--dataset", CONTENTION["dataset"],
       "--workloads", *MODEL_TAGS, "--statements", CONTENTION["statements"], "--rates", *CONTENTION["rates"],
       "--real-agents", *CONTENTION["agents"], "--budget-ms", CONTENTION["budget_ms"])
    py("E20-contention-report", "run_contention.py", "--report-only")
    show("results/reports/CONTENTION_REPORT.md")
''')

md(r"""
## P14. Analyses: false positives / negatives, baseline fairness, bootstrap intervals, resources (E12, E14, E16, E17)

`scripts/pvldb_analysis.py` reads only the raw files of this run.  The EXPLAIN-estimate guard is
also evaluated with a safety margin m from 0.1 to 1000, including the *oracle-tuned* margin — the
best setting it could have, chosen with the oracle's answers (an optimistic bound for the baseline).
""")
code(r'''
py("pvldb-analysis", "pvldb_analysis.py", "--bootstrap", BOOTSTRAP)
py("report-research", "build_research_report.py", check=False)
py("report-realdata", "build_realdata_report.py", check=False)
show("results/reports/PVLDB_ANALYSIS.md", limit=40000)
''')

md("## P15. Results by experiment (E01–E18) — quick view")
code(r'''
A = ROOT / "results/pvldb/analysis"


def csv(name):
    path = A / name
    return pd.read_csv(path) if path.exists() else pd.DataFrame()


conf = csv("E14_confusion.csv")
if not conf.empty:
    display(Markdown("### E01 / E14 — unsafe admissions (FN) and false rejections (FP), summed over K"))
    g = conf.groupby(["workload", "source", "guard"])[["statements", "violating", "FN_unsafe_execute", "FP_false_block",
                                                       "deferred_violating", "deferred_safe"]].sum()
    g["decided"] = 1 - (g.deferred_violating + g.deferred_safe) / g.statements
    display(g)
boot = csv("E17_bootstrap.csv")
if not boot.empty:
    display(Markdown("### E04 / E17 — static execution share with 95 % bootstrap interval"))
    display(boot[["workload", "source", "guard", "statements", "static_execute", "static_execute_ci95_lo",
                  "static_execute_ci95_hi", "unsafe_execute", "unsafe_execute_ci95_hi"]])
sweep = csv("E16_explain_margin_sweep.csv")
if not sweep.empty:
    display(Markdown("### E16 — EXPLAIN-estimate guard, safety margin sweep"), sweep)
res = csv("E12_resources.csv")
if not res.empty:
    display(Markdown("### E12 — resources per step"), res)
for title, rel in [("E03/E06 schema structure", "results/reports/STRUCTURE_REPORT.md"),
                   ("E05 end-to-end", "results/reports/ENDTOEND_REPORT.md"),
                   ("E07/E15 concurrency and faults", "results/reports/STRESS_REPORT.md"),
                   ("E07 contention", "results/reports/CONTENTION_REPORT.md"),
                   ("E08 anytime budget", "results/reports/ACI_V2_REPORT.md"),
                   ("E09 factorial", "results/reports/FACTORIAL.md"),
                   ("E18 LLM agents", "results/reports/LLM_WORKLOAD.md")]:
    exists = (ROOT / rel).exists()
    print(f"{title:35s} {'ready: ' + rel if exists else 'not produced'}")
''')

md(r"""
## P16. Collect everything into `pvldb_results/` (the folder for the public repository)

Copies (never moves) every result of this run into `pvldb_results/`: one folder per experiment
(E01–E18, each with a README naming its commands, reports and raw files), `data/` (all raw files
once), `environment.json`, `run_log.jsonl`, `logs/`, `resources/` and `MANIFEST.sha256`.  Files over
95 MB are split into parts (GitHub's limit is 100 MB); `data/SPLIT_FILES.md` says how to join them.
Not included: datasets, database dumps, model files, pickled statistics.

**Before you publish:** check `pvldb_results/README.md` (status column), keep the IMDb licence
(personal / non-commercial) in mind — the results contain IMDb row identifiers and counts, not the
IMDb files — and add a licence file to the repository.
""")
code(r'''
py("collect", "pvldb_collect.py", "--llm-generations")
display(Markdown((ROOT / "pvldb_results/README.md").read_text(encoding="utf-8")))
''')

nb = {"cells": cells, "metadata": {"kernelspec": {"display_name": "Python 3 (ipykernel)", "language": "python", "name": "python3"},
                                   "language_info": {"name": "python", "version": "3.11"}},
      "nbformat": 4, "nbformat_minor": 5}
for i, c in enumerate(nb["cells"]):
    c["id"] = f"pvldb-{i:02d}"
    c["source"] = c["source"].splitlines(keepends=True)
OUT.write_text(json.dumps(nb, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
print("wrote", OUT.relative_to(ROOT), f"({len(cells)} cells)")
