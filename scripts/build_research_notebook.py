#!/usr/bin/env python3
"""Generate notebooks/10_research_extension.ipynb (the research pipeline, one step per cell).

    python scripts/build_research_notebook.py

The notebook calls the same scripts as run_all_experiments.py, streams their
output into the cell while they run, and then shows each step's tables and
figures inline.  It is stored without outputs; run it top to bottom.
"""

from __future__ import annotations

from pathlib import Path

import nbformat
from nbformat.v4 import new_code_cell, new_markdown_cell, new_notebook

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "notebooks" / "10_research_extension.ipynb"

CELLS: list[tuple[str, str]] = []


def md(text: str) -> None:
    CELLS.append(("md", text.strip()))


def code(text: str) -> None:
    CELLS.append(("code", text.strip()))


md("""
# InvariantGuard research extension — full pipeline

Run the cells **top to bottom** (JupyterLab: *Run → Run All Cells*).  Each cell runs one step,
streams its log while it runs, and then shows that step's tables and figures.

| step | what it does | quick | full |
|---|---|---|---|
| 1 | start PostgreSQL (Docker) | < 1 min | < 1 min |
| 2 | environment check | seconds | seconds |
| 3 | test suite | ~4 min | ~4 min |
| 4 | Stack Exchange download + import (dba site, 0.32 GB) | ~3 min once | ~3 min once |
| 5 | E1–E5, E8: correctness, precision, coverage, latency, storage, ablation | ~3 min | ~5 min |
| 6 | IG-Bench v3 end-to-end | ~1 min | ~2 min |
| 7 | E7 concurrency | < 1 min | ~1 min |
| 8 | E6 scalability | ~1 min | ~15 min (100 k–10 M rows) |
| 9 | E8b full-factorial ablation (leave-one-out, interactions, CIs; 10 seeds) | ~5 min | ~65 min |
| 9b | E9 LLM-agent SQL: generation (API, optional) + offline evaluation | ~2 min (+ API) | ~25 min (+ API) |
| 10 | report tables | seconds | seconds |

**Before you start** (see `INSTALL.md`): Python 3.11 environment installed (`scripts/install.ps1` or
`scripts/install.sh`), Docker Desktop running.  Start Jupyter from the project folder with the project's
environment, so the notebook kernel is that Python:

* Windows: `.\\.venv\\Scripts\\python.exe -m jupyter lab notebooks\\10_research_extension.ipynb`
* Linux/WSL: `.venv/bin/python -m jupyter lab notebooks/10_research_extension.ipynb`

`MODE = "quick"` is a smoke test with small sizes: it backs up `results/` first and restores it in the last
cell, so the shipped full results are not overwritten.  `MODE = "full"` reproduces the reported results and
**overwrites** the files in `results/` with your machine's numbers.
""")

md("## 0. Parameters")
code('''
import os

MODE = os.environ.get("IG_NOTEBOOK_MODE", "quick")    # "quick" (smoke test) or "full" (reproduce results)
SE_SITE = "dba.stackexchange.com"                      # Stack Exchange site to download and import
RUN_TESTS = True
RUN_DATASETS = True                                    # download + import (skipped if already imported)
RUN_SCALABILITY_50M = False                            # full mode only; needs ~26 GB free and ~80 min
KEEP_QUICK_RESULTS = False                             # quick mode: keep the small results instead of restoring
RUN_LLM_GENERATION = False                             # E9: call the Claude API (needs `ant auth login` or ANTHROPIC_API_KEY)
LLM_GENERATION_LIMIT = None                            # E9: at most this many new API calls per database (None = all)

assert MODE in ("quick", "full"), MODE
print(f"MODE = {MODE}")
''')

md("## Setup: project root, settings from `.env`, helpers")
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
assert sys.version_info[:2] == (3, 11), f"Use the project's Python 3.11 kernel (found {sys.version.split()[0]})"


