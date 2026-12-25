#!/usr/bin/env python3
"""E18: the count probe (tier 2) on every evaluated statement.

For each raw result file (main template workload per dataset, and every LLM-agent
evaluation), runs the read-only count probe (``extensions/count_probe.py``) on every
statement whose oracle row is in the raw file and writes a sidecar
``results/realdata/countprobe/<raw stem>.jsonl.gz`` with
``{workload, index, status, counts, capped, upper_only, complete, seconds, queries, reason}``.

Each statement is probed in its own REPEATABLE READ READ ONLY transaction on the
database the oracle ran on (the oracle rolls back every statement, so the state is
the one the recorded truth refers to).  The report merges the sidecars into the oracle
rows (``attach``), scores the configuration ``all+probe`` (certificate first, then the
probe) on the same statement x relation x K grid and oracle as every other guard, and
checks every exact count against the oracle's measured change.

    python scripts/run_countprobe.py                          # every raw file whose database exists
    python scripts/run_countprobe.py --datasets se-dba se-unix
    python scripts/run_countprobe.py --budget-ms 1000 --cap 1001  # the defaults
"""

from __future__ import annotations

import argparse
import gzip
import json
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

import psycopg  # noqa: E402

from invariantguard.experiments.research import analysis  # noqa: E402
from invariantguard.experiments.research.realdata import DATASETS, available  # noqa: E402
from invariantguard.experiments.research.run import admin_url  # noqa: E402
from invariantguard.extensions.count_probe import DEFAULT_CAP, Catalog, CountProbe  # noqa: E402
from run_pessbound import raw_files  # noqa: E402

OUT = ROOT / "results/realdata/countprobe"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--datasets", nargs="*", default=None)
    parser.add_argument("--budget-ms", type=float, default=1000.0,
                        help="recording budget; the report applies the decision budget (IG_PROBE_BUDGET_MS, "
                             "default 100) to the measured times")
    parser.add_argument("--cap", type=int, default=DEFAULT_CAP)
    parser.add_argument("--force", action="store_true", help="recompute sidecars that exist")
    args = parser.parse_args()
    admin = admin_url()
    for raw, dataset in raw_files():
        if args.datasets and dataset not in args.datasets:
            continue
        stem = raw.name.removesuffix(".gz").removesuffix(".jsonl")
        sidecar = OUT / f"{stem}.jsonl.gz"
        if sidecar.exists() and not args.force:
            print(f"[E18] {stem}: done earlier")
            continue
        url = available(admin, dataset)
        if url is None or not raw.exists():
            print(f"[E18] {stem}: database or raw file missing; skipped")
            continue
        rows = [r for r in analysis.read_rows([raw]) if r["kind"] == "oracle"]
        records = []
        started = time.perf_counter()
        with psycopg.connect(url) as c:
            catalog = Catalog(c)
            c.rollback()
            probe = CountProbe(c, catalog, cap=args.cap, budget_ms=args.budget_ms)
            for r in rows:
                sql = r.get("sql_full") or r.get("sql")
                c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
                res = probe.probe(sql)
                c.rollback()
                records.append({"workload": r.get("workload"), "index": r["index"], **res.to_json(),
                                "cap": args.cap, "budget_ms": args.budget_ms})
        OUT.mkdir(parents=True, exist_ok=True)
        tmp = sidecar.with_name(sidecar.name + ".part")
        with gzip.open(tmp, "wt", encoding="utf-8") as f:
            for rec in records:
                f.write(json.dumps(rec) + "\n")
        tmp.replace(sidecar)
        st = Counter(x["status"] for x in records)
        secs = sorted(x["seconds"] for x in records if x["status"] == "exact")
        p50 = secs[len(secs) // 2] * 1000 if secs else float("nan")
        print(f"[E18] {stem}: {len(records)} statements {dict(st)}, exact p50 {p50:.1f} ms, "
              f"{time.perf_counter() - started:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
