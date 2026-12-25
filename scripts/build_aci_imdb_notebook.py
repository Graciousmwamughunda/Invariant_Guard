#!/usr/bin/env python3
"""Generate notebooks/23_aci_imdb.ipynb: bring IMDb into the ACI experiments.

    python scripts/build_aci_imdb_notebook.py

Checks the IMDb download, database and main-experiment result file on this computer, imports and
runs what is missing, then runs ACI v2 and the repeated ablation (stability) on IMDb.  Re-uses the
setup and database cells of notebook 21.  Stored without outputs; run it top to bottom.
"""

from __future__ import annotations

import sys
from pathlib import Path

import nbformat
from nbformat.v4 import new_code_cell, new_markdown_cell, new_notebook

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "notebooks" / "23_aci_imdb.ipynb"
sys.path.insert(0, str(ROOT / "scripts"))
import build_aci_notebook as nb21  # noqa: E402


def cell_after(heading: str) -> str:
    for i, (kind, src) in enumerate(nb21.CELLS):
        if kind == "md" and src.startswith(heading):
            return nb21.CELLS[i + 1][1]
    raise KeyError(heading)


CELLS: list[tuple[str, str]] = []


def md(text: str) -> None:
    CELLS.append(("md", text.strip()))


def code(text: str) -> None:
    CELLS.append(("code", text.strip()))


md(r"""
# 23 — ACI on IMDb (230 M rows, 21 GB)

ACI needs three things for a dataset, in this order:

1. the **downloaded files** (`datasets/imdb/raw/*.tsv.gz`, seven files);
2. the **imported database** `ig_imdb` with its 10 ON DELETE CASCADE foreign keys;
3. the **main-experiment result file** `results/realdata/raw/imdb.jsonl`: the 320 statements with
   the oracle's measured change and the certificate for each.  ACI starts from that certificate
   and is checked against that oracle.

The result file must come from **this computer's** import: IMDb publishes new files every day, so a
file computed on another download (for example the one shipped in the ZIP, now under
`results/shipped_reference/`) does not match your database.  Step 2 checks this.

Then: ACI v2 on IMDb (step 5) and the repeated ablation (step 6, same as notebook 22).  The
stability report is rebuilt over every workload that finished all repetitions, so IMDb joins the
nine workloads of notebook 22.

**Time:** import ~25-60 min; main experiment ~2-3 h (the exact oracle executes each of the 320
statements on 21 GB in a rolled-back transaction); ACI v2 a few minutes; stability 3 repetitions ×
3 runs per statement (up to `RECORD_BUDGET_MS` each).  Every step is skipped when its output exists.

**Licence:** IMDb non-commercial datasets, personal and non-commercial use only.

Run every cell from top to bottom (*Kernel → Restart Kernel*, then *Run → Run All Cells*).  Do not
run notebook 20 at the same time (two imports at once fail).
""")

md("## 0. Parameters — edit, then run all cells")
code(r'''
import os

IMPORT_IF_MISSING = True        # import ig_imdb from datasets/imdb/raw (downloads missing files first)
RESET_IMPORT = False            # True: drop a half-finished ig_imdb and import again
RUN_MAIN_IF_MISSING = True      # run the main experiment on IMDb if its result file is missing or not from this import
RUN_V2 = True                   # ACI v2 (full) on IMDb
RUN_STABILITY = True            # repeated ablation on IMDb
STABILITY_MODELS = ["template", "14b", "32b"]   # LLM runs on IMDb are used only if notebook 20 produced them
REPEAT = 3                      # must equal the REPEAT of notebook 22, so the reports combine
RECORD_BUDGET_MS = 1000
''')

md("## Setup: project root, `.env` settings, helpers")
code(cell_after("## Setup"))

md("## 1. Start PostgreSQL (research instance)")
code(cell_after("## 1. Start PostgreSQL"))

md("""
## 2. Check: download, database, result file

Shows what is on this computer and what the next steps will do.
""")
code(r'''
import importlib
import platform

import psycopg
import run_aci
importlib.reload(run_aci)
from invariantguard.experiments.research.realdata import available

NAMES = ["title.basics", "name.basics", "title.akas", "title.principals", "title.crew", "title.episode", "title.ratings"]
raw_dir = ROOT / "datasets/imdb/raw"
files = {n: (raw_dir / f"{n}.tsv.gz") for n in NAMES}
present = {n: p.exists() for n, p in files.items()}
print("1. downloaded files:", f"{sum(present.values())}/7 in {raw_dir}")
for n, ok in present.items():
    print(f"     {'OK     ' if ok else 'MISSING'} {n}.tsv.gz" + (f"  ({files[n].stat().st_size / 1e6:,.0f} MB)" if ok else ""))


def imdb_db_state():
    with psycopg.connect(ADMIN, autocommit=True) as c:
        if not c.execute("SELECT 1 FROM pg_database WHERE datname = 'ig_imdb'").fetchone():
            return "no database ig_imdb"
    if available(ADMIN, "imdb"):
        return "imported"
    return "ig_imdb exists but the import is not finished (tables or cascade foreign keys missing)"


db_state = imdb_db_state()
print("2. database:", db_state)
import_report = ROOT / "results/datasets/imdb_import.json"
imported_at = json.loads(import_report.read_text(encoding="utf-8"))["finished_at"] if import_report.exists() else None
print("   import finished at:", imported_at or "(no import report on this computer)")


def result_state():
    """'valid' if results/realdata/raw/imdb.* was computed on this computer after this import."""
    meta = ROOT / "results/realdata/raw/imdb.metadata.json"
    raw = next((p for p in [ROOT / "results/realdata/raw/imdb.jsonl", ROOT / "results/realdata/raw/imdb.jsonl.gz"]
                if p.exists()), None)
    if raw is None or not meta.exists():
        return "missing", None
    m = json.loads(meta.read_text(encoding="utf-8"))
    plat = str((m.get("environment") or {}).get("platform", ""))
    same_platform = platform.system().lower() in plat.lower()
    after_import = imported_at is not None and m.get("started_at", "") >= imported_at
    if same_platform and after_import:
        return "valid", m
    why = []
    if not same_platform:
        why.append(f"computed on another platform ({plat[:40]})")
    if not after_import:
        why.append(f"started {m.get('started_at')} before this computer's import finished ({imported_at})")
    return "stale: " + "; ".join(why), m


res_state, res_meta = result_state()
print("3. main-experiment result file:", res_state)
if res_meta:
    print("   statements:", res_meta.get("statements"), " started:", res_meta.get("started_at"),
          " finished:", res_meta.get("finished_at"))
''')

