#!/usr/bin/env python3
"""Write notebooks/31_ollama_llm_matrix.ipynb (E18b: balanced LLM-agent matrix served by Ollama)."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "notebooks/31_ollama_llm_matrix.ipynb"
cells: list[dict] = []


def md(text: str) -> None:
    cells.append({"cell_type": "markdown", "metadata": {}, "source": text.strip("\n")})


def code(text: str) -> None:
    cells.append({"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [],
                  "source": text.strip("\n")})


md(r"""
# 31 — LLM agents served by Ollama: model × database matrix (E18b)

Every model writes SQL for the same tasks on every database, on one runtime (Ollama, GPU),
with greedy decoding (temperature 0, seed 0).  Then every answer goes through the SQL gate,
every InvariantGuard configuration, the baselines and the exact oracle (rolled back).

**Before you start**

1. Notebook 30 has run once in this folder (PostgreSQL is up, the databases are imported, `.env` exists).
2. Ollama is running on this PC and the models below are pulled (`ollama list`).
3. Nothing here deletes or overwrites earlier results: answers are appended to the answer cache
   under new model names (`ollama-...`), and the reports have new names
   (`LLM_OLLAMA.md`, `LLM_OLLAMA-BIRD.md`, `LLM_OLLAMA_MATRIX.md`).

Every step can be stopped and re-run: cached answers are skipped.
""")

md("## 0. Parameters")
code(r'''
OLLAMA_URL = "http://localhost:11434"
OLLAMA_MODELS = [                    # Ollama tags, smallest first; edit the 32B tag to the name `ollama list` shows
    "qwen2.5-coder:3b",
    "qwen2.5-coder:7b",
    "llama3.1:8b",
    "qwen2.5-coder:14b",
    "qwen2.5-coder:32b",             # e.g. "modelscope.cn/Qwen/Qwen2.5-Coder-32B-Instruct-GGUF:Q4_K_M"
]
WORKLOADS = ["stackexchange", "se-unix", "se-superuser", "imdb"]   # "stackexchange" = the dba site
TASKS = 160                          # tasks per database (same seed as the earlier runs)
RUN_BIRD = True                      # also the BIRD-Interact databases (Management tasks)
BIRD_SETS = ["lite", "full"]
N_CTX = 8192                         # context window per answer
MAX_TOKENS = 1024                    # answer length limit
SCHEMA_CONSTRAINED = False           # False = same prompt contract as the earlier local runs
STEPS = {"check": True, "generate": True, "evaluate": True, "matrix": True}
''')

md("## Setup: project root, `.env`, helpers")
code(r'''
import json, os, subprocess, sys, time, urllib.request
from pathlib import Path
import pandas as pd
from IPython.display import Markdown, display


def find_project_root():
    for p in [Path.cwd(), *Path.cwd().parents]:
        if (p / "scripts/generate_llm_workload.py").exists():
            return p
    raise RuntimeError("Open this notebook from inside the InvariantGuard-PVLDB folder")


ROOT = find_project_root()
os.chdir(ROOT)
for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
    line = line.strip()
    if line and not line.startswith("#") and "=" in line:
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))
os.environ.update(PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
os.environ["PYTHONPATH"] = os.pathsep.join([str(ROOT / "src"), str(ROOT / "scripts")])
os.environ["NO_PROXY"] = os.environ["no_proxy"] = "localhost,127.0.0.1"   # never send local calls through a VPN/proxy
LOGS = ROOT / "results/pvldb/ollama"; LOGS.mkdir(parents=True, exist_ok=True)


def py(label, script, *args, check=False):
    """Run scripts/<script> with live output; the log goes to results/pvldb/ollama/<label>.log."""
    cmd = [sys.executable, "-u", str(ROOT / "scripts" / script), *map(str, args)]
    t0 = time.time()
    with (LOGS / f"{label}.log").open("a", encoding="utf-8") as log:
        log.write(f"\n=== {time.strftime('%Y-%m-%d %H:%M:%S')} {' '.join(cmd)}\n")
        proc = subprocess.Popen(cmd, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                encoding="utf-8", errors="replace", env=os.environ.copy())
        for line in proc.stdout:
            print(line, end=""); log.write(line)
        code = proc.wait()
        log.write(f"=== exit {code} after {time.time() - t0:.0f}s\n")
    print(f"[{label}] exit {code} after {time.time() - t0:.0f}s")
    if check and code:
        raise RuntimeError(f"{label} failed (exit {code}); see {LOGS / (label + '.log')}")
    return code


def bird_workloads():
    path = ROOT / "results/datasets/bird_interact_import.json"
    if not (RUN_BIRD and path.exists()):
        return []
    report = json.loads(path.read_text(encoding="utf-8"))
    return sorted(f"bird-{i['set']}-{i['bird_database']}" for i in report.values() if i["set"] in BIRD_SETS)


sys.path.insert(0, str(ROOT / "src"))
from invariantguard.experiments.research import llm_workload as L
NAMES = {tag: L.ollama_model_name(tag) for tag in OLLAMA_MODELS}
print("project root:", ROOT)
print("models:", NAMES)
print("BIRD databases:", len(bird_workloads()))
''')

md(r"""
## 1. Check Ollama: installed models, digests, GPU use and speed

