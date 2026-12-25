#!/usr/bin/env python3
"""Generate notebooks/21_aci.ipynb: ACI v2 on every dataset and LLM run, and its ablation.

    python scripts/build_aci_notebook.py

The notebook runs the soundness tests, ACI v2 (``scripts/run_aci.py --v2``) on every finished
evaluation (template workloads and every LLM-agent run, all model sizes), and the ablation
(``--ablation``: full ACI, without certificate, without count-based refinement, independent
certificate/probe evaluation) on the template workloads of se-dba, se-superuser and se-unix.
It is stored without outputs; run it top to bottom.
"""

from __future__ import annotations

from pathlib import Path

import nbformat
from nbformat.v4 import new_code_cell, new_markdown_cell, new_notebook

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "notebooks" / "21_aci.ipynb"
CELLS: list[tuple[str, str]] = []


def md(text: str) -> None:
    CELLS.append(("md", text.strip()))


def code(text: str) -> None:
    CELLS.append(("code", text.strip()))


md(r"""
# 21 — Anytime Certified Interval (ACI) v2 and its ablation

**One rule, two stages.**  For every relation *R* the guard keeps one interval `[L_R, U_R]` that
always contains the number of rows the statement changes in *R*:

* start from the certificate: `L_R = L_cert`, `U_R = U_cert` (no database access);
* narrow it with capped counting rounds (cap 11, then 1,001): `L_R = max(L_R, n_R)`, and
  `U_R = min(U_R, n_R)` when the count is exact (below its cap);
* after every step: **execute** if `U_R ≤ K` for every *R*, **block** if `L_R > K` for some *R*,
  otherwise go on; whatever is still open when the budget ends goes to the trial run (stage 2).

**What v2 changes.**  Round 1 is one compiled query (cap 11).  Round 2 counts with the *literal keys*
found so far, reuses round 1, and *skips* relations whose limits are all decided.

**Ablation** on three representative real workloads: the template workloads of **se-dba**,
**se-superuser** and **se-unix** (same statements, thresholds, oracle and budgets as the main run).

| ablation | purpose |
|---|---|
| Full ACI | complete proposed method |
| Without certificate | measure the certificate's contribution (starts from `[0, ∞)`, counting alone) |
| Without count-based refinement | measure counting's contribution (the certificate interval alone) |
| Independent certificate/probe evaluation | measure the benefit of coordinated refinement (certificate, then the E18 count probe on its own; decided when either decides) |

Runs: `full`, `no-certificate`, `probe-only`.  "Without count-based refinement" uses the recorded
certificate, and the independent evaluation combines the certificate with the `probe-only` run, so
these two need no run of their own.
All configurations run on the same statements, interleaved per statement in rotated order.

**Inputs**: the raw result files of notebook 20 (`results/realdata/raw/` and
`results/extensions/llm/raw/`) and the imported databases.  Nothing is re-imported here.
**Outputs** (new files; the v1 sidecars in `results/realdata/aci/*.jsonl.gz` are not touched):
`results/realdata/aci/v2/<configuration>/`, `results/reports/ACI_V2_REPORT.md`,
`results/reports/ACI_ABLATION.md`, `results/reports/figures/aci_ablation.png`.

Run every cell from top to bottom (Jupyter: *Run → Run All Cells*).
""")

md("## 0. Parameters — edit, then run all cells")
code(r'''
import os

RUN_TESTS = True                              # soundness tests of every configuration (~3-5 min)
RUN_V2 = True                                 # ACI v2 (full) on every dataset and every LLM run
V2_DATASETS = None                            # None = every finished evaluation; or e.g. ["se-dba", "se-unix", "se-superuser", "imdb"]
RUN_ABLATION = True                           # the ablation on the three datasets below
ABLATION_DATASETS = ["se-dba", "se-superuser", "se-unix"]   # their template workloads
RECORD_BUDGET_MS = 1000                       # per statement; the reports read every budget from 5 ms up to this
FORCE = False                                 # recompute sidecars that already exist
''')

