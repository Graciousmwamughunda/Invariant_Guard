"""Registry of the real, public datasets used by the PVLDB evaluation suite (no synthetic data).

Each entry names the PostgreSQL database built by the corresponding import
script, its schemas and tables, and the template-statement generator.  The
LLM workload (E9) uses the same databases with natural-language tasks.

    se-dba        dba.stackexchange.com      (CC BY-SA 4.0, archive.org dump)
    se-unix       unix.stackexchange.com     (CC BY-SA 4.0)
    se-superuser  superuser.com              (CC BY-SA 4.0)
    se-askubuntu  askubuntu.com              (CC BY-SA 4.0)
    imdb          IMDb non-commercial datasets (personal / non-commercial use only)
    bird-<set>-<db>  the 40 PostgreSQL databases of BIRD-Interact (lite: 18, full: 22; CC BY-SA 4.0),
                     used only by the LLM workload (their tasks), registered once imported
                     (scripts/import_bird_interact.py writes results/datasets/bird_interact_import.json)
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import psycopg

from invariantguard.experiments.research.workloads import (
    IMDB_TABLES, SE_TABLES, Statement, database_url, imdb_statements, stackexchange_statements,
)


@dataclass(frozen=True)
class RealDataset:
    name: str
    database: str
    schemas: list[str]
    tables: list[str]
    probe: str  # a table that must exist
    statements: Callable[[str, int, int], list[Statement]]
    licence: str
    import_command: str


SE_LICENCE = "CC BY-SA 4.0 (Stack Exchange data dump, archive.org)"
DATASETS: dict[str, RealDataset] = {
    "se-dba": RealDataset("se-dba", "ig_se_dba", ["se"], SE_TABLES, "se.posts", stackexchange_statements,
                          SE_LICENCE, "python scripts/import_stackexchange.py --site dba.stackexchange.com"),
    "se-unix": RealDataset("se-unix", "ig_se_unix", ["se"], SE_TABLES, "se.posts", stackexchange_statements,
                           SE_LICENCE, "python scripts/import_stackexchange.py --site unix.stackexchange.com"),
    "se-superuser": RealDataset("se-superuser", "ig_se_superuser", ["se"], SE_TABLES, "se.posts",
                                stackexchange_statements, SE_LICENCE,
                                "python scripts/import_stackexchange.py --site superuser.com"),
    "se-askubuntu": RealDataset("se-askubuntu", "ig_se_askubuntu", ["se"], SE_TABLES, "se.posts",
                                stackexchange_statements, SE_LICENCE,
                                "python scripts/import_stackexchange.py --site askubuntu.com"),
    "imdb": RealDataset("imdb", "ig_imdb", ["imdb"], IMDB_TABLES, "imdb.title", imdb_statements,
                        "IMDb non-commercial datasets: personal and non-commercial use only",
                        "python scripts/import_imdb.py"),
}
#: LLM-workload (E9) names; "stackexchange" is the historical name of se-dba's task list.
LLM_WORKLOADS = {"stackexchange": "se-dba", "se-unix": "se-unix", "se-superuser": "se-superuser",
                 "se-askubuntu": "se-askubuntu", "imdb": "imdb"}

BIRD_REPORT = Path(__file__).resolve().parents[4] / "results/datasets/bird_interact_import.json"
BIRD_LICENCE = "CC BY-SA 4.0 (BIRD-Interact, birdsql on Hugging Face; databases from its Docker images)"
BIRD_DONE = "bird-interact import complete"


def _no_template_statements(url: str, seed: int, count: int) -> list[Statement]:
    raise ValueError("BIRD-Interact databases are used with their own tasks only (LLM workload)")


def quote_table(table: str) -> str:
    """``schema.table`` as a quoted SQL identifier (BIRD uses mixed-case names)."""
    return ".".join('"' + part.replace('"', '""') + '"' for part in table.split(".", 1))


def _bird_datasets() -> dict[str, RealDataset]:
    if not BIRD_REPORT.exists():
        return {}
    out = {}
    for dbname, info in json.loads(BIRD_REPORT.read_text(encoding="utf-8")).items():
        name = f"bird-{info['set']}-{info['bird_database']}"
        tables = [f"public.{t}" for t in sorted(info["tables"])]
        out[name] = RealDataset(name, dbname, ["public"], tables, tables[0], _no_template_statements,
                                BIRD_LICENCE, "python scripts/import_bird_interact.py")
    return out


BIRD_DATASETS = _bird_datasets()
DATASETS.update(BIRD_DATASETS)
LLM_WORKLOADS.update({name: name for name in BIRD_DATASETS})


def available(admin_url: str, name: str) -> str | None:
    """URL of the dataset's database if it exists and is fully imported, else None."""
    ds = DATASETS[name]
    with psycopg.connect(admin_url, autocommit=True) as c:
        if not c.execute("SELECT 1 FROM pg_database WHERE datname = %s", (ds.database,)).fetchone():
            return None
    url = database_url(admin_url, ds.database)
    if name in BIRD_DATASETS:
        with psycopg.connect(admin_url, autocommit=True) as c:
            row = c.execute("SELECT shobj_description(oid, 'pg_database') FROM pg_database WHERE datname = %s",
                            (ds.database,)).fetchone()
        return url if row and row[0] == BIRD_DONE else None
    with psycopg.connect(url) as c:
        if c.execute("SELECT to_regclass(%s)", (ds.probe,)).fetchone()[0] is None:
            return None
        if name == "imdb":  # import finished = cascade FKs present
            n = c.execute("SELECT count(*) FROM pg_constraint WHERE contype = 'f' "
                          "AND connamespace = 'imdb'::regnamespace").fetchone()[0]
            return url if n >= 10 else None
        n = c.execute("SELECT count(*) FROM pg_constraint WHERE contype = 'f' "
                      "AND connamespace = 'se'::regnamespace").fetchone()[0]
        return url if n > 0 else None


def size_info(url: str, tables: list[str]) -> dict[str, Any]:
    with psycopg.connect(url) as c:
        out = {"database_bytes": c.execute("SELECT pg_database_size(current_database())").fetchone()[0],
               "tables": {}}
        for t in tables:
            if c.execute("SELECT to_regclass(%s)", (quote_table(t),)).fetchone()[0] is None:
                continue
            rows = c.execute(f"SELECT count(*) FROM {quote_table(t)}").fetchone()[0]
            out["tables"][t] = rows
        out["rows_total"] = sum(out["tables"].values())
        out["foreign_keys"] = c.execute(
            "SELECT count(*) FROM pg_constraint WHERE contype = 'f' AND connamespace::regnamespace::text "
            "= ANY(%s)", ([t.split('.')[0] for t in tables],)).fetchone()[0]
    return out