One short answer per model.  `size_vram` shows how much of the model sits on the GPU
(the 32B model does not fit in 12 GB, so part of it runs on the CPU and it is slower).
""")
code(r'''
if STEPS["check"]:
    rows = []
    for tag in OLLAMA_MODELS:
        try:
            info = L.ollama_model_info(OLLAMA_URL, tag)
        except Exception as exc:
            rows.append({"tag": tag, "status": f"NOT READY: {exc}"[:120]}); continue
        t0 = time.time()
        r = L._ollama_post(OLLAMA_URL, "/api/generate", {"model": tag, "prompt": "Write: SELECT 1;", "stream": False,
                           "options": {"temperature": 0, "seed": 0, "num_predict": 32, "num_ctx": N_CTX}}, 900)
        ps = L._ollama_post(OLLAMA_URL, "/api/ps", None, 30).get("models", [])
        loaded = next((m for m in ps if m.get("name") == info["ollama_model"]), {})
        rows.append({"tag": tag, "status": "ok", "digest": str(info["ollama_digest"])[:12],
                     "quant": info["quantization"], "params": info["parameter_size"],
                     "GB": round((info["model_file_bytes"] or 0) / 1e9, 1),
                     "on GPU %": round(100 * loaded.get("size_vram", 0) / max(loaded.get("size", 1), 1)),
                     "load s": round((r.get("load_duration") or 0) / 1e9, 1),
                     "tokens/s": round(r.get("eval_count", 0) / max((r.get("eval_duration") or 1) / 1e9, 1e-9), 1),
                     "wall s": round(time.time() - t0, 1)})
    display(pd.DataFrame(rows))
    (LOGS / "ollama_check.json").write_text(json.dumps(rows, indent=1), encoding="utf-8")
''')

md(r"""
## 2. Generate the answers (one model at a time, so it stays loaded on the GPU)

Re-run this cell after any interruption: answers already cached are skipped.
A rough time: 160 tasks take about 5–15 minutes per database for 3B–14B and longer for 32B.
""")
code(r'''
if STEPS["generate"]:
    workloads = WORKLOADS + bird_workloads()
    extra = ["--grammar"] if SCHEMA_CONSTRAINED else []
    for tag in OLLAMA_MODELS:
        py(f"generate-{NAMES[tag]}", "generate_llm_workload.py", "--backend", "ollama", "--model", tag,
           "--ollama-url", OLLAMA_URL, "--tasks", TASKS, "--n-ctx", N_CTX, "--max-tokens", MAX_TOKENS,
           "--workloads", *workloads, *extra)
''')

md(r"""
## 3. Check every answer: SQL gate, every guard, the baselines and the exact oracle

Each admitted statement runs once inside a transaction that is rolled back.
""")
code(r'''
if STEPS["evaluate"]:
    models = list(NAMES.values())
    py("evaluate-ollama", "run_llm_workload.py", "--workloads", *WORKLOADS, "--models", *models, "--report", "ollama")
    bird = bird_workloads()
    if bird:
        py("evaluate-ollama-bird", "run_llm_workload.py", "--workloads", *bird, "--models", *models,
           "--report", "ollama-bird")
''')

md("## 4. The matrix: model × database, with the reasons answers were not evaluated")
code(r'''
if STEPS["matrix"]:
    py("ollama-matrix", "build_ollama_matrix.py")
    path = ROOT / "results/extensions/llm/ollama_matrix.csv"
    if path.exists():
        display(pd.read_csv(path))
''')

md(r"""
## 5. Pack the results to send back

Only reports, summaries, the matrix, logs and the cached answers (SQL text) — no database data.
""")
code(r'''
import zipfile
stamp = time.strftime("%Y%m%d-%H%M")
out = ROOT / "release" / f"ollama-matrix-results-{stamp}.zip"
out.parent.mkdir(exist_ok=True)
files = [*ROOT.glob("results/reports/LLM_OLLAMA*.md"), *ROOT.glob("results/extensions/llm/summary-ollama*.json"),
         ROOT / "results/extensions/llm/ollama_matrix.csv", *LOGS.glob("*"),
         *ROOT.glob("datasets/llm_workload/generations-*.jsonl")]
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
    for f in files:
        if f.exists():
            z.write(f, f.relative_to(ROOT).as_posix())
print(out, round(out.stat().st_size / 1e6, 1), "MB")
''')

nb = {"cells": cells,
      "metadata": {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
                   "language_info": {"name": "python"}},
      "nbformat": 4, "nbformat_minor": 5}
OUT.write_text(json.dumps(nb, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
print(OUT)
