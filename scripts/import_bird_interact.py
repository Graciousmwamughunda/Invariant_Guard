#!/usr/bin/env python3
"""Import the BIRD-Interact PostgreSQL databases (lite: 18, full: 22) into the research instance.

BIRD-Interact (ICLR 2026; https://github.com/bird-bench/BIRD-Interact) publishes its task
files on Hugging Face (birdsql/bird-interact-lite, birdsql/bird-interact-full) and its
databases as per-table pg_dump files inside Docker images (``shawnxxh/bird-interact-postgresql``
and ``...-full``, tag v1).  Licence of the data: CC BY-SA 4.0.

Preparing the raw files (done once; the images are never run, the dump files are copied out):

    id=$(docker create shawnxxh/bird-interact-postgresql:v1)
    docker cp $id:/docker-entrypoint-initdb.d/. datasets/bird_interact/raw/lite/ && docker rm $id
    id=$(docker create shawnxxh/bird-interact-postgresql-full:v1)
    docker cp $id:/docker-entrypoint-initdb.d/. datasets/bird_interact/raw/full/ && docker rm $id

Each BIRD database ``<db>`` becomes PostgreSQL database ``ig_bird_<set>_<db>`` (schema
``public``), loaded table by table in the order of BIRD's own loader script
(``init-databases_postgresql.sh``); for the full set, whose folders contain one pg_dump of the
whole database (``<db>_full.sql``, including its enum types), that file is loaded.  The dumps are loaded unchanged except that
``ALTER ... OWNER TO root`` lines are dropped (that role does not exist here).  Before loading,
every file is checked for statements that could reach outside the database (COPY ... PROGRAM,
COPY to/from files, psql meta-commands other than the COPY terminator, untrusted languages);
a file containing one is refused.  Errors are counted per file, as BIRD's loader also continues
after an error.  Report: results/datasets/bird_interact_import.json.

    python scripts/import_bird_interact.py               # both sets
    python scripts/import_bird_interact.py --sets lite --reset
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import psycopg  # noqa: E402
from psycopg import sql  # noqa: E402

from invariantguard.datasets.common import research_admin_url  # noqa: E402
from invariantguard.experiments.research.workloads import database_url  # noqa: E402

RAW = ROOT / "datasets/bird_interact/raw"
REPORT = ROOT / "results/datasets/bird_interact_import.json"
CONTAINER = os.environ.get("IG_RESEARCH_CONTAINER", "invariantguard-research-pgresearch-1")
DONE_COMMENT = "bird-interact import complete"

# Statements that would act outside the database being loaded; the dumps contain none of them.
UNSAFE = re.compile(r"^\s*(COPY\b[^;]*\b(PROGRAM\b|(FROM|TO)\s+'))|^\s*\\(?!\.\s*$)|LANGUAGE\s+\w+u\b|"
                    r"^\s*(ALTER\s+SYSTEM|CREATE\s+ROLE|ALTER\s+ROLE|DROP\s+DATABASE|CREATE\s+EXTENSION)",
                    re.IGNORECASE | re.MULTILINE)
OWNER = re.compile(r"^ALTER [^\n]* OWNER TO root;\n", re.MULTILINE)


def table_order(set_name: str) -> dict[str, list[str]]:
    """BIRD's DB -> table load order, read from its loader script."""
    script = (RAW / set_name / "init-databases_postgresql.sh").read_text(encoding="utf-8")
    return {db: tables.split() for db, tables in re.findall(r'\["(\w+_template)"\]="([^"]*)"', script)}


def unsafe_lines(text: str) -> list[str]:
    out = []
    in_copy = False
    for line in text.splitlines():
        if in_copy:  # COPY data rows are data, not commands
            if line == "\\.":
                in_copy = False
            continue
        if UNSAFE.search(line):
            out.append(line[:120])
        if re.match(r"^COPY .* FROM stdin;$", line):
            in_copy = True
    return out


