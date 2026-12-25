#!/usr/bin/env python3
"""Load EGen-generated TPC-E flat files into PostgreSQL.

Prerequisite (manual, licensed): obtain EGen from the TPC (see
datasets/tpce/README.md), build it, and generate flat files, for example::

    EGenLoader -c 1000 -t 1000 -f 500 -w 10 -o datasets/tpce/flat_files

(check the option names against the README of *your* EGen version).  Then::

    python scripts/prepare_tpce.py --flat-dir datasets/tpce/flat_files \
        --customers 1000 --scale-factor 500 --trade-days 10 --egen-version 1.14.0

Without EGen output this script refuses to run (exit status 3); it never
substitutes synthetic data.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import psycopg  # noqa: E402
from psycopg import sql  # noqa: E402

from invariantguard.datasets.common import configure_logging, research_admin_url, require_free_space  # noqa: E402
from invariantguard.datasets.tpce import find_flat_files, import_flat_files, load_spec  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--flat-dir", default=str(ROOT / "datasets/tpce/flat_files"))
    parser.add_argument("--admin-url", default=None, help="default: IG_RESEARCH_ADMIN_URL if reachable, else DATABASE_URL")
    parser.add_argument("--dbname", default="ig_tpce")
    parser.add_argument("--customers", type=int, required=False)
    parser.add_argument("--scale-factor", type=int, required=False)
    parser.add_argument("--trade-days", type=int, required=False)
    parser.add_argument("--egen-version", default=None)
    parser.add_argument("--allow-partial", action="store_true",
                        help="load whatever tables are present (report is labelled partial)")
    parser.add_argument("--reset", action="store_true")
    parser.add_argument("--report", default=str(ROOT / "results/datasets/tpce_import.json"))
    args = parser.parse_args()
    configure_logging()
    args.admin_url = args.admin_url or research_admin_url()
    flat = Path(args.flat_dir)
    tables, _ = load_spec()
    files = find_flat_files(flat, tables)
    if not files:
        print(f"No EGen flat files found in {flat}. TPC-E data must be generated with the official EGen kit;"
              " see datasets/tpce/README.md. Nothing was loaded.")
        return 3
    missing = sorted(set(tables) - set(files))
    if missing and not args.allow_partial:
        print(f"Missing flat files for {len(missing)} tables: {missing}. Use --allow-partial to load anyway.")
        return 4
    total = sum(p.stat().st_size for p in files.values())
    require_free_space(ROOT, int(total * 2.5), "TPC-E import (flat files x2.5 for tables + indexes)")
    params = psycopg.conninfo.conninfo_to_dict(args.admin_url)
    with psycopg.connect(args.admin_url, autocommit=True) as c:
        if args.reset:
            c.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(args.dbname)))
        if not c.execute("SELECT 1 FROM pg_database WHERE datname = %s", (args.dbname,)).fetchone():
            c.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(args.dbname)))
    params["dbname"] = args.dbname
    report = import_flat_files(
        flat_dir=flat, url=psycopg.conninfo.make_conninfo(**params),
        scale={"customers": args.customers, "scale_factor": args.scale_factor, "initial_trade_days": args.trade_days},
        egen_version=args.egen_version,
    )
    report["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    report["database"] = args.dbname
    Path(args.report).parent.mkdir(parents=True, exist_ok=True)
    Path(args.report).write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    print(f"{report['label']}: report -> {args.report}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
