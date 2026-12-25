#!/usr/bin/env python3
"""Generate notebooks/22_aci_stability.ipynb: the ACI ablation repeated, on the template workloads,
the large-model LLM runs (14B, 32B) and IMDb.

    python scripts/build_aci_stability_notebook.py

Re-uses the setup and database cells of notebook 21 (``scripts/build_aci_notebook.py``).
Stored without outputs; run it top to bottom.
"""

from __future__ import annotations

import sys
from pathlib import Path

import nbformat
from nbformat.v4 import new_code_cell, new_markdown_cell, new_notebook

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "notebooks" / "22_aci_stability.ipynb"
sys.path.insert(0, str(ROOT / "scripts"))
import build_aci_notebook as nb21  # noqa: E402


def cell_after(heading: str) -> str:
    """The code cell that follows the Markdown cell starting with ``heading`` in notebook 21."""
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
# 22 — ACI ablation: stability across repetitions, large models and IMDb

Notebook 21 ran the ablation once.  Here it runs **several times** (`REPEAT`), each time with every
configuration started fresh, so each number comes with its spread (mean ± standard deviation) and
every Δ is paired per repetition.

| ablation | purpose | run |
|---|---|---|
| Full ACI | complete proposed method | `full` |
| Without certificate | measure the certificate's contribution | `no-certificate` |
| Without count-based refinement | measure counting's contribution | the recorded certificate (no run) |
| Independent certificate/probe evaluation | measure the benefit of coordinated refinement | certificate + `probe-only` |

**Fair comparison.**  In every repetition the three runs (`full`, `no-certificate`, `probe-only`) go
through each statement one after the other, in an order that rotates from statement to statement and
shifts by one per repetition, so that no configuration always meets a warm (or cold) cache.  (In
notebook 21, `probe-only` ran on its own after the other two: that comparison was not interleaved.)

**Workloads** (`STABILITY_DATASETS` × `STABILITY_MODELS`): the template workload of each dataset and
the LLM-agent runs of the large models (Qwen2.5-Coder 14B and 32B) on it; IMDb if its database is
imported on this computer.

**Outputs** (new files only): `results/realdata/aci/v2/stability/rep<r>/…`,
`results/reports/ACI_STABILITY.md`, `results/reports/figures/aci_stability.png`.

Run every cell from top to bottom (Jupyter: *Kernel → Restart Kernel*, then *Run → Run All Cells*).
""")

md("## 0. Parameters — edit, then run all cells")
code(r'''
import os

STABILITY_DATASETS = ["se-dba", "se-superuser", "se-unix", "imdb"]   # imdb is skipped if not imported
STABILITY_MODELS = ["template", "14b", "32b"]   # "template" = the dataset's template workload; add "3b", "7b" if wanted
REPEAT = 3                                      # independent repetitions (3 = mean ± sd; 5 for tighter spreads)
RECORD_BUDGET_MS = 1000                         # per statement and configuration (same as notebook 21)
FORCE = False                                   # recompute repetitions that already finished
''')

md("## Setup: project root, `.env` settings, helpers")
code(cell_after("## Setup"))

md("## 1. Start PostgreSQL (research instance with the imported datasets)")
code(cell_after("## 1. Start PostgreSQL"))

md("""
## 2. What will run

One row per selected workload: whether its raw result file and its database are on this computer,
and which repetitions are finished.  A workload whose database is missing is skipped (IMDb needs the
import of notebook 20 with `IMPORT_IMDB = True`: about 2 GB download, 21 GB database, several hours).
""")
code(r'''
import importlib

import run_aci
importlib.reload(run_aci)   # always the file on disk, also after an update
from invariantguard.experiments.research.realdata import available

rows = []
for raw, dataset in run_aci.raw_files():
    stem = run_aci.stem_of(raw)
    model = run_aci.model_of(stem, dataset)
    if dataset not in STABILITY_DATASETS or model not in STABILITY_MODELS:
        continue
    db = raw.exists() and available(ADMIN, dataset) is not None
    done = [r for r in range(1, REPEAT + 1)
            if all(run_aci.sidecar_v2(c, stem, run_aci.STABILITY / f"rep{r}").exists() for c in run_aci.ABLATION_CONFIGS)]
    rows.append({"workload": stem.removeprefix("llm-").replace("--", " / "), "dataset": dataset, "model": model,
                 "raw file": raw.exists(), "database": db, "repetitions done": f"{len(done)}/{REPEAT}"})
plan = pd.DataFrame(rows)
display(plan)
for ds in STABILITY_DATASETS:
    if plan.empty or not (plan["dataset"] == ds).any():
        print(f"NOTE: no result files for {ds}: run its experiments in notebook 20 first")
    elif not plan.loc[plan["dataset"] == ds, "database"].any():
        print(f"NOTE: {ds} database not available on this computer: its workloads are skipped")
runnable = int(plan["database"].sum()) if not plan.empty else 0
print(f"{runnable} workload(s) will run, {REPEAT} repetitions each, 3 runs per statement per repetition")
''')

md("""
## 3. Run the repetitions

Resumable: a finished workload of a finished repetition is skipped when the cell is run again.
Time per repetition is roughly three times that of the notebook 21 ablation for the same workloads
(more for IMDb, where a count can take up to `RECORD_BUDGET_MS` per statement).
""")
code(r'''
args = ["--stability", "--repeat", REPEAT, "--datasets", *STABILITY_DATASETS, "--models", *STABILITY_MODELS,
        "--budget-ms", RECORD_BUDGET_MS]
if FORCE:
    args.append("--force")
py("run_aci.py", *args)
''')

md("""
## 4. Stability report

Per group (each dataset × model, then all datasets per model, then all workloads): mean ± sd over the
repetitions of the share of pairs decided without a trial run, and the paired Δ vs Full ACI.  A Δ
whose ± is smaller than its size is stable across repetitions.  *unsafe* and *intervals (violations)*
must be 0.
""")
code(r'''
show_report("results/reports/ACI_STABILITY.md")
show_image("results/reports/figures/aci_stability.png")
p = ROOT / "results/realdata/aci/v2/stability/stability.json"
if p.exists():
    s = json.loads(p.read_text(encoding="utf-8"))
    rows = []
    for group, labels in s.items():
        for label, x in labels.items():
            rows.append({"group": group, "configuration": label,
                         **{f"≤{b} ms": f"{x['curve'][b][0]:.1f} ± {x['curve'][b][1]:.1f}" for b in ["10", "25", "100", "250"]},
                         "Δ25": f"{x['delta']['25'][0]:+.1f} ± {x['delta']['25'][1]:.1f}",
                         "Δ100": f"{x['delta']['100'][0]:+.1f} ± {x['delta']['100'][1]:.1f}",
                         "unsafe": x["unsafe"], "violations": x["violations"]})
    table = pd.DataFrame(rows)
    display(table[table["group"].str.startswith("all")])
    bad = table[(table["unsafe"] > 0) | (table["violations"] > 0)]
    print("SAFETY OK: 0 unsafe, 0 interval violations in every group" if bad.empty else "SAFETY PROBLEM:")
    if not bad.empty:
        display(bad)
''')

md("""
## 5. Send back

Paste `results/reports/ACI_STABILITY.md` into the chat (or attach it).
""")
code(r'''
for rel in ["results/reports/ACI_STABILITY.md", "results/reports/figures/aci_stability.png"]:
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
