"""Import the public IMDb non-commercial datasets (https://datasets.imdbws.com) into PostgreSQL.

Licence: IMDb publishes these files "for personal and non-commercial use"
(https://developer.imdb.com/non-commercial-datasets/).  They are used here
for non-commercial academic evaluation only; the files and the database are
never redistributed (the release ZIP excludes ``datasets/imdb/raw``).

Schema ``imdb`` (integer keys: ``tt0000001`` -> 1, ``nm0000001`` -> 1):

    title(id PK)                      title.basics
    person(id PK)                     name.basics
    title_aka(title_id FK, ordering)  title.akas
    principal(title_id FK, ordering, person_id FK)   title.principals
    title_director(title_id FK, person_id FK)        title.crew (directors, normalised)
    title_writer(title_id FK, person_id FK)          title.crew (writers, normalised)
    episode(id PK FK title, parent_id FK title)      title.episode
    rating(title_id PK FK)            title.ratings

Every foreign key is ``ON DELETE CASCADE`` ("cascade-experiment" mode, as for
the Stack Exchange import): deleting a title deletes its akas, credits,
ratings and episodes, and deleting a series deletes its episodes (a
two-level cascade).  Rows referencing a key that is missing from the parent
file (IMDb's files are published independently and contain such rows) are
removed before the constraint is added; their number is reported.
"""

from __future__ import annotations

import gzip
import logging
import time
from pathlib import Path
from typing import Any, Iterator

import psycopg

LOG = logging.getLogger("invariantguard.datasets.imdb")
FILES = ["title.basics", "name.basics", "title.akas", "title.principals", "title.crew", "title.episode",
         "title.ratings"]
BASE_URL = "https://datasets.imdbws.com/"

DDL = """
CREATE SCHEMA IF NOT EXISTS imdb;
CREATE TABLE IF NOT EXISTS imdb.title (id integer, title_type text, primary_title text, original_title text,
    is_adult boolean, start_year smallint, end_year smallint, runtime_minutes integer, genres text);
CREATE TABLE IF NOT EXISTS imdb.person (id integer, primary_name text, birth_year smallint, death_year smallint,
    primary_profession text, known_for_titles text);
CREATE TABLE IF NOT EXISTS imdb.title_aka (title_id integer, ordering integer, title text, region text,
    language text, types text, attributes text, is_original_title boolean);
CREATE TABLE IF NOT EXISTS imdb.principal (title_id integer, ordering integer, person_id integer, category text,
    job text, characters text);
CREATE TABLE IF NOT EXISTS imdb.title_director (title_id integer, person_id integer);
CREATE TABLE IF NOT EXISTS imdb.title_writer (title_id integer, person_id integer);
CREATE TABLE IF NOT EXISTS imdb.episode (id integer, parent_id integer, season_number integer,
    episode_number integer);
CREATE TABLE IF NOT EXISTS imdb.rating (title_id integer, average_rating numeric(3,1), num_votes integer);
CREATE TABLE IF NOT EXISTS imdb.import_state (file text PRIMARY KEY, rows bigint, seconds double precision);
"""

KEYS = [
    "ALTER TABLE imdb.title ADD PRIMARY KEY (id)",
    "ALTER TABLE imdb.person ADD PRIMARY KEY (id)",
    "ALTER TABLE imdb.title_aka ADD PRIMARY KEY (title_id, ordering)",
    "ALTER TABLE imdb.principal ADD PRIMARY KEY (title_id, ordering)",
    "ALTER TABLE imdb.title_director ADD PRIMARY KEY (title_id, person_id)",
    "ALTER TABLE imdb.title_writer ADD PRIMARY KEY (title_id, person_id)",
    "ALTER TABLE imdb.episode ADD PRIMARY KEY (id)",
    "ALTER TABLE imdb.rating ADD PRIMARY KEY (title_id)",
]
# (child table, child column, parent table) -- all ON DELETE CASCADE
FOREIGN_KEYS = [
    ("title_aka", "title_id", "title"), ("principal", "title_id", "title"), ("principal", "person_id", "person"),
    ("title_director", "title_id", "title"), ("title_director", "person_id", "person"),
    ("title_writer", "title_id", "title"), ("title_writer", "person_id", "person"),
    ("episode", "id", "title"), ("episode", "parent_id", "title"), ("rating", "title_id", "title"),
]
INDEXES = [
    "CREATE INDEX IF NOT EXISTS principal_person ON imdb.principal (person_id)",
    "CREATE INDEX IF NOT EXISTS title_director_person ON imdb.title_director (person_id)",
    "CREATE INDEX IF NOT EXISTS title_writer_person ON imdb.title_writer (person_id)",
    "CREATE INDEX IF NOT EXISTS episode_parent ON imdb.episode (parent_id)",
    "CREATE INDEX IF NOT EXISTS title_start_year ON imdb.title (start_year)",
]


