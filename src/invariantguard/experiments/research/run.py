"""Entry points shared by scripts/run_*.py."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

import psycopg

from invariantguard.experiments.research import analysis, plots
from invariantguard.experiments.research.harness import ROOT, run_workload
from invariantguard.experiments.research.workloads import (
    SE_TABLES,
    SYNTH_TABLES,
    Workload,
    build_synthetic,
    database_url,
    ensure_database,
    stackexchange_statements,
    synthetic_statements,
    tpce_statements,
)
from invariantguard.extensions.config import ABLATIONS, ExtensionConfig

RAW = ROOT / "results" / "extensions" / "raw"
SUMMARY = ROOT / "results" / "extensions"
REPORTS = ROOT / "results" / "reports"


_ADMIN_URL: str | None = None


def admin_url() -> str:
    global _ADMIN_URL
    if _ADMIN_URL is None:
        from invariantguard.datasets.common import research_admin_url

        _ADMIN_URL = research_admin_url()
    return _ADMIN_URL


def database_exists(name: str) -> bool:
    with psycopg.connect(admin_url(), autocommit=True) as connection:
        return connection.execute("SELECT 1 FROM pg_database WHERE datname = %s", (name,)).fetchone() is not None


def has_table(url: str, table: str) -> bool:
    with psycopg.connect(url) as connection:
        return connection.execute("SELECT to_regclass(%s)", (table,)).fetchone()[0] is not None


def bound_workloads(
    *,
    synthetic_rows: int = 100_000,
    synthetic_count: int = 400,
    se_count: int = 320,
    se_database: str = "ig_se_dba",
    tpce_database: str = "ig_tpce",
    seed: int = 20261205,
    ablations: list[str] | None = None,
    config: ExtensionConfig | None = None,
) -> list[dict[str, Any]]:
    """E1/E2/E3/E4/E8 raw data on every available workload."""
    ablations = ablations or list(ABLATIONS)
    config = config or ExtensionConfig.load(ROOT / "config" / "extensions.yaml")
    metas = []
    RAW.mkdir(parents=True, exist_ok=True)
    url = ensure_database(admin_url(), "ig_exp_synthetic", reset=True)
    meta = build_synthetic(url, synthetic_rows)
    workload = Workload(f"synthetic-{synthetic_rows}", "synthetic", url, SYNTH_TABLES,
                        synthetic_statements(url, seed, synthetic_count), seed, meta)
    print(f"[E1-E4,E8] {workload.name}: {len(workload.statements)} statements x {len(ablations)} ablations", flush=True)
    metas.append(run_workload(workload, ablations, config, RAW / f"{workload.name}.jsonl"))
    if database_exists(se_database) and has_table(database_url(admin_url(), se_database), "se.posts"):
        url = database_url(admin_url(), se_database)
        workload = Workload("stackexchange-dba", "stackexchange", url, SE_TABLES,
                            stackexchange_statements(url, seed, se_count), seed,
                            {"database": se_database})
        print(f"[E1-E4,E8] {workload.name}: {len(workload.statements)} statements", flush=True)
        metas.append(run_workload(workload, ablations, config, RAW / f"{workload.name}.jsonl",
                                  oracle_timeout_ms=120_000))
    else:
        print(f"[E1-E4,E8] Stack Exchange database {se_database} not found: skipped (run prepare_databases)")
    if database_exists(tpce_database) and has_table(database_url(admin_url(), tpce_database), "tpce.trade"):
        url = database_url(admin_url(), tpce_database)
        with psycopg.connect(url) as connection:
            tables = [r[0] for r in connection.execute(
                "SELECT 'tpce.' || tablename FROM pg_tables WHERE schemaname = 'tpce'")]
        workload = Workload("tpce", "tpce", url, tables, tpce_statements(url, seed, 200), seed, {})
        metas.append(run_workload(workload, ablations, config, RAW / "tpce.jsonl", oracle_timeout_ms=120_000))
    else:
        print("[E1-E4,E8] TPC-E database not loaded: skipped (EGen requires a manual licensed download)")
    return metas


def summarize(raw_dir: Path = RAW, out_dir: Path = SUMMARY) -> dict[str, Any]:
    figures = REPORTS / "figures"
    figures.mkdir(parents=True, exist_ok=True)
    summary: dict[str, Any] = {"generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "workloads": {}}
    all_rows: list[dict[str, Any]] = []
    metas = []
    for raw in sorted(raw_dir.glob("*.jsonl")):
        meta_path = raw.with_suffix(".metadata.json")
        if not meta_path.exists():
            continue
        rows = analysis.read_rows([raw])
        meta = json.loads(meta_path.read_text())
        metas.append(meta)
        all_rows.extend(rows)
        name = meta["workload"]
        e1, e2, e3 = analysis.correctness(rows), analysis.precision(rows), analysis.coverage(rows)
        e3s = analysis.statement_outcomes(rows)
        e4 = analysis.latency(rows, [meta])
        table = analysis.ablation_table(e1, e2, e3)
        summary["workloads"][name] = {"source": meta["source"], "statements": meta["statements"],
                                      "E1_correctness": e1, "E2_precision": e2, "E3_coverage": e3,
                                      "E3_statement_level": e3s,
                                      "E4_latency": e4, "E8_ablation": table,
                                      "E5_storage": {
                                          "database_bytes": meta.get("database_bytes"),
                                          "extended_snapshot_pickled_bytes": meta["extended_snapshot"]["pickled_bytes"],
                                          "original_snapshot_pickled_bytes": (meta.get("original_snapshot") or {}).get("pickled_bytes"),
                                          "python_rss_delta_during_snapshot_bytes": meta["extended_snapshot"]["python_rss_delta_bytes"],
                                          "python_peak_rss_bytes": meta.get("python_peak_rss_bytes"),
                                          "postgres_container_memory_before": meta["extended_snapshot"]["postgres_container_memory_before"],
                                          "postgres_container_memory_after": meta["extended_snapshot"]["postgres_container_memory_after"],
                                      }}
        analysis.write_csv(out_dir / f"ablation_{name}.csv", table)
        ablations = [a for a in analysis.ABLATION_ORDER if a in e2]
        plots.tightness(rows, ablations, figures / f"tightness_{name}.png",
                        f"Bound tightness by ablation — {name} ({meta['source']})")
        plots.coverage(table, figures / f"coverage_{name}.png", f"Static decision coverage — {name}")
        families = sorted(set(e2.get("original", {}).get("by_family_median_ratio", {}))
                          | set(e2.get("all", {}).get("by_family_median_ratio", {})))
        plots.grouped_bars(
            families,
            {a: [e2.get(a, {}).get("by_family_median_ratio", {}).get(f) for f in families]
             for a in ("original", "all") if a in e2},
            figures / f"baseline_vs_extension_{name}.png",
            f"Median U/A per statement family: original vs all extensions — {name}", "median U/A (log)", log=True)
        lat = e4["per_ablation"]
        plots.grouped_bars(
            [a for a in analysis.ABLATION_ORDER if a in lat],
            {"median": [lat[a]["static_analysis_per_statement_ms"].get("median") for a in analysis.ABLATION_ORDER if a in lat],
             "p95": [lat[a]["static_analysis_per_statement_ms"].get("p95") for a in analysis.ABLATION_ORDER if a in lat]},
            figures / f"latency_{name}.png", f"Static analysis time per statement — {name}", "ms (log)", log=True)
    storage = {n: w["E5_storage"] for n, w in summary["workloads"].items()}
    if storage:
        names = list(storage)
        plots.grouped_bars(names, {
            "extended certificates": [storage[n]["extended_snapshot_pickled_bytes"] / 1e6 for n in names],
            "original snapshot": [(storage[n]["original_snapshot_pickled_bytes"] or 0) / 1e6 for n in names],
        }, figures / "certificate_storage.png", "Certificate storage (pickled)", "MB (log)", log=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")
    return summary
