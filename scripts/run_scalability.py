#!/usr/bin/env python3
"""E6 scalability: snapshot/certificate cost and precision at growing row counts.

    python scripts/run_scalability.py --rows 100000 1000000 10000000
    python scripts/run_scalability.py --rows 50000000      # only after checking disk space

Free disk space is checked before every size against
``rows x bytes_per_item_row_estimate x free_space_factor`` (config/experiments.yaml);
a size that does not fit is skipped and reported, never started.
"""

from __future__ import annotations

import argparse
import json
import statistics
import shutil
import sys
import time
from pathlib import Path

import psycopg
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from invariantguard.experiments.research import analysis  # noqa: E402
from invariantguard.experiments.research.harness import run_workload  # noqa: E402
from invariantguard.experiments.research.run import admin_url  # noqa: E402
from invariantguard.experiments.research.workloads import (  # noqa: E402
    SYNTH_TABLES, Workload, build_synthetic, ensure_database, synthetic_statements,
)
from invariantguard.extensions.config import ExtensionConfig  # noqa: E402
from invariantguard.experiments.research import plots  # noqa: E402


def database_free_bytes() -> tuple[int, str]:
    """Free space where PostgreSQL stores data (inside the server if reachable)."""
    try:
        with psycopg.connect(admin_url(), autocommit=True) as connection:
            # pg_ls_dir requires superuser; fall back to the local disk.
            connection.execute("CREATE TEMP TABLE IF NOT EXISTS ig_df(line text)")
            connection.execute("COPY ig_df FROM PROGRAM 'df -B1 --output=avail \"$PGDATA\" | tail -1'")
            value = connection.execute("SELECT line FROM ig_df").fetchone()[0]
            return int(value.strip()), "server data directory"
    except Exception:  # noqa: BLE001
        return shutil.disk_usage(ROOT).free, "local project disk"


def paired_shadow_seconds(done: list[dict]) -> list[float | None]:
    """Median shadow time over the statements whose shadow time was sampled at every scale
    (the per-scale sample differs, so its median is not comparable across scales)."""
    samples = []
    for r in done:
        raw = ROOT / f"results/extensions/raw_scalability/scale-{r['rows']}.jsonl"
        samples.append({x["index"]: x["seconds"] for x in map(json.loads, raw.open()) if x.get("kind") == "shadow"}
                       if raw.exists() else {})
    common = set.intersection(*map(set, samples)) if samples else set()
    return [statistics.median(s[i] for i in common) if common else None for s in samples]


def main() -> int:
    cfg = yaml.safe_load((ROOT / "config/experiments.yaml").read_text())["scalability"]
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--rows", nargs="*", type=int, default=cfg["rows"])
    parser.add_argument("--statements", type=int, default=cfg["statements"])
    parser.add_argument("--ablations", nargs="*", default=cfg["ablations"])
    parser.add_argument("--seed", type=int, default=20261205)
    parser.add_argument("--out", default=str(ROOT / "results/extensions/e6_scalability.json"))
    parser.add_argument("--merge", action="store_true",
                        help="keep existing entries of --out for other row counts (e.g. add 50M to a 1e5-1e7 run)")
    args = parser.parse_args()
    config = ExtensionConfig.load(ROOT / "config/extensions.yaml")
    results = []
    if (args.merge or not args.rows) and Path(args.out).exists():
        results = [r for r in json.loads(Path(args.out).read_text()) if r["rows"] not in args.rows]
    for rows in args.rows:
        needed = int(rows * cfg["bytes_per_item_row_estimate"] * cfg["free_space_factor"])
        free, where = database_free_bytes()
        entry = {"rows": rows, "free_bytes": free, "free_space_measured_at": where, "required_bytes": needed}
        if free < needed:
            entry["status"] = "skipped: insufficient disk space"
            print(f"[E6] {rows:,} rows skipped: {free / 1e9:.1f} GB free ({where}), need {needed / 1e9:.1f} GB")
            results.append(entry)
            continue
        url = ensure_database(admin_url(), "ig_exp_scale", reset=True)
        meta = build_synthetic(url, rows)
        workload = Workload(f"scale-{rows}", "synthetic", url, SYNTH_TABLES,
                            synthetic_statements(url, args.seed, args.statements), args.seed, meta)
        raw = ROOT / f"results/extensions/raw_scalability/scale-{rows}.jsonl"
        started = time.perf_counter()
        run_meta = run_workload(workload, args.ablations, config, raw, shadow_samples=15, oracle_timeout_ms=600_000)
        data = analysis.read_rows([raw])
        e1, e2, e4 = analysis.correctness(data), analysis.precision(data), analysis.latency(data, [run_meta])
        entry.update({
            "status": "completed", "seconds": round(time.perf_counter() - started, 1),
            "database_bytes": run_meta["database_bytes"], "build": meta,
            "extended_snapshot_seconds": run_meta["extended_snapshot"]["seconds"],
            "extended_snapshot_breakdown": run_meta["extended_snapshot"]["summary"]["build_seconds"],
            "original_snapshot_seconds": (run_meta.get("original_snapshot") or {}).get("seconds"),
            "extended_snapshot_bytes": run_meta["extended_snapshot"]["pickled_bytes"],
            "original_snapshot_bytes": (run_meta.get("original_snapshot") or {}).get("pickled_bytes"),
            "python_peak_rss_bytes": run_meta["python_peak_rss_bytes"],
            "postgres_container_memory_after": run_meta["extended_snapshot"]["postgres_container_memory_after"],
            "E1": {a: {k: v[k] for k in ("certified_underestimations", "incorrect_static_safe",
                                         "lower_bound_overestimations")} for a, v in e1.items()},
            "E2_median_ratio": {a: v["ratio_U_over_A"].get("median") for a, v in e2.items()},
            "E2_p95_ratio": {a: v["ratio_U_over_A"].get("p95") for a, v in e2.items()},
            "certificate_ms_p95": {a: v["certificate_construction_ms"].get("p95") for a, v in e4["per_ablation"].items()},
            "static_ms_median": {a: v["static_analysis_per_statement_ms"].get("median") for a, v in e4["per_ablation"].items()},
            "shadow_ms_median": e4["shadow_ms"].get("median"),
        })
        print(f"[E6] {rows:,}: snapshot {entry['extended_snapshot_seconds']:.1f}s, "
              f"median U/A {entry['E2_median_ratio']}, E1 {entry['E1']}", flush=True)
        results.append(entry)
        Path(args.out).write_text(json.dumps(results, indent=2, default=str), encoding="utf-8")
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(results, indent=2, default=str), encoding="utf-8")
    results.sort(key=lambda r: r["rows"])
    Path(args.out).write_text(json.dumps(results, indent=2, default=str), encoding="utf-8")
    done = [r for r in results if r["status"] == "completed"]
    if done:
        figures = ROOT / "results/reports/figures"
        figures.mkdir(parents=True, exist_ok=True)
        xs = [r["rows"] for r in done]
        plots.line(xs, {"extended snapshot": [r["extended_snapshot_seconds"] for r in done],
                        "original snapshot": [r["original_snapshot_seconds"] for r in done],
                        "shadow (median over statements sampled at every scale)": paired_shadow_seconds(done)},
                   figures / "scalability_time.png", "Snapshot construction vs shadow execution", "seconds", "items rows")
        plots.line(xs, {"extended certificates": [r["extended_snapshot_bytes"] / 1e6 for r in done],
                        "database size": [r["database_bytes"] / 1e6 for r in done]},
                   figures / "scalability_storage.png", "Certificate storage vs database size", "MB", "items rows")
    return 0


if __name__ == "__main__":
    sys.exit(main())
