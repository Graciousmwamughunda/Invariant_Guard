#!/usr/bin/env python3
"""E10: end-to-end latency / throughput of guarded agent actions under concurrent load.

See src/invariantguard/experiments/research/endtoend.py for the guards and load modes.
The agent stream is the dataset's template workload (the statements of the main
experiment, in their order).  Run it on an otherwise idle machine: it measures time.

    python scripts/run_endtoend.py --datasets se-dba se-superuser
    python scripts/run_endtoend.py --datasets imdb --statements 120 --modes idle write-same

Outputs: results/endtoend/<dataset>/<mode>--<guard>.jsonl (per statement),
results/endtoend/summary.json (all runs), results/endtoend/environment.json.
Each guard is deployed with its own mechanisms only: the watermark triggers (the
staleness detector of the extended InvariantGuard, also used by the bound guard's
freshness check) are installed for the ``ig-extended`` and ``pessbound`` runs and
removed for the others, and removed at the end.  Within a mode the guards without
triggers run first.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import psutil  # noqa: E402
import psycopg  # noqa: E402

from invariantguard.experiments.research import analysis  # noqa: E402
from invariantguard.experiments.research import endtoend as E  # noqa: E402
from invariantguard.experiments.research.pessbound import load_or_build  # noqa: E402
from invariantguard.experiments.research.realdata import DATASETS, available  # noqa: E402
from invariantguard.experiments.research.run import admin_url  # noqa: E402
from invariantguard.experiments.research.workloads import Statement  # noqa: E402
from invariantguard.extensions.config import ExtensionConfig  # noqa: E402
from invariantguard.extensions.factory import build_verification_stack  # noqa: E402
from invariantguard.extensions.watermarks import install_watermarks  # noqa: E402

OUT = ROOT / "results/endtoend"
LOAD = {  # read table/key, write-same table/key/column, write-other table/key/column
    "se": ("se.posts", "id", "se.posts", "id", "score", "se.badges", "id", "class"),
    "imdb": ("imdb.title", "id", "imdb.title", "id", "runtime_minutes", "imdb.person", "id", "birth_year"),
}


def statements_of(name: str, limit: int | None) -> list[Statement]:
    raw = ROOT / "results/realdata/raw" / f"{name}.jsonl"
    raw = raw if raw.exists() else raw.with_name(raw.name + ".gz")
    rows = sorted((r for r in analysis.read_rows([raw]) if r["kind"] == "oracle"), key=lambda r: r["index"])
    out = [Statement(r.get("sql_full") or r["sql"], r["op"], r["family"], r["target"]) for r in rows]
    return out[:limit] if limit else out


def ids(url: str, table: str, key: str, n: int = 20000) -> list:
    with psycopg.connect(url) as c:
        return [r[0] for r in c.execute(f"SELECT {key} FROM {table} TABLESAMPLE SYSTEM (5) LIMIT %s", (n,))]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--datasets", nargs="*", default=["se-dba", "se-superuser"])
    parser.add_argument("--guards", nargs="*", default=E.GUARDS, choices=E.GUARDS)
    parser.add_argument("--modes", nargs="*", default=E.MODES, choices=E.MODES)
    parser.add_argument("--threshold", type=int, default=100)
    parser.add_argument("--statements", type=int, default=None, help="first N statements of the stream")
    parser.add_argument("--readers", type=int, default=4)
    parser.add_argument("--writers", type=int, default=2)
    parser.add_argument("--shadow-timeout-ms", type=int, default=120_000)
    parser.add_argument("--seed", type=int, default=20261210)
    parser.add_argument("--output", type=Path, default=OUT)
    parser.add_argument("--force", action="store_true", help="re-run (dataset, mode, guard) runs that exist")
    args = parser.parse_args()
    admin = admin_url()
    args.output.mkdir(parents=True, exist_ok=True)
    summary_path = args.output / "summary.json"
    summary = json.loads(summary_path.read_text()) if summary_path.exists() else {}
    (args.output / "environment.json").write_text(json.dumps({
        "cpus": os.cpu_count(), "ram_gb": round(psutil.virtual_memory().total / 1e9, 1),
        "platform": platform.platform(), "python": platform.python_version(),
        "started_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "args": {k: str(v) for k, v in vars(args).items()},
    }, indent=2), encoding="utf-8")
    for name in args.datasets:
        url = available(admin, name)
        if url is None:
            print(f"[E10] {name}: not imported; skipped")
            continue
        ds = DATASETS[name]
        stmts = statements_of(name, args.statements)
        family = "imdb" if name == "imdb" else "se"
        rt, rk, wt, wk, wc, ot, ok, oc = LOAD[family]
        read_ids, write_ids, other_ids = ids(url, rt, rk), ids(url, wt, wk), ids(url, ot, ok)
        stats = load_or_build(url, ds.schemas, ROOT / "results/realdata/pessbound/stats" / f"{ds.database}.pkl.gz")
        def triggers(on: bool) -> None:
            if on:
                with psycopg.connect(url, autocommit=True) as c:
                    install_watermarks(c)
            else:
                E.uninstall_watermarks(url)

        triggers(True)  # the extended snapshot records the (fresh) watermark versions
        try:
            print(f"[E10] {name}: building stacks", flush=True)
            config = ExtensionConfig()
            stacks = {"original": build_verification_stack(url, "original", config=config, install=False,
                                                           shadow_timeout_ms=args.shadow_timeout_ms),
                      "all": build_verification_stack(url, "all", config=config, install=False,
                                                      shadow_timeout_ms=args.shadow_timeout_ms)}
            guards = E.Guards(url, stacks, stats, args.threshold)
            print(f"[E10] {name}: warm-up pass ({len(stmts)} statements, no guard)", flush=True)
            for i, s in enumerate(stmts):
                guards.handle("none", s, i)
            stale = False
            for mode in args.modes:
                bg = None
                if mode != "idle":
                    writers = 0 if mode == "read" else args.writers
                    table, key, col, wids = ((wt, wk, wc, write_ids) if mode == "write-same" else (ot, ok, oc, other_ids))
                    bg = E.Background(args.readers if mode == "read" else max(args.readers - writers, 1), writers,
                                      rt, rk, table, key, col, read_ids, wids)
                order = sorted(args.guards, key=lambda g: g in E.WATERMARK_GUARDS)
                for guard in order:
                    key_name = f"{name}/{mode}/{guard}"
                    out = args.output / name / f"{mode}--{guard}.jsonl"
                    if key_name in summary and out.exists() and not args.force:
                        print(f"[E10] {key_name}: done earlier")
                        continue
                    triggers(guard in E.WATERMARK_GUARDS)
                    if guard == "ig-extended" and stale:  # a real deployment re-certifies after writes
                        t0 = time.perf_counter()
                        stacks["all"] = build_verification_stack(url, "all", config=config, install=False,
                                                                 shadow_timeout_ms=args.shadow_timeout_ms)
                        guards.stacks = stacks
                        print(f"[E10] {name}: re-certified ({time.perf_counter() - t0:.0f}s)", flush=True)
                    if guard == "pessbound":
                        guards.mark_stats_fresh()
                    records = []
                    with E.Load(url, bg, args.seed) as load:
                        started = time.perf_counter()
                        for i, s in enumerate(stmts):
                            records.append(guards.handle(guard, s, i))
                        agent_seconds = time.perf_counter() - started
                        background = load.finish()
                    stale = stale or (bg is not None and bg.writers > 0)
                    out.parent.mkdir(parents=True, exist_ok=True)
                    out.write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")
                    summary[key_name] = {"dataset": name, "mode": mode, "guard": guard, "threshold": args.threshold,
                                         "agent": E.summarise(records, agent_seconds), "background": background}
                    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
                    a = summary[key_name]["agent"]
                    print(f"[E10] {key_name}: {a['statements_per_s']} stmt/s, p50 {a['p50_ms']} ms, "
                          f"p95 {a['p95_ms']} ms, paths {a['paths']}; background "
                          f"{ {k: v.get('ops_per_s') for k, v in background.items() if isinstance(v, dict)} }",
                          flush=True)
            guards.close()
        finally:
            E.uninstall_watermarks(url)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