def run(*args, check=True, env=None):
    """Run a command, print its output live in this cell, return the exit code."""
    command = [str(a) for a in args]
    print("$", " ".join(command), flush=True)
    started = time.perf_counter()
    process = subprocess.Popen(command, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               text=True, encoding="utf-8", errors="replace", env=env or os.environ.copy())
    for line in process.stdout:
        print(line, end="", flush=True)
    code = process.wait()
    print(f"-> exit {code} in {time.perf_counter() - started:.1f}s", flush=True)
    if check and code != 0:
        raise RuntimeError(f"command failed with exit code {code}: {' '.join(command)}")
    return code


def py(script, *args, check=True):
    return run(sys.executable, ROOT / "scripts" / script, *args, check=check)


def show_image(relative):
    path = ROOT / relative
    if path.exists():
        display(Markdown(f"`{relative}`"))
        display(Image(filename=str(path), width=820))
    else:
        print(f"(figure not produced: {relative})")


def load_json(relative):
    return json.loads((ROOT / relative).read_text(encoding="utf-8"))


pd.set_option("display.max_columns", 40)
pd.set_option("display.width", 200)
pd.set_option("display.float_format", lambda v: f"{v:,.4g}")
print("project root:", ROOT)
print("python:", sys.executable)
''')

code(r'''
# Quick mode: keep a copy of results/ so the shipped full results can be restored at the end.
# If the run stops early (error, kernel restart/shutdown), restore_results() runs automatically;
# you can also run the last cell ("Finish") at any time to restore.
import atexit

BACKUP = None


def restore_results():
    global BACKUP
    if BACKUP is not None and BACKUP.exists() and not KEEP_QUICK_RESULTS:
        shutil.rmtree(ROOT / "results", ignore_errors=True)
        shutil.copytree(BACKUP, ROOT / "results")
        shutil.rmtree(BACKUP)
        print("results/ restored from", BACKUP)
        BACKUP = None


if MODE == "quick":
    atexit.register(restore_results)
    BACKUP = ROOT.parent / f"{ROOT.name}_results_backup_{time.strftime('%Y%m%d_%H%M%S')}"
    shutil.copytree(ROOT / "results", BACKUP)
    print("results/ backed up to", BACKUP)
    # Start the regenerated folders empty so quick results are not mixed with the full ones.
    for folder in ("results/extensions/raw", "results/extensions/igbench", "results/extensions/raw_scalability"):
        shutil.rmtree(ROOT / folder, ignore_errors=True)
SIZES = {
    "quick": dict(synthetic_rows=20000, synthetic_statements=100, se_statements=48, concurrency_trials=5,
                  scale_rows=["100000"], scale_statements=40,
                  igbench=["original", "fixed+r8", "all", "all-minus-r8"],
                  factorial=["--seeds", "1", "2", "--synthetic-statements", "30", "--se-statements", "12"]),
    "full": dict(synthetic_rows=100000, synthetic_statements=400, se_statements=320, concurrency_trials=30,
                 scale_rows=["100000", "1000000", "10000000"] + (["50000000"] if RUN_SCALABILITY_50M else []),
                 scale_statements=120, igbench=None, factorial=[]),
}[MODE]
SIZES
''')

md("## 1. Start PostgreSQL\nThe test database (`compose.yaml`, port 55432, in memory) and the persistent, memory-capped research "
   "database (`compose.research.yaml`, port 55433).")
code(r'''
if subprocess.run(["docker", "info"], capture_output=True).returncode != 0:
    raise SystemExit("Docker is not running: start Docker Desktop, wait until it says 'running', then re-run this cell.")
