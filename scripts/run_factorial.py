#!/usr/bin/env python3
"""Full-factorial ablation with leave-one-out, interactions and repeated seeds.

Runs every one of the 2**5 component subsets (``fixed`` ... ``all``, including
``all-minus-<component>``) plus ``original`` on each workload for each seed,
against the exact oracle, then reports mean, SD and 95 % CI over seeds for
every configuration, single-addition and leave-one-out deltas, factorial main
effects, two-way interactions and Shapley attributions.

    python scripts/run_factorial.py                       # seeds from config/experiments.yaml
    python scripts/run_factorial.py --seeds 1 2 3 --workloads synthetic
    python scripts/run_factorial.py --analyse-only        # recompute tables from existing raw files

Raw: results/extensions/factorial/raw/<workload>-seed<seed>.jsonl (a completed
run is skipped on restart unless --force).  Tables: results/reports/FACTORIAL.md,
results/extensions/factorial/*.csv, summary.json; figures in results/reports/figures/.
"""

from __future__ import annotations

import argparse
import gzip
import json
import shutil
import sys
import time
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from invariantguard.experiments.research import factorial as fx  # noqa: E402
from invariantguard.experiments.research.analysis import read_rows  # noqa: E402
from invariantguard.experiments.research.harness import run_workload  # noqa: E402
from invariantguard.experiments.research.realdata import DATASETS, available  # noqa: E402
from invariantguard.experiments.research.run import admin_url, database_exists, has_table  # noqa: E402
from invariantguard.experiments.research.workloads import (  # noqa: E402
    SE_TABLES, SYNTH_TABLES, Workload, build_synthetic, database_url, ensure_database,
    stackexchange_statements, synthetic_statements,
)
from invariantguard.extensions.config import ExtensionConfig, factorial_ablations  # noqa: E402

OUT = ROOT / "results/extensions/factorial"
RAW = OUT / "raw"
FIGURES = ROOT / "results/reports/figures"
REPORT = ROOT / "results/reports/FACTORIAL.md"
NAMED = ["original", "fixed", "fixed+atoms", "fixed+r6", "fixed+r7", "fixed+r8", "fixed+interval",
         "all-minus-atoms", "all-minus-r6", "all-minus-r7", "all-minus-r8", "all-minus-interval", "all"]


def meta_path(raw: Path) -> Path:
    return raw.parent / (raw.name.split(".jsonl")[0] + ".metadata.json")


def compressed(raw: Path) -> Path:
    return raw.parent / (raw.name + ".gz")


def complete(raw: Path) -> bool:
    """A finished run: metadata written and raw rows present (plain or gzip-compressed)."""
    return meta_path(raw).exists() and (raw.exists() or compressed(raw).exists())


def compress(raw: Path) -> None:
    """Raw rows are ~80 MB per Stack Exchange seed; keep them gzip-compressed (~2 MB)."""
    with raw.open("rb") as src, gzip.open(compressed(raw), "wb", compresslevel=9) as dst:
        shutil.copyfileobj(src, dst)
    raw.unlink()


def run(args, cfg) -> None:
    config = ExtensionConfig.load(ROOT / "config/extensions.yaml")
    ablations = ["original"] + factorial_ablations()
    RAW.mkdir(parents=True, exist_ok=True)
    synth_url = None
    for seed in args.seeds:
        for workload_name in args.workloads:
            raw = RAW / f"{workload_name}-seed{seed}.jsonl"
            if complete(raw) and not args.force:
                print(f"[factorial] {raw.name} exists: skipped", flush=True)
                continue
            if workload_name == "synthetic":
                if synth_url is None:
                    synth_url = ensure_database(admin_url(), "ig_exp_synthetic", reset=True)
                    build_synthetic(synth_url, cfg["synthetic_rows"])
                workload = Workload("synthetic", "synthetic", synth_url, SYNTH_TABLES,
                                    synthetic_statements(synth_url, seed, cfg["synthetic_statements"]), seed,
                                    {"rows": cfg["synthetic_rows"]})
            elif workload_name in DATASETS:  # real public dataset from the registry
                ds = DATASETS[workload_name]
                url = available(admin_url(), workload_name)
                if url is None:
                    print(f"[factorial] {workload_name}: database {ds.database} not imported ({ds.import_command}); skipped")
                    continue
                workload = Workload(workload_name, workload_name, url, ds.tables,
                                    ds.statements(url, seed, cfg["realdata_statements"]), seed,
                                    {"database": ds.database})
            else:
                db = cfg["stackexchange_database"]
                if not (database_exists(db) and has_table(database_url(admin_url(), db), "se.posts")):
                    print(f"[factorial] Stack Exchange database {db} not found: skipped")
                    continue
                url = database_url(admin_url(), db)
                workload = Workload("stackexchange", "stackexchange", url, SE_TABLES,
                                    stackexchange_statements(url, seed, cfg["stackexchange_statements"]), seed,
                                    {"database": db})
            started = time.perf_counter()
            print(f"[factorial] {workload_name} seed {seed}: {len(workload.statements)} statements x "
                  f"{len(ablations)} configurations", flush=True)
            # an interrupted raw file is kept for resume; only --force starts the seed over
            for stale in ((raw,) if args.force else ()) + (compressed(raw), meta_path(raw)):
                stale.unlink(missing_ok=True)
            run_workload(workload, ablations, config, raw, shadow_samples=0, oracle_timeout_ms=120_000,
                         resume=not args.force)  # continue an interrupted seed
            compress(raw)
            print(f"[factorial] {workload_name} seed {seed} done in {time.perf_counter() - started:.0f}s", flush=True)


