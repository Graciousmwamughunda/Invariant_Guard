#!/usr/bin/env python3
"""Download (resumable) and import the public IMDb datasets into PostgreSQL database ``ig_imdb``.

    python scripts/import_imdb.py              # download missing files, import, add cascade FKs
    python scripts/import_imdb.py --no-download

Licence: personal and non-commercial use only (https://developer.imdb.com/non-commercial-datasets/).
The raw files stay in datasets/imdb/raw and are never packaged.  Report:
results/datasets/imdb_import.json.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import psycopg  # noqa: E402
from psycopg import sql  # noqa: E402

from invariantguard.datasets import imdb  # noqa: E402
from invariantguard.datasets.common import configure_logging, research_admin_url  # noqa: E402
from invariantguard.experiments.research.workloads import database_url  # noqa: E402

RAW = ROOT / "datasets/imdb/raw"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dbname", default="ig_imdb")
    parser.add_argument("--no-download", action="store_true")
    parser.add_argument("--reset", action="store_true")
    args = parser.parse_args()
    configure_logging()
    RAW.mkdir(parents=True, exist_ok=True)
    if not args.no_download:
        for name in imdb.FILES:
            target = RAW / f"{name}.tsv.gz"
            subprocess.run(["curl", "-sS", "-f", "-C", "-", "--retry", "5", "-o", str(target),
                            imdb.BASE_URL + f"{name}.tsv.gz"], check=False)
    manifest = {name: {"bytes": (RAW / f"{name}.tsv.gz").stat().st_size, "sha256": sha256(RAW / f"{name}.tsv.gz"),
                       "url": imdb.BASE_URL + f"{name}.tsv.gz",
                       "mtime": time.strftime("%Y-%m-%dT%H:%M:%SZ",
                                              time.gmtime((RAW / f"{name}.tsv.gz").stat().st_mtime))}
                for name in imdb.FILES}
    (RAW / "download_manifest.json").write_text(json.dumps(manifest, indent=2))
    admin = research_admin_url()
    with psycopg.connect(admin, autocommit=True) as c:
        if args.reset:
            c.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(args.dbname)))
        if not c.execute("SELECT 1 FROM pg_database WHERE datname = %s", (args.dbname,)).fetchone():
            c.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(args.dbname)))
    started = time.perf_counter()
    report = imdb.import_imdb(database_url(admin, args.dbname), RAW, log=print)
    report.update({"database": args.dbname, "download_manifest": manifest, "seconds": time.perf_counter() - started,
                   "licence": "IMDb non-commercial datasets: personal and non-commercial use only",
                   "finished_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
    out = ROOT / "results/datasets/imdb_import.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2, default=str))
    for table, entry in report["tables"].items():
        print(f"  {table:15s} rows={entry['rows']:,} bytes={entry['bytes']:,}")
    print(f"report -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
