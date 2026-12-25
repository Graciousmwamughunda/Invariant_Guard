#!/usr/bin/env python3
"""Import a downloaded Stack Exchange dump into PostgreSQL (restartable).

    python scripts/download_datasets.py --site dba.stackexchange.com
    python scripts/import_stackexchange.py --site dba.stackexchange.com

Re-running resumes after the last committed chunk.  ``--reset`` drops the
target database first.  The report goes to
``results/datasets/stackexchange_<site>_import.json``.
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

from invariantguard.datasets.common import configure_logging, research_admin_url  # noqa: E402
from invariantguard.datasets.stackexchange import LOAD_ORDER, import_site  # noqa: E402


def database_url(base: str, dbname: str) -> str:
    params = psycopg.conninfo.conninfo_to_dict(base)
    params["dbname"] = dbname
    return psycopg.conninfo.make_conninfo(**params)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--site", default="dba.stackexchange.com")
    parser.add_argument("--raw", default=str(ROOT / "datasets/stackexchange/raw"))
    parser.add_argument("--workdir", default=str(ROOT / "datasets/stackexchange/work"))
    parser.add_argument("--admin-url", default=None, help="default: IG_RESEARCH_ADMIN_URL if reachable, else DATABASE_URL")
    parser.add_argument("--dbname", default=None, help="target database (default ig_se_<site>)")
    parser.add_argument("--tables", nargs="*", default=list(LOAD_ORDER))
    parser.add_argument("--fk-mode", choices=["none", "validated", "cascade-experiment"], default="cascade-experiment")
    parser.add_argument("--limit-rows", type=int, default=None, help="partial import (marked partial in the report)")
    parser.add_argument("--chunk-rows", type=int, default=200_000)
    parser.add_argument("--keep-xml", action="store_true")
    parser.add_argument("--reset", action="store_true")
    parser.add_argument("--report", default=None)
    args = parser.parse_args()
    configure_logging()
    args.admin_url = args.admin_url or research_admin_url()
    dbname = args.dbname or "ig_se_" + args.site.split(".")[0].replace("-", "_")
    url = database_url(args.admin_url, dbname)
    if args.reset:
        with psycopg.connect(args.admin_url, autocommit=True) as c:
            c.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(dbname)))
        (Path(args.workdir) / f"{args.site}.state.json").unlink(missing_ok=True)
    report = import_site(site=args.site, raw=Path(args.raw), workdir=Path(args.workdir), url=url,
                         admin_url=args.admin_url, tables=args.tables, fk_mode=args.fk_mode,
                         limit_rows=args.limit_rows, chunk_rows=args.chunk_rows, keep_xml=args.keep_xml)
    manifest = Path(args.raw) / f"{args.site}.download_manifest.json"
    report["download_manifest"] = json.loads(manifest.read_text()) if manifest.exists() else None
    report["database"] = dbname
    report["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    out = Path(args.report or ROOT / f"results/datasets/stackexchange_{args.site}_import.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    print(f"report -> {out}")
    for table, entry in report["tables"].items():
        print(f"  {table:12s} rows={entry.get('exact_row_count')} rejected={entry.get('rows_rejected_total')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