def psql(dbname: str, text: str, user: str) -> tuple[int, str]:
    proc = subprocess.run(["docker", "exec", "-i", CONTAINER, "psql", "-X", "-q", "-U", user, "-d", dbname,
                           "-v", "ON_ERROR_STOP=0"], input=text.encode(), capture_output=True)
    errors = [l for l in proc.stderr.decode(errors="replace").splitlines() if "ERROR" in l]
    return len(errors), "\n".join(errors[:5])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--sets", nargs="*", default=["lite", "full"], choices=["lite", "full"])
    parser.add_argument("--reset", action="store_true")
    args = parser.parse_args()
    admin = research_admin_url()
    user = psycopg.conninfo.conninfo_to_dict(admin)["user"]
    report = json.loads(REPORT.read_text()) if REPORT.exists() else {}
    for set_name in args.sets:
        for template, tables in sorted(table_order(set_name).items()):
            name = template.removesuffix("_template")
            dbname = f"ig_bird_{set_name}_{name}"
            folder = RAW / set_name / "postgre_table_dumps" / template
            with psycopg.connect(admin, autocommit=True) as c:
                if args.reset:
                    c.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(dbname)))
                row = c.execute("SELECT shobj_description(oid, 'pg_database') FROM pg_database WHERE datname = %s",
                                (dbname,)).fetchone()
                if row and row[0] == DONE_COMMENT:
                    print(f"{dbname}: already imported")
                    continue
                if row:
                    c.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(dbname)))
                c.execute(sql.SQL("CREATE DATABASE {} ENCODING 'UTF8' TEMPLATE template0").format(sql.Identifier(dbname)))
            url = database_url(admin, dbname)
            with psycopg.connect(url, autocommit=True) as c:  # as BIRD's loader does
                c.execute("CREATE EXTENSION IF NOT EXISTS hstore")
                c.execute("CREATE EXTENSION IF NOT EXISTS citext")
                c.execute(sql.SQL("ALTER DATABASE {} SET default_text_search_config = 'pg_catalog.english'")
                          .format(sql.Identifier(dbname)))
            started = time.perf_counter()
            files: dict[str, dict] = {}
            whole = sorted(folder.glob("*_full.sql"))  # full set: one pg_dump of the whole database
            for table in ([p.stem for p in whole] if whole else tables):
                path = folder / f"{table}.sql"
                if not path.exists():
                    files[table] = {"missing": True}
                    continue
                text = path.read_text(encoding="utf-8", errors="replace")
                bad = unsafe_lines(text)
                if bad:
                    files[table] = {"refused": bad[:3]}
                    print(f"{dbname}.{table}: REFUSED ({bad[0]})")
                    continue
                n_errors, sample = psql(dbname, OWNER.sub("", text), user)
                files[table] = {"errors": n_errors, **({"error_sample": sample} if n_errors else {})}
            with psycopg.connect(url) as c:
                counts = {t: c.execute(sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier("public", t))).fetchone()[0]
                          for (t,) in c.execute("SELECT relname FROM pg_class c JOIN pg_namespace n ON n.oid = "
                                                "c.relnamespace WHERE n.nspname = 'public' AND relkind = 'r' ORDER BY 1")}
                fks = c.execute("SELECT count(*), count(*) FILTER (WHERE confdeltype = 'c') FROM pg_constraint "
                                "WHERE contype = 'f' AND connamespace = 'public'::regnamespace").fetchone()
                size = c.execute("SELECT pg_database_size(current_database())").fetchone()[0]
            with psycopg.connect(admin, autocommit=True) as c:
                c.execute(sql.SQL("COMMENT ON DATABASE {} IS {}").format(sql.Identifier(dbname), sql.Literal(DONE_COMMENT)))
            report[dbname] = {"set": set_name, "bird_database": name, "tables": counts, "rows_total": sum(counts.values()),
                              "foreign_keys": fks[0], "cascade_foreign_keys": fks[1], "database_bytes": size,
                              "files": files, "load_errors": sum(f.get("errors", 0) for f in files.values()),
                              "seconds": round(time.perf_counter() - started, 1)}
            print(f"{dbname}: {len(counts)} tables, {sum(counts.values())} rows, {fks[0]} FKs ({fks[1]} cascade), "
                  f"{report[dbname]['load_errors']} load errors, {size / 1e6:.1f} MB")
            REPORT.parent.mkdir(parents=True, exist_ok=True)
            REPORT.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