run("docker", "compose", "up", "-d", "--wait", "postgres")
run("docker", "compose", "-f", "compose.research.yaml", "up", "-d", "--wait")
_ = run("docker", "ps", "--format", "table {{.Names}}\t{{.Status}}\t{{.Ports}}")
''')

md("## 2. Environment check\nPython packages, Docker, PostgreSQL settings, RAM/CPU, free disk and which datasets fit.")
code(r'''
py("check_environment.py", check=False)
env = load_json("results/environment.json")
display(pd.DataFrame([{k: v for k, v in env.items() if not isinstance(v, (dict, list))}]).T.rename(columns={0: "value"}))
display(pd.Series(env.get("fits_on_disk", {}), name="fits on disk").to_frame())
''')

md("## 3. Test suite\nExpected: everything passes except **4 tests that already fail in the original code** "
   "(documented in `results/baseline/BASELINE_REPORT.md`; they are kept, not removed).")
code(r'''
KNOWN_ORIGINAL_FAILURES = {
    "tests/integration/test_m4_ground_truth.py::test_reference_ground_truth_resolves_every_candidate_category",
    "tests/integration/test_m4_ground_truth.py::test_oracle_evaluates_only_invariants_relevant_to_the_action",
    "tests/unit/test_m2_engine.py::test_irrelevant_invariants_are_not_checked",
    "tests/unit/test_m6_runner_gate.py::test_experiment_runner_rejects_pending_candidates_before_database_access",
}
if RUN_TESTS:
    import xml.etree.ElementTree as ET
    junit = ROOT / "results" / "tests" / "notebook_junit.xml"
    junit.parent.mkdir(parents=True, exist_ok=True)
    run(sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", f"--junitxml={junit}", check=False)
    cases = []
    for case in ET.parse(junit).getroot().iter("testcase"):
        failed = case.find("failure") is not None or case.find("error") is not None
        name = case.get("classname", "").replace(".", "/") + ".py::" + case.get("name", "")
        cases.append({"test": name, "failed": failed, "skipped": case.find("skipped") is not None})
    tests = pd.DataFrame(cases)
    failed = tests[tests.failed]
    unexpected = sorted(set(failed.test) - KNOWN_ORIGINAL_FAILURES)
    display(pd.DataFrame([{"passed": int((~tests.failed & ~tests.skipped).sum()), "failed": len(failed),
                           "of which pre-existing": len(set(failed.test) & KNOWN_ORIGINAL_FAILURES),
                           "unexpected failures": len(unexpected), "skipped": int(tests.skipped.sum())}]))
    if unexpected:
        print("UNEXPECTED FAILURES:", *unexpected, sep="\n  ")
    else:
        print("OK: only the 4 pre-existing original failures")
''')

md("## 4. Stack Exchange dataset\nOfficial dump from archive.org: resumable download verified against the published MD5/SHA-1, "
   "then a restartable import.  Skipped when the site is already imported.")
code(r'''
import psycopg
from invariantguard.datasets.common import research_admin_url

def se_imported() -> bool:
    url = research_admin_url().rsplit("/", 1)[0] + "/ig_se_dba"
    try:
        with psycopg.connect(url, connect_timeout=5) as c:
            return c.execute("SELECT to_regclass('se.posts')").fetchone()[0] is not None
    except Exception:
        return False

if RUN_DATASETS and not se_imported():
    py("download_datasets.py", "--site", SE_SITE)
    py("import_stackexchange.py", "--site", SE_SITE)
else:
    print("Stack Exchange already imported (or RUN_DATASETS = False): skipped")
report = ROOT / "results" / "datasets" / f"stackexchange_{SE_SITE}_import.json"
if report.exists():
    data = json.loads(report.read_text())
    cols = ["rows_loaded", "rows_rejected", "exact_row_count", "load_seconds", "total_relation_bytes"]
    display(Markdown(f"**Import of {data['site']}**: {data['total_seconds']:.0f} s, "
                     f"database {data['database_bytes'] / 1e9:.2f} GB"),
            pd.DataFrame(data["tables"]).T[[c for c in cols if c in pd.DataFrame(data["tables"]).T.columns]])
    if data.get("references"):
        display(Markdown("**Foreign-key references** (orphans are recorded, never silently dropped)"),
                pd.DataFrame(data["references"]))
# TPC-E: EGen must be downloaded manually under the TPC licence; this only reports whether a kit is present.
tpce_status = py("download_datasets.py", "--tpce", check=False)
print("TPC-E kit present" if tpce_status == 0 else
      "TPC-E: not available (manual licensed download; see datasets/tpce/README.md) - TPC-E steps are skipped")
''')

md("## 5. E1–E5, E8: correctness, precision, coverage, latency, storage, ablation\n"
   "Every statement is executed by the exact oracle (and rolled back); every configuration's certified bound "
   "and static verdict is compared with the truth.")
code(r'''
py("run_correctness.py", "--synthetic-rows", SIZES["synthetic_rows"],
   "--synthetic-statements", SIZES["synthetic_statements"], "--se-statements", SIZES["se_statements"], check=False)
summary = load_json("results/extensions/summary.json")
for name, w in summary["workloads"].items():
    display(Markdown(f"### `{name}` ({w['source']}, {w['statements']} statements)"))
    e1 = pd.DataFrame(w["E1_correctness"]).T[["certified_underestimations", "lower_bound_overestimations",
                                              "incorrect_static_safe", "incorrect_static_violation", "decisions"]]
    display(Markdown("**E1 correctness** (non-zero = soundness violation)"), e1)
    display(Markdown("**E2/E3/E8 precision and check-level coverage by configuration** (unit: one invariant "
                     "check = statement × relation × threshold K)"), pd.DataFrame(w["E8_ablation"]).set_index("ablation"))
    stmt = w.get("E3_statement_level", {})
    for a in ("original", "fixed", "all"):
        if a in stmt:
            t = pd.DataFrame({f"{scope}: {o}": {f"K={k}": round(100 * v[o], 1) for k, v in d["by_threshold"].items()}
                              for scope, d in stmt[a].items() for o in ("static_execute", "static_block", "shadow")}).T
            display(Markdown(f"**E3 statement level, `{a}`** (% of statements: executed statically / blocked "
                             "statically / sent to shadow; invariants on all relations the statement can change, or "
                             "on the target only)"), t)
    lat = {a: v["static_analysis_per_statement_ms"] for a, v in w["E4_latency"]["per_ablation"].items()}
    display(Markdown("**E4 static analysis time per statement (ms)**"),
            pd.DataFrame(lat).T[["median", "p95", "p99"]])
    display(Markdown("**E5 storage / memory**"), pd.Series(w["E5_storage"], name="value").to_frame())
''')
code(r'''
for name in summary["workloads"]:
    for kind in ("tightness", "coverage", "baseline_vs_extension", "latency"):
        show_image(f"results/reports/figures/{kind}_{name}.png")
''')

md("## 6. IG-Bench v3 end-to-end\nThe original benchmark through the original Experiment 1 runner, per configuration.")
code(r'''
py("run_igbench_ablations.py", *(["--ablations", *SIZES["igbench"]] if SIZES["igbench"] else []))
sys.path.insert(0, str(ROOT / "scripts"))
import importlib, build_research_report
importlib.reload(build_research_report)
display(pd.DataFrame(build_research_report.igbench_table()).set_index("ablation"))
''')

md("## 7. E7 concurrency\nA concurrent INSERT lands before the decision, between decision and execution, or races it. "
   "Only the locked executor (lock → validate → execute → commit) should show 0 unsafe commits everywhere.")
code(r'''
py("run_concurrency.py", "--trials", SIZES["concurrency_trials"])
e7 = load_json("results/extensions/e7_concurrency.json")
display(pd.DataFrame(e7["summary"]).T.drop(columns=["locked_status"], errors="ignore"))
''')

md("## 8. E6 scalability\nCertificate construction, size and latency vs. shadow execution as the database grows "
   "(free disk is checked before each size).")
code(r'''
py("run_scalability.py", "--rows", *SIZES["scale_rows"], "--statements", SIZES["scale_statements"])
e6 = load_json("results/extensions/e6_scalability.json")
display(pd.DataFrame([{"rows": r["rows"], "status": r["status"], "db_MB": (r.get("database_bytes") or 0) / 1e6,
                       "ext_snapshot_s": r.get("extended_snapshot_seconds"),
                       "orig_snapshot_s": r.get("original_snapshot_seconds"),
                       "certificates_kB": (r.get("extended_snapshot_bytes") or 0) / 1e3,
                       "median_U/A original": (r.get("E2_median_ratio") or {}).get("original"),
                       "median_U/A all": (r.get("E2_median_ratio") or {}).get("all"),
                       "underestimates original": ((r.get("E1") or {}).get("original") or {}).get("certified_underestimations"),
                       "underestimates all": ((r.get("E1") or {}).get("all") or {}).get("certified_underestimations")}
                      for r in e6]).set_index("rows"))
show_image("results/reports/figures/scalability_time.png")
show_image("results/reports/figures/scalability_storage.png")
''')

md("## 9. E8b full-factorial ablation: leave-one-out, interactions, repeated seeds\n"
   "All 32 subsets of {atoms, r6, r7, r8, interval} (incl. the five `all-minus-*` configurations) plus `original`, "
   "repeated over seeds; mean and 95 % CI over seeds.\n\n"
   "**Quick mode** uses 2 seeds and tiny workloads in a separate folder: its intervals are very wide and only "
   "show that the pipeline works — use `MODE = \"full\"` (10 seeds) for numbers you report.\n\n"
   "Two coverage levels: **check level** (`static_coverage`) and **statement level** (`stmt_*`: a statement is "
   "executed or blocked statically only if all its checks are decided).  Interactions are **exploratory**; "
   "p-values are Holm-adjusted over all interaction contrasts of a workload.")
code(r'''
FACTORIAL_DIR = ROOT / ("results/extensions/factorial_quick" if MODE == "quick" else "results/extensions/factorial")
py("run_factorial.py", *SIZES["factorial"], *(["--output-dir", FACTORIAL_DIR] if MODE == "quick" else []))
fsum = json.loads((FACTORIAL_DIR / "summary.json").read_text())

def ci(d, scale=1.0):
    if d["mean"] is None:
        return "–"
    lo, hi = d["ci95"]
    return f"{d['mean'] * scale:.3g}" if lo is None or lo != lo else f"{d['mean'] * scale:.3g} [{lo * scale:.3g}, {hi * scale:.3g}]"

for workload, result in fsum["workloads"].items():
    display(Markdown(f"### `{workload}` — seeds {result['seeds']}"))
    sound = pd.DataFrame(result["soundness_totals"]).T
    display(Markdown("**Soundness totals over all seeds** (every extended configuration should be 0)"),
            pd.DataFrame({"all extended configurations": sound.drop(index="original", errors="ignore").sum(),
                          "original": sound.loc["original"] if "original" in sound.index else None}).T)
    named = ["original", "fixed", "fixed+atoms", "fixed+r6", "fixed+r7", "fixed+r8", "fixed+interval",
             "all-minus-atoms", "all-minus-r6", "all-minus-r7", "all-minus-r8", "all-minus-interval", "all"]
    display(Markdown("**Named configurations** (mean [95 % CI])"), pd.DataFrame(
        {a: {m: ci(result["configs"][a][m]) for m in ("static_coverage", "stmt_static_decided", "stmt_static_execute",
                                                         "static_safe", "static_violation",
                                                         "median_U_over_A", "static_ms_median")}
         for a in named if a in result["configs"]}).T)
    for a in ("original", "fixed", "all"):
        if a in result.get("statement_level", {}):
            display(Markdown(f"**Statement level by threshold, `{a}`** (% of statements, mean [95 % CI])"),
                    pd.DataFrame({o: {f"K={k}": ci(v[o], 100) for k, v in result["statement_level"][a].items()}
                                  for o in ("static_execute", "static_block", "shadow")}).T)
    effects = result.get("effects", {})
    for metric, scale, unit in (("static_coverage", 100, "percentage points"),
                                ("stmt_static_decided", 100, "percentage points"),
                                ("log10_gmean_U_over_A", 1, "log10")):
        if metric not in effects:
            continue
        comps = effects[metric]["components"]
        display(Markdown(f"**Contribution to `{metric}` ({unit})**"), pd.DataFrame(
            {c: {k: ci(v[k], scale) for k in ("single_addition", "leave_one_out", "main_effect", "shapley")}
             for c, v in comps.items()}).T)
        display(Markdown(f"**Two-way interactions on `{metric}` (exploratory)**"), pd.DataFrame(
            {t: {"effect [95 % CI]": ci(d, scale), "p": d.get("p"), "p (Holm)": d.get("p_holm")}
             for t, d in sorted(effects[metric]["interactions"].items(), key=lambda kv: -abs(kv[1]["mean"] or 0))}).T)
        display(Markdown("Minimal component sets reaching 95 % of the full improvement: "
                         + ", ".join(f"`{s}`" for s in effects[metric]["minimal_sufficient_subsets"]["subsets"])))
    figures = FACTORIAL_DIR / "figures" if MODE == "quick" else ROOT / "results/reports/figures"
    for kind in ("coverage", "stmt_decided", "tightness"):
        show_image((figures / f"factorial_{kind}_{workload}.png").relative_to(ROOT))
''')

md("## 9b. E9: SQL written by an LLM agent\n"
   "A language model (default `claude-opus-5-5`) receives the schema and a natural-language maintenance task and returns "
   "one SQL statement; InvariantGuard verifies it with every configuration and the exact oracle supplies the truth.\n\n"
   "**Step 1 calls the Claude API** and runs only if `RUN_LLM_GENERATION = True` (first cell) and credentials are set "
   "(`ant auth login`, or `ANTHROPIC_API_KEY`).  Answers are cached in `datasets/llm_workload/`; step 2 evaluates "
   "the cache offline.")
code(r'''
py("generate_llm_workload.py", "--dry-run")
if RUN_LLM_GENERATION:
    py("generate_llm_workload.py", *(["--limit", LLM_GENERATION_LIMIT] if LLM_GENERATION_LIMIT else []), check=False)
else:
    print("RUN_LLM_GENERATION is False: no API call; evaluating whatever answers are already cached.")
''')
code(r'''
py("run_llm_workload.py", *(["--ablations", "original", "fixed+r8", "all"] if MODE == "quick" else []), check=False)
report = ROOT / "results/reports/LLM_WORKLOAD.md"
if report.exists():
    display(Markdown(report.read_text(encoding="utf-8")))
else:
    print("No LLM answers cached yet: run step 1 with RUN_LLM_GENERATION = True.")
''')

md("## 10. Report tables\n`results/reports/RESULTS.md` regenerated from the result files (the interpretation is in "
   "`results/reports/RESEARCH_REPORT.md`).")
code(r'''
py("build_research_report.py")
text = (ROOT / "results/reports/RESULTS.md").read_text(encoding="utf-8")
display(Markdown(text.split("## Checksums")[0]))
''')

md("## Finish\nQuick mode restores the original `results/` folder (outputs above stay visible in this notebook). "
   "If a step failed, you can run this cell directly to restore.")
code(r'''
if MODE == "quick" and not KEEP_QUICK_RESULTS:
    restore_results()
    print("quick-mode outputs discarded; the shipped results/ are back")
elif MODE == "quick":
    print("quick-mode results kept in results/; original copy in", BACKUP)
else:
    print("full run complete: results/ now holds this machine's results")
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
