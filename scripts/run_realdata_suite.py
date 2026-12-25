#!/usr/bin/env python3
"""PVLDB evaluation suite on real public datasets only (no synthetic data).

Steps (each restartable; finished outputs are kept and skipped):

  datasets   size / row / FK statistics of every imported dataset        -> results/realdata/datasets.json
  main       E1-E5, E8 + competing baselines: every configuration of
             config.ABLATIONS and the baselines of baselines.py on a
             template workload per dataset, exact oracle               -> results/realdata/raw/<dataset>.jsonl
  factorial  2^5 factorial + original over seeds per dataset           -> results/realdata/factorial/
  llm        E9: SQL written by local open-weights LLMs (cached
             generations) verified by every configuration + baselines  -> results/extensions/llm/
  report     tables + figures                                          -> results/reports/REALDATA_REPORT.md

    python scripts/run_realdata_suite.py                      # everything available
    python scripts/run_realdata_suite.py --steps main report
    python scripts/run_realdata_suite.py --datasets se-dba imdb --steps main

Datasets are imported beforehand (see RUN_EXPERIMENTS.md): Stack Exchange
sites with scripts/download_datasets.py + scripts/import_stackexchange.py,
IMDb with scripts/import_imdb.py.  A dataset that is not imported is skipped
and reported as such; nothing is replaced by synthetic data.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from invariantguard.experiments.research.harness import run_workload  # noqa: E402
from invariantguard.experiments.research.realdata import DATASETS, available, size_info  # noqa: E402
from invariantguard.experiments.research.run import admin_url  # noqa: E402
from invariantguard.experiments.research.workloads import Workload  # noqa: E402
from invariantguard.extensions.config import ABLATIONS, ExtensionConfig  # noqa: E402

OUT = ROOT / "results/realdata"
STEPS = ["datasets", "main", "factorial", "llm", "report"]


def step_datasets(names: list[str]) -> dict:
    out = {}
    for name in names:
        ds = DATASETS[name]
        url = available(admin_url(), name)
        if url is None:
            out[name] = {"imported": False, "import_command": ds.import_command}
            print(f"[datasets] {name}: not imported ({ds.import_command})")
            continue
        info = size_info(url, ds.tables)
        out[name] = {"imported": True, "database": ds.database, "licence": ds.licence, **info}
        print(f"[datasets] {name}: {info['rows_total']:,} rows, {info['database_bytes'] / 1e9:.2f} GB, "
              f"{info['foreign_keys']} FKs")
    OUT.mkdir(parents=True, exist_ok=True)
    previous = json.loads((OUT / "datasets.json").read_text()) if (OUT / "datasets.json").exists() else {}
    previous.update({k: v for k, v in out.items() if v["imported"] or k not in previous})
    (OUT / "datasets.json").write_text(json.dumps(previous, indent=1))
    return out


def step_main(names: list[str], cfg: dict, force: bool) -> None:
    config = ExtensionConfig.load(ROOT / "config/extensions.yaml")
    for name in names:
        raw = OUT / "raw" / f"{name}.jsonl"
        if raw.with_suffix(".metadata.json").exists() and not force:
            print(f"[main] {name}: done earlier ({raw.relative_to(ROOT)}); skipped")
            continue
        url = available(admin_url(), name)
        if url is None:
            print(f"[main] {name}: not imported; skipped")
            continue
        ds = DATASETS[name]
        statements = ds.statements(url, cfg["seed"], cfg["statements"])
        workload = Workload(name, name, url, ds.tables, statements, cfg["seed"], {"database": ds.database})
        print(f"[main] {name}: {len(statements)} statements x {len(ABLATIONS)} configurations + baselines", flush=True)
        t0 = time.perf_counter()
        run_workload(workload, list(ABLATIONS), config, raw, shadow_samples=cfg["shadow_samples"],
                     oracle_timeout_ms=cfg["oracle_timeout_ms"])
        print(f"[main] {name}: done in {time.perf_counter() - t0:.0f}s", flush=True)


def py(*args: str) -> int:
    print("[suite] python " + " ".join(args), flush=True)
    return subprocess.call([sys.executable, *args], cwd=ROOT)


def main() -> int:
    cfg = yaml.safe_load((ROOT / "config/experiments.yaml").read_text())["realdata"]
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--datasets", nargs="*", default=cfg["datasets"], choices=list(DATASETS))
    parser.add_argument("--steps", nargs="*", default=STEPS, choices=STEPS)
    parser.add_argument("--seeds", nargs="*", type=int, default=cfg["factorial_seeds"])
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    status = 0
    imported = [n for n in args.datasets if available(admin_url(), n) is not None]
    if "datasets" in args.steps:
        step_datasets(args.datasets)
    if "main" in args.steps:
        step_main(imported, cfg, args.force)
    if "factorial" in args.steps and imported:
        status |= py("scripts/run_factorial.py", "--workloads", *imported, "--seeds", *map(str, args.seeds),
                     "--realdata-statements", str(cfg["statements"]), "--output-dir", str(OUT / "factorial"))
    if "llm" in args.steps:
        from invariantguard.experiments.research.realdata import LLM_WORKLOADS

        workloads = [w for w in cfg["llm_workloads"] if LLM_WORKLOADS[w] in imported]
        models = [Path(m).name.removesuffix(".gguf") for m in cfg["local_models"] if (ROOT / m).exists()]
        if workloads and models:
            status |= py("scripts/run_llm_workload.py", "--workloads", *workloads, "--models", *models)
        else:
            print("[llm] no imported workload or no local model; skipped")
    if "report" in args.steps:
        status |= py("scripts/build_realdata_report.py")
    return status


if __name__ == "__main__":
    raise SystemExit(main())
