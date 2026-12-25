#!/usr/bin/env python3
"""E11: the pessimistic-bound guard (``baseline-pessbound``) on every evaluated statement.

For each raw result file (main template workload per dataset, and every LLM-agent
evaluation), builds exact statistics of the dataset's database once (cached in
``results/realdata/pessbound/stats/<database>.pkl.gz``), computes the per-relation
upper bound of every statement whose oracle row is in the raw file, and writes a
sidecar ``results/realdata/pessbound/<raw stem>.jsonl.gz`` with
``{workload, index, bounds, seconds}``.  The databases are the ones the oracle ran
on and were not changed since (the oracle rolls back every statement), so the
bounds and the recorded truth refer to the same state.  The report merges the
sidecars into the oracle rows (``pessbound.attach``) and scores the guard with
the same statement x relation x K grid and oracle as every other guard.

    python scripts/run_pessbound.py                       # every raw file whose database exists
    python scripts/run_pessbound.py --datasets se-dba se-unix
"""

from __future__ import annotations

import argparse
import gzip
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import psycopg  # noqa: E402

from invariantguard.experiments.research import analysis  # noqa: E402
from invariantguard.experiments.research.pessbound import Bounder, load_or_build  # noqa: E402
from invariantguard.experiments.research.realdata import DATASETS, LLM_WORKLOADS, available  # noqa: E402
from invariantguard.experiments.research.run import admin_url  # noqa: E402

OUT = ROOT / "results/realdata/pessbound"


def raw_files() -> list[tuple[Path, str]]:
    """(raw file, dataset name) for every finished evaluation."""
    out = []
    for meta in sorted((ROOT / "results/realdata/raw").glob("*.metadata.json")):
        stem = meta.name[: -len(".metadata.json")]
        out.append((meta.parent / f"{stem}.jsonl", stem))
    for meta in sorted((ROOT / "results/extensions/llm/raw").glob("llm-*.metadata.json")):
        stem = meta.name[: -len(".metadata.json")]
        workload = stem[len("llm-"):].split("--", 1)[0]
        if workload in LLM_WORKLOADS:
            out.append((meta.parent / f"{stem}.jsonl", LLM_WORKLOADS[workload]))
    return [(p if p.exists() else p.with_name(p.name + ".gz"), ds) for p, ds in out]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--datasets", nargs="*", default=None)
    parser.add_argument("--force", action="store_true", help="recompute sidecars that exist")
    args = parser.parse_args()
    admin = admin_url()
    for raw, dataset in raw_files():
        if args.datasets and dataset not in args.datasets:
            continue
        stem = raw.name.removesuffix(".gz").removesuffix(".jsonl")
        sidecar = OUT / f"{stem}.jsonl.gz"
        if sidecar.exists() and not args.force:
            print(f"[E11] {stem}: done earlier")
            continue
        url = available(admin, dataset)
        if url is None or not raw.exists():
            print(f"[E11] {stem}: database or raw file missing; skipped")
            continue
        ds = DATASETS[dataset]
        stats_path = OUT / "stats" / f"{ds.database}.pkl.gz"
        built = not stats_path.exists()
        stats = load_or_build(url, ds.schemas, stats_path)
        if built:
            (OUT / "stats" / f"{ds.database}.json").write_text(json.dumps(
                {"database": ds.database, "build_seconds": stats.build_seconds, "built_at": stats.built_at,
                 "tables": {t: {"rows": s.rows, "columns_with_stats": len(s.columns), "columns": len(s.all_columns)}
                            for t, s in stats.tables.items()}}, indent=2), encoding="utf-8")
            print(f"[E11] {ds.database}: statistics built in {stats.build_seconds:.0f}s")
        rows = [r for r in analysis.read_rows([raw]) if r["kind"] == "oracle"]
        records = []
        started = time.perf_counter()
        with psycopg.connect(url, autocommit=True) as c:
            bounder = Bounder(stats, c)
            for r in rows:
                sql = r.get("sql_full") or r.get("sql")
                t0 = time.perf_counter()
                bounds = bounder.bounds(sql)
                records.append({"workload": r.get("workload"), "index": r["index"], "bounds": bounds,
                                "seconds": round(time.perf_counter() - t0, 6)})
        OUT.mkdir(parents=True, exist_ok=True)
        with gzip.open(sidecar, "wt", encoding="utf-8") as f:
            for rec in records:
                f.write(json.dumps(rec) + "\n")
        n_b = sum(1 for x in records if x["bounds"] is not None)
        print(f"[E11] {stem}: {len(records)} statements, {n_b} bounded, {time.perf_counter() - started:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