md("""
## 3. Import IMDb (only if needed)

Uses the files in `datasets/imdb/raw/` when all seven are there; otherwise downloads the missing
ones first.  `RESET_IMPORT = True` drops a half-finished `ig_imdb` and starts again.
""")
code(r'''
if db_state == "imported":
    print("IMDb already imported: nothing to do")
elif not IMPORT_IF_MISSING:
    print("IMPORT_IF_MISSING = False: IMDb is not imported, the next steps will skip it")
else:
    args = []
    if all(present.values()):
        args.append("--no-download")
    if RESET_IMPORT or db_state.startswith("ig_imdb exists"):
        if RESET_IMPORT:
            args.append("--reset")
        else:
            print("A half-finished import exists; trying to resume.  If this fails, set RESET_IMPORT = True.")
    py("import_imdb.py", *args)
    db_state = imdb_db_state()
    imported_at = json.loads(import_report.read_text(encoding="utf-8"))["finished_at"] if import_report.exists() else None
    res_state, res_meta = result_state()
    print("database:", db_state)
if import_report.exists():
    r = json.loads(import_report.read_text(encoding="utf-8"))
    display(pd.DataFrame([{"table": t, **v} for t, v in r["tables"].items()]))
''')

md("""
## 4. Main experiment on IMDb (only if its result file is missing or not from this import)

320 template statements; the exact oracle and the certificates that ACI starts from.  About 2-3
hours.  A stale result file is not deleted: it is moved to `results/realdata/raw/stale_imdb_<time>/`.
""")
code(r'''
if db_state != "imported":
    print("IMDb is not imported: skipped")
elif res_state == "valid":
    print("result file is from this import: nothing to do")
elif not RUN_MAIN_IF_MISSING:
    print("RUN_MAIN_IF_MISSING = False: skipped (result file:", res_state + ")")
else:
    if res_state.startswith("stale"):
        keep = ROOT / "results/realdata/raw" / time.strftime("stale_imdb_%Y%m%d_%H%M%S")
        keep.mkdir(parents=True)
        for p in sorted((ROOT / "results/realdata/raw").glob("imdb.*")):
            shutil.move(str(p), str(keep / p.name))
        print("moved the stale result files to", keep)
    py("run_realdata_suite.py", "--datasets", "imdb", "--steps", "main")
    res_state, res_meta = result_state()
    print("result file:", res_state)
''')

md("""
## 5. ACI v2 on IMDb

Adds IMDb rows to `results/reports/ACI_V2_REPORT.md`.
""")
code(r'''
if RUN_V2 and res_state == "valid":
    py("run_aci.py", "--v2", "--datasets", "imdb", "--budget-ms", RECORD_BUDGET_MS)
    show_report("results/reports/ACI_V2_REPORT.md")
else:
    print("skipped (RUN_V2 =", RUN_V2, "; result file:", res_state + ")")
''')

md("""
## 6. Repeated ablation on IMDb (stability)

Same configurations and repetitions as notebook 22 (`full`, `no-certificate`, `probe-only`,
interleaved, rotation shifted per repetition).  The report is rebuilt over every workload that
finished all repetitions: the Stack Exchange workloads of notebook 22 plus IMDb.
""")
code(r'''
if RUN_STABILITY and res_state == "valid":
    py("run_aci.py", "--stability", "--repeat", REPEAT, "--datasets", "imdb", "--models", *STABILITY_MODELS,
       "--budget-ms", RECORD_BUDGET_MS)
else:
    print("skipped (RUN_STABILITY =", RUN_STABILITY, "; result file:", res_state + ")")
show_report("results/reports/ACI_STABILITY.md")
show_image("results/reports/figures/aci_stability.png")
''')

md("""
## 7. Send back

Paste `results/reports/ACI_STABILITY.md` (and the IMDb row of `results/reports/ACI_V2_REPORT.md`).
""")
code(r'''
for rel in ["results/reports/ACI_STABILITY.md", "results/reports/ACI_V2_REPORT.md",
            "results/reports/figures/aci_stability.png"]:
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