def _key(value: str) -> str:
    return value if value == "\\N" else str(int(value[2:]))


def _bool(value: str) -> str:
    return {"0": "f", "1": "t"}.get(value, "\\N")


def _text(value: str) -> str:
    # IMDb fields are tab-separated and use \N for NULL, as COPY text format does;
    # any other backslash must be doubled so COPY does not read it as an escape.
    return value if value == "\\N" else value.replace("\\", "\\\\")


def _int_or_null(value: str) -> str:
    return value if value == "\\N" or value.lstrip("-").isdigit() else "\\N"


def _rows(path: Path) -> Iterator[list[str]]:
    with gzip.open(path, "rt", encoding="utf-8", newline="\n") as f:
        next(f)  # header
        for line in f:
            yield line.rstrip("\n").split("\t")


def _convert(name: str, fields: list[str]) -> list[tuple[str, list[str]]]:
    if name == "title.basics":
        t, ty, p, o, a, s, e, r, g = fields
        return [("title", [_key(t), _text(ty), _text(p), _text(o), _bool(a), _int_or_null(s), _int_or_null(e),
                           _int_or_null(r), _text(g)])]
    if name == "name.basics":
        n, p, b, d, prof, k = fields
        return [("person", [_key(n), _text(p), _int_or_null(b), _int_or_null(d), _text(prof), _text(k)])]
    if name == "title.akas":
        t, o, ti, reg, lang, ty, at, orig = fields
        return [("title_aka", [_key(t), o, _text(ti), _text(reg), _text(lang), _text(ty), _text(at), _bool(orig)])]
    if name == "title.principals":
        t, o, n, c, j, ch = fields
        return [("principal", [_key(t), o, _key(n), _text(c), _text(j), _text(ch)])]
    if name == "title.crew":
        t, d, w = fields
        out = []
        for table, value in (("title_director", d), ("title_writer", w)):
            if value != "\\N":
                for person in dict.fromkeys(value.split(",")):
                    out.append((table, [_key(t), _key(person)]))
        return out
    if name == "title.episode":
        t, p, s, e = fields
        return [("episode", [_key(t), _key(p), _int_or_null(s), _int_or_null(e)])]
    if name == "title.ratings":
        t, a, n = fields
        return [("rating", [_key(t), a, n])]
    raise ValueError(name)