md("## Setup: project root, `.env` settings, helpers")
code(r'''
import json, shutil, subprocess, sys, time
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
os.environ["PYTHONUTF8"] = "1"
assert sys.version_info[:2] == (3, 11), f"Use the project's Python 3.11 kernel (found {sys.version.split()[0]})"
assert os.environ.get("IG_RESEARCH_ADMIN_URL"), "IG_RESEARCH_ADMIN_URL missing from .env (copy it from .env.example)"


def run(*args, check=True, env=None):
    """Run a command, print its output live in this cell, return the exit code."""
    command = [str(a) for a in args]
    print("$", " ".join(command), flush=True)
    started = time.perf_counter()
    process = subprocess.Popen(command, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                               encoding="utf-8", errors="replace", env=env or os.environ.copy())
    for line in process.stdout:
        print(line, end="", flush=True)
    code = process.wait()
    print(f"-> exit {code} in {time.perf_counter() - started:.1f}s", flush=True)
    if check and code != 0:
        raise RuntimeError(f"command failed with exit code {code}: {' '.join(command)}")
    return code


def py(script, *args, check=True):
    return run(sys.executable, ROOT / "scripts" / script, *args, check=check)


def show_report(relative):
    path = ROOT / relative
    if path.exists():
        display(Markdown(path.read_text(encoding="utf-8")))
    else:
        print(f"({relative} not produced yet)")


def show_image(relative, width=800):
    path = ROOT / relative
    if path.exists():
        display(Image(filename=str(path), width=width))
    else:
        print(f"(figure not produced: {relative})")


sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))
pd.set_option("display.max_columns", 40)
pd.set_option("display.width", 220)
print("project root:", ROOT)
print("python:", sys.executable)
''')

md("## 1. Start PostgreSQL (research instance with the imported datasets)")
code(r'''
from invariantguard.datasets.common import research_admin_url

run("docker", "compose", "-f", "compose.research.yaml", "up", "-d", "--wait")
ADMIN = research_admin_url()
assert ":" + os.environ.get("IG_RESEARCH_PORT", "55433") in ADMIN, "research database not reachable"
print("research database:", ADMIN.split("@")[-1])
''')

md("""
## 2. Soundness tests (every configuration)

Every interval of every stage must contain the oracle's measured change, for each of the six
configurations.  The tests use the small test instance (port 55432) if it answers; otherwise they
use the research instance, where each test creates its own temporary database `ig_rt_…` and drops
it afterwards (the dataset databases are not touched).
""")
code(r'''
import psycopg


def reachable(url):
    try:
        with psycopg.connect(url, connect_timeout=3):
            return True
    except Exception as exc:  # noqa: BLE001
        print("  not reachable:", url.split("@")[-1], "-", str(exc).splitlines()[0][:120])
        return False


if RUN_TESTS:
    test_url = os.environ.get("DATABASE_URL", "postgresql://invariantguard:invariantguard_dev_only@127.0.0.1:55432/invariantguard")
    if not reachable(test_url):
        run("docker", "compose", "-f", "compose.yaml", "up", "-d", "--wait", "postgres", check=False)
        if not reachable(test_url):
            test_url = ADMIN
            print("using the research instance for the tests (temporary databases only)")
    env = {**os.environ, "DATABASE_URL": test_url}
    code = run(sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
               "tests/research/test_anytime_interval_pg.py", check=False, env=env)
    print("TESTS PASSED" if code == 0 else "TESTS FAILED: paste the output above before using the results")
else:
    print("RUN_TESTS = False: skipped")
''')

md("""
## 3. What will run: every finished evaluation (datasets × models)

One row per raw result file: the template workload of each dataset and every LLM-agent run
(all model sizes you evaluated in notebook 20, including 14B / 32B if you ran them).
""")
code(r'''
from run_aci import ABLATION_CONFIGS, raw_files, sidecar_v2, stem_of
from invariantguard.experiments.research.realdata import available

inventory = []
for raw, dataset in raw_files():
    stem = stem_of(raw)
    inventory.append({
        "workload": stem.removeprefix("llm-").replace("--", " / "), "dataset": dataset,
        "raw file": raw.exists(),
        "database": available(ADMIN, dataset) is not None if raw.exists() else False,
        "v1 done": (ROOT / "results/realdata/aci" / f"{stem}.jsonl.gz").exists(),
        "v2 done": sidecar_v2("full", stem).exists(),
        "in ablation": dataset in ABLATION_DATASETS and stem == dataset,
        "ablation done": stem == dataset and all(sidecar_v2(c, stem).exists() for c in ABLATION_CONFIGS),
    })
inv = pd.DataFrame(inventory)
display(inv)
print(f"{int((inv['raw file'] & inv['database']).sum())} of {len(inv)} workloads can run "
      "(a missing database or raw file is skipped)")
''')