def analyse(workloads: list[str]) -> int:
    summary = {"generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "workloads": {}}
    lines = ["# Full-factorial ablation, leave-one-out, interactions, repeated seeds", "",
             f"Generated {summary['generated_at']} by `scripts/run_factorial.py`.  Design and estimators: "
             "`src/invariantguard/experiments/research/factorial.py`.", "",
             "* 32 configurations = every subset of {atoms, r6, r7, r8, interval} on top of `fixed` "
             "(includes the 5 single additions and the 5 leave-one-out configurations), plus `original`.",
             "* Each seed samples a different statement workload; within a seed all configurations see the same "
             "statements, data and oracle results (paired design).  The synthetic data is deterministic and the "
             "Stack Exchange data is one fixed dump, so the intervals reflect workload sampling, not data variation.",
             "* Cells show mean [95 % Student-t CI] over seeds.",
             "* Two coverage metrics, both reported.  **Check level** (`static_coverage`, `static_safe`, "
             "`static_violation`): fraction of (statement, relation, threshold K) invariant checks decided "
             "statically, K ∈ {0, 1, 10, 100, 1000}.  **Statement level** (`stmt_*`): per (statement, K), the "
             "invariant set is \"at most K rows changed\" on every relation the statement can change; the "
             "statement is *executed* statically if all its checks are certified satisfied, *blocked* if any is "
             "certified violated, otherwise sent to *shadow* execution.  `stmt_static_decided` = execute + block, "
             "averaged over K.  Statement level is what an operator sees and is lower than check level.",
             "* Interaction findings are **exploratory** (not pre-registered); p-values are Holm-adjusted over "
             "all interaction contrasts of a workload.", ""]
    failures = 0
    for workload in workloads:
        per_seed = {}
        for meta in sorted(RAW.glob(f"{workload}-seed*.metadata.json")):
            raw = RAW / meta.name.replace(".metadata.json", ".jsonl")
            if not complete(raw):
                continue
            seed = int(meta.name.split("seed")[1].split(".")[0])
            per_seed[seed] = fx.run_metrics(read_rows([raw if raw.exists() else compressed(raw)]))
        if not per_seed:
            continue
        result = fx.analyse(per_seed)
        summary["workloads"][workload] = result
        fx.write_config_csv(OUT / f"configs_{workload}.csv", result)
        fx.write_effects_csv(OUT / f"effects_{workload}.csv", result)
        FIGURES.mkdir(parents=True, exist_ok=True)
        fx.effect_plot(result, "static_coverage", FIGURES / f"factorial_coverage_{workload}.png",
                       f"Contribution to static coverage — {workload} (95 % CI over seeds)", "percentage points",
                       scale=100)
        fx.effect_plot(result, "log10_gmean_U_over_A", FIGURES / f"factorial_tightness_{workload}.png",
                       f"Contribution to log10 geo-mean U/A — {workload} (negative = tighter)", "log10 change")
        fx.effect_plot(result, "stmt_static_decided", FIGURES / f"factorial_stmt_decided_{workload}.png",
                       f"Contribution to statement-level static decisions — {workload} (95 % CI over seeds)",
                       "percentage points", scale=100)
        lines += fx.markdown(workload, result, NAMED)
        failures += sum(v for a, t in result["soundness_totals"].items() if a != "original" for v in t.values())
    fx.write_json(OUT / "summary.json", summary)
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    print("\nextended configurations: " + ("NO soundness violation observed" if not failures
                                           else f"{failures} SOUNDNESS VIOLATIONS"))
    return 1 if failures else 0


def main() -> int:
    cfg = yaml.safe_load((ROOT / "config/experiments.yaml").read_text())["factorial"]
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--seeds", nargs="*", type=int, default=cfg["seeds"])
    parser.add_argument("--workloads", nargs="*", default=["synthetic", "stackexchange"],
                        choices=["synthetic", "stackexchange", *DATASETS])
    parser.add_argument("--synthetic-statements", type=int, default=cfg["synthetic_statements"])
    parser.add_argument("--se-statements", type=int, default=cfg["stackexchange_statements"])
    parser.add_argument("--realdata-statements", type=int, default=cfg.get("realdata_statements", 320),
                        help="statements per seed for the registry datasets (se-dba, se-unix, se-superuser, imdb, ...)")
    parser.add_argument("--force", action="store_true", help="re-run seeds whose raw file already exists")
    parser.add_argument("--analyse-only", action="store_true")
    parser.add_argument("--output-dir", type=Path, default=None,
                        help="write raw files, tables, figures and FACTORIAL.md here instead of results/ "
                             "(used by run_all_experiments --quick so smoke runs never mix with real data)")
    args = parser.parse_args()
    if args.output_dir is not None:
        global OUT, RAW, FIGURES, REPORT
        OUT = args.output_dir.resolve()
        RAW, FIGURES, REPORT = OUT / "raw", OUT / "figures", OUT / "FACTORIAL.md"
    cfg = {**cfg, "synthetic_statements": args.synthetic_statements, "stackexchange_statements": args.se_statements,
           "realdata_statements": args.realdata_statements}
    if not args.analyse_only:
        run(args, cfg)
    return analyse(args.workloads)


if __name__ == "__main__":
    sys.exit(main())