def load_file(connection: psycopg.Connection, raw: Path, name: str, log=LOG.info) -> int:
    done = connection.execute("SELECT rows FROM imdb.import_state WHERE file = %s", (name,)).fetchone()
    if done:
        log(f"{name}: already loaded ({done[0]:,} rows)")
        return done[0]
    tables = {t for t, _ in _convert(name, _sample_fields(name))} | ({"title_director", "title_writer"}
                                                                       if name == "title.crew" else set())
    for table in tables:
        connection.execute(f"TRUNCATE imdb.{table}")
    started = time.perf_counter()
    rows = 0
    with connection.cursor() as cur:
        if len(tables) == 1:
            (table,) = tables
            with cur.copy(f"COPY imdb.{table} FROM STDIN") as copy:
                buf = []
                for fields in _rows(raw / f"{name}.tsv.gz"):
                    for _, values in _convert(name, fields):
                        buf.append("\t".join(values))
                        rows += 1
                    if len(buf) >= 50_000:
                        copy.write("\n".join(buf) + "\n")
                        buf.clear()
                        if rows % 5_000_000 < 50_000:
                            log(f"{name}: {rows:,} rows ({time.perf_counter() - started:.0f}s)")
                if buf:
                    copy.write("\n".join(buf) + "\n")
        else:  # title.crew -> two tables: stage in memory per chunk
            buffers: dict[str, list[str]] = {t: [] for t in tables}
            for fields in _rows(raw / f"{name}.tsv.gz"):
                for table, values in _convert(name, fields):
                    buffers[table].append("\t".join(values))
                    rows += 1
            for table, lines in buffers.items():
                with cur.copy(f"COPY imdb.{table} FROM STDIN") as copy:
                    for i in range(0, len(lines), 50_000):
                        copy.write("\n".join(lines[i:i + 50_000]) + "\n")
    seconds = time.perf_counter() - started
    connection.execute("INSERT INTO imdb.import_state VALUES (%s, %s, %s)", (name, rows, seconds))
    connection.commit()
    log(f"{name}: {rows:,} rows in {seconds:.0f}s")
    return rows


def _sample_fields(name: str) -> list[str]:
    widths = {"title.basics": 9, "name.basics": 6, "title.akas": 8, "title.principals": 6, "title.crew": 3,
              "title.episode": 4, "title.ratings": 3}
    fields = ["tt1"] * widths[name]
    if name == "title.crew":
        fields = ["tt1", "nm1", "\\N"]
    return fields


def finalize(connection: psycopg.Connection, log=LOG.info) -> dict[str, Any]:
    """Keys, orphan removal, cascade foreign keys, indexes, ANALYZE.  Idempotent."""
    report: dict[str, Any] = {"orphans_removed": {}}
    existing = {r[0] for r in connection.execute(
        "SELECT conname FROM pg_constraint WHERE connamespace = 'imdb'::regnamespace")}
    for statement in KEYS:
        table = statement.split()[2].split(".")[1]
        if f"{table}_pkey" not in existing:
            t0 = time.perf_counter()
            connection.execute(statement)
            connection.commit()
            log(f"{statement} ({time.perf_counter() - t0:.0f}s)")
    for child, column, parent in FOREIGN_KEYS:
        name = f"{child}_{column}_fkey"
        if name in existing:
            continue
        t0 = time.perf_counter()
        removed = connection.execute(
            f"DELETE FROM imdb.{child} c WHERE c.{column} IS NOT NULL AND NOT EXISTS "
            f"(SELECT 1 FROM imdb.{parent} p WHERE p.id = c.{column})").rowcount
        connection.execute(f"ALTER TABLE imdb.{child} ADD CONSTRAINT {name} FOREIGN KEY ({column}) "
                           f"REFERENCES imdb.{parent}(id) ON DELETE CASCADE")
        connection.commit()
        report["orphans_removed"][f"{child}.{column}"] = removed
        log(f"FK {child}.{column} -> {parent}: {removed:,} orphan rows removed ({time.perf_counter() - t0:.0f}s)")
    for statement in INDEXES:
        connection.execute(statement)
        connection.commit()
    connection.execute("ANALYZE")
    connection.commit()
    report["tables"] = {r[0]: {"rows": r[1], "bytes": r[2]} for r in connection.execute(
        "SELECT c.relname, 0, pg_total_relation_size(c.oid) "
        "FROM pg_class c WHERE c.relnamespace = 'imdb'::regnamespace AND c.relkind = 'r' "
        "AND c.relname <> 'import_state'")}
    for table in report["tables"]:
        report["tables"][table]["rows"] = connection.execute(f"SELECT count(*) FROM imdb.{table}").fetchone()[0]
    report["database_bytes"] = connection.execute("SELECT pg_database_size(current_database())").fetchone()[0]
    return report


def import_imdb(url: str, raw: Path, log=LOG.info) -> dict[str, Any]:
    with psycopg.connect(url) as connection:
        connection.execute(DDL)
        connection.commit()
        loaded = {name: load_file(connection, raw, name, log) for name in FILES}
        report = finalize(connection, log)
    report["input_rows"] = loaded
    return report