md("""
## 4. ACI v2 on every dataset and every LLM run

One sidecar per workload in `results/realdata/aci/v2/full/`.  A finished workload is skipped on
re-run (resumable); `FORCE = True` recomputes.  Each statement runs in its own read-only
REPEATABLE READ transaction and stops at `RECORD_BUDGET_MS`.
""")
code(r'''
if RUN_V2:
    args = ["--v2", "--budget-ms", RECORD_BUDGET_MS]
    if V2_DATASETS:
        args += ["--datasets", *V2_DATASETS]
    if FORCE:
        args.append("--force")
    py("run_aci.py", *args)
else:
    print("RUN_V2 = False: skipped")
''')

md("""
## 5. ACI v2 report — next to v1 (E19) and the count probe (E18)

Share of (statement, K) pairs decided **without a trial run** within each budget; *unsafe* must be 0,
and *intervals (violations)* must be 0.
""")
code(r'''
show_report("results/reports/ACI_V2_REPORT.md")
p = ROOT / "results/realdata/aci/v2/summary.json"
if p.exists():
    s = pd.DataFrame(json.loads(p.read_text(encoding="utf-8"))).T
    cols = [c for c in ["cert", "v2_25", "v2_100", "v2_250", "unsafe", "false_block", "violations"] if c in s]
    display((s[cols]).style.format({c: "{:.1%}" for c in cols if c.startswith(("cert", "v2_"))}))
''')

md("""
## 6. Ablation: full ACI, without certificate, without counting, independent evaluation

Runs `full`, `no-certificate` and `probe-only` on the template workloads of `ABLATION_DATASETS`,
interleaved per statement.  Sidecars in `results/realdata/aci/v2/<configuration>/`; a finished
workload is skipped on re-run.  (If step 4 already produced `full` for these workloads, it is reused.)
""")
code(r'''
if RUN_ABLATION:
    args = ["--ablation", "--datasets", *ABLATION_DATASETS, "--budget-ms", RECORD_BUDGET_MS]
    if FORCE:
        args.append("--force")
    py("run_aci.py", *args)
else:
    print("RUN_ABLATION = False: skipped")
''')

md("""
## 7. Ablation report

Pooled over the three datasets, then per dataset.  *Δ vs full*: percentage points of pairs decided
without a trial run, relative to Full ACI (negative = the removed component helps).  *unsafe* and
*intervals (violations)* must be 0 in every row: removing a component may only cost efficiency,
never safety.
""")
code(r'''
show_report("results/reports/ACI_ABLATION.md")
show_image("results/reports/figures/aci_ablation.png")
p = ROOT / "results/realdata/aci/v2/ablation.json"
if p.exists():
    import matplotlib.pyplot as plt

    a = json.loads(p.read_text(encoding="utf-8"))
    pooled = 100 * pd.DataFrame(a["pooled"]).T
    display(Markdown("**Pooled: % of (statement, K) pairs decided without a trial run, by budget (ms)**"))
    display(pooled.round(1))
    delta = pooled.drop(index="Full ACI") - pooled.loc["Full ACI"]
    display(Markdown("**Δ vs Full ACI (percentage points)**"))
    display(delta[["10", "25", "100", "250"]].round(1).rename(columns=lambda b: f"Δ at {b} ms"))
    print("unsafe executions per configuration (must be 0):", a["unsafe"])
    fig, ax = plt.subplots(figsize=(6.4, 3.0))
    delta[["25", "100"]].rename(columns={"25": "25 ms", "100": "100 ms"}).plot.barh(
        ax=ax, color=["#1f3a93", "#9fb3e0"], width=0.75)
    ax.axvline(0, color="#444", lw=0.8)
    ax.set_xlabel("Δ vs Full ACI (percentage points decided)")
    ax.set_ylabel("")
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.legend(frameon=False, fontsize=8)
    fig.tight_layout()
    display(fig)
    plt.close(fig)
''')

md("""
## 8. Send back

Paste the two reports into the chat (or attach them):

* `results/reports/ACI_V2_REPORT.md`
* `results/reports/ACI_ABLATION.md`
""")
code(r'''
for rel in ["results/reports/ACI_V2_REPORT.md", "results/reports/ACI_ABLATION.md",
            "results/reports/figures/aci_ablation.png"]:
    path = ROOT / rel
    print(("OK      " if path.exists() else "MISSING ") + str(path))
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
