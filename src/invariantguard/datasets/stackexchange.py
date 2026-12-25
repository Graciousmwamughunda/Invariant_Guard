"""Restartable importer for the official Stack Exchange data dump.

Pipeline (each step is checkpointed and idempotent):

1. **extract** – one ``<Table>.xml`` at a time from the verified ``.7z``
   (``7z`` binary if present, else ``py7zr``); free disk space is checked
   against the uncompressed size first;
2. **load** – the XML is parsed as a stream with ``defusedxml`` (DTDs,
   entity expansion and external references are forbidden) and written with
   ``COPY`` in chunks.  Each chunk commits together with its progress row in
   ``se_meta.import_progress``, so a crash never duplicates or loses rows and
   a re-run resumes after the last committed chunk;
3. **reject, don't drop** – a row whose value cannot be converted to the
   column type is written verbatim to ``se_meta.rejected_rows`` and counted;
   attributes not in the documented schema are preserved in the ``extra``
   jsonb column and counted per attribute;
4. **keys and indexes** – primary keys and foreign-key-column indexes are
   built after the load;
5. **foreign keys only where the data justifies them** – for every documented
   reference the number of orphaned values is computed exactly (anti-join)
   and stored in ``se_meta.orphans`` with a sample.  ``--fk-mode validated``
   creates a constraint only when there are zero orphans.
   ``--fk-mode cascade-experiment`` additionally builds the *experiment
   variant*: ``ON DELETE CASCADE / SET NULL`` actions (documented in
   ``datasets/stackexchange/SCHEMA_MAPPING.md``); references with orphans are
   created ``NOT VALID`` so no source row is ever deleted to make the schema
   look cleaner;
6. **report** – exact ``count(*)`` per table, rejected/orphan counts,
   durations, on-disk sizes.
"""

from __future__ import annotations

import json
import logging
import re
import shutil
import subprocess
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator

import psycopg
from psycopg import sql

from invariantguard.datasets.common import ImportState, require_free_space, timed

LOG = logging.getLogger("invariantguard.datasets.stackexchange")

SCHEMA = "se"
META = "se_meta"


@dataclass(frozen=True, slots=True)
class Column:
    attr: str
    name: str
    pg_type: str
    required: bool = False


def _c(attr: str, pg_type: str, required: bool = False) -> Column:
    name = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", attr).lower()
    return Column(attr, name, pg_type, required)


# Documented dump attributes (Stack Exchange Data Dump README / SEDE schema).
TABLES: dict[str, tuple[Column, ...]] = {
    "users": (
        _c("Id", "integer", True), _c("Reputation", "integer"), _c("CreationDate", "timestamp"),
        _c("DisplayName", "text"), _c("LastAccessDate", "timestamp"), _c("WebsiteUrl", "text"),
        _c("Location", "text"), _c("AboutMe", "text"), _c("Views", "integer"), _c("UpVotes", "integer"),
        _c("DownVotes", "integer"), _c("ProfileImageUrl", "text"), _c("EmailHash", "text"),
        _c("AccountId", "integer"),
    ),
    "posts": (
        _c("Id", "integer", True), _c("PostTypeId", "smallint"), _c("AcceptedAnswerId", "integer"),
        _c("ParentId", "integer"), _c("CreationDate", "timestamp"), _c("DeletionDate", "timestamp"),
        _c("Score", "integer"), _c("ViewCount", "integer"), _c("Body", "text"), _c("OwnerUserId", "integer"),
        _c("OwnerDisplayName", "text"), _c("LastEditorUserId", "integer"), _c("LastEditorDisplayName", "text"),
        _c("LastEditDate", "timestamp"), _c("LastActivityDate", "timestamp"), _c("Title", "text"),
        _c("Tags", "text"), _c("AnswerCount", "integer"), _c("CommentCount", "integer"),
        _c("FavoriteCount", "integer"), _c("ClosedDate", "timestamp"), _c("CommunityOwnedDate", "timestamp"),
        _c("ContentLicense", "text"),
    ),
    "comments": (
        _c("Id", "integer", True), _c("PostId", "integer"), _c("Score", "integer"), _c("Text", "text"),
        _c("CreationDate", "timestamp"), _c("UserDisplayName", "text"), _c("UserId", "integer"),
        _c("ContentLicense", "text"),
    ),
    "votes": (
        _c("Id", "integer", True), _c("PostId", "integer"), _c("VoteTypeId", "smallint"),
        _c("UserId", "integer"), _c("CreationDate", "timestamp"), _c("BountyAmount", "integer"),
    ),
    "badges": (
        _c("Id", "integer", True), _c("UserId", "integer"), _c("Name", "text"), _c("Date", "timestamp"),
        _c("Class", "smallint"), _c("TagBased", "boolean"),
    ),
    "postlinks": (
        _c("Id", "integer", True), _c("CreationDate", "timestamp"), _c("PostId", "integer"),
        _c("RelatedPostId", "integer"), _c("LinkTypeId", "smallint"),
    ),
    "posthistory": (
        _c("Id", "integer", True), _c("PostHistoryTypeId", "smallint"), _c("PostId", "integer"),
        _c("RevisionGUID", "text"), _c("CreationDate", "timestamp"), _c("UserId", "integer"),
        _c("UserDisplayName", "text"), _c("Comment", "text"), _c("Text", "text"),
        _c("ContentLicense", "text"),
    ),
    "tags": (
        _c("Id", "integer", True), _c("TagName", "text"), _c("Count", "integer"),
        _c("ExcerptPostId", "integer"), _c("WikiPostId", "integer"), _c("IsModeratorOnly", "boolean"),
        _c("IsRequired", "boolean"),
    ),
}
XML_FILES = {
    "users": "Users.xml", "posts": "Posts.xml", "comments": "Comments.xml", "votes": "Votes.xml",
    "badges": "Badges.xml", "postlinks": "PostLinks.xml", "posthistory": "PostHistory.xml", "tags": "Tags.xml",
}
LOAD_ORDER = ("users", "posts", "comments", "votes", "badges", "postlinks", "tags", "posthistory")


@dataclass(frozen=True, slots=True)
class Reference:
    """A documented reference; ``experiment_action`` is used only for the cascade variant."""

    child: str
    column: str
    parent: str
    experiment_action: str  # CASCADE | SET NULL | NO ACTION


REFERENCES: tuple[Reference, ...] = (
    Reference("posts", "parent_id", "posts", "CASCADE"),
    Reference("posts", "accepted_answer_id", "posts", "SET NULL"),
    Reference("posts", "owner_user_id", "users", "SET NULL"),
    Reference("posts", "last_editor_user_id", "users", "SET NULL"),
    Reference("comments", "post_id", "posts", "CASCADE"),
    Reference("comments", "user_id", "users", "SET NULL"),
    Reference("votes", "post_id", "posts", "CASCADE"),
    Reference("votes", "user_id", "users", "SET NULL"),
    Reference("badges", "user_id", "users", "CASCADE"),
    Reference("postlinks", "post_id", "posts", "CASCADE"),
    Reference("postlinks", "related_post_id", "posts", "CASCADE"),
    Reference("posthistory", "post_id", "posts", "CASCADE"),
    Reference("posthistory", "user_id", "users", "SET NULL"),
    Reference("tags", "excerpt_post_id", "posts", "SET NULL"),
    Reference("tags", "wiki_post_id", "posts", "SET NULL"),
)


# ----------------------------------------------------------------------------- values

class ConversionError(ValueError):
    pass


def _int(value: str) -> int:
    try:
        return int(value)
    except ValueError as exc:
        raise ConversionError(f"not an integer: {value[:40]!r}") from exc


def _bool(value: str) -> bool:
    lowered = value.strip().lower()
    if lowered in ("true", "1"):
        return True
    if lowered in ("false", "0"):
        return False
    raise ConversionError(f"not a boolean: {value[:40]!r}")


_TS = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,6})?$")


def _timestamp(value: str) -> str:
    if not _TS.match(value):
        raise ConversionError(f"not an ISO timestamp: {value[:40]!r}")
    return value


CONVERTERS: dict[str, Callable[[str], Any]] = {
    "integer": _int, "smallint": _int, "boolean": _bool, "timestamp": _timestamp, "text": lambda v: v,
}


def convert_row(table: str, attrs: dict[str, str]) -> tuple[list[Any], dict[str, str]]:
    """Return (values, extra-attributes).  Raises ConversionError for bad rows."""
    columns = TABLES[table]
    values: list[Any] = []
    for column in columns:
        raw = attrs.get(column.attr)
        if raw is None:
            if column.required:
                raise ConversionError(f"missing required attribute {column.attr}")
            values.append(None)
            continue
        values.append(CONVERTERS[column.pg_type](raw))
    known = {c.attr for c in columns}
    extra = {k: v for k, v in attrs.items() if k not in known}
    return values, extra


# ----------------------------------------------------------------------------- XML

def iter_rows(path: Path) -> Iterator[dict[str, str]]:
    """Stream ``<row .../>`` elements with DTD/entities forbidden."""
    from defusedxml.ElementTree import iterparse  # imported lazily: optional at import time

    context = iterparse(str(path), events=("start", "end"), forbid_dtd=True, forbid_entities=True,
                        forbid_external=True)
    root = None
    for event, element in context:
        if event == "start" and root is None:
            root = element
            continue
        if event == "end" and element.tag == "row":
            yield dict(element.attrib)
            element.clear()
            if root is not None:
                root.clear()


# ----------------------------------------------------------------------------- archive

def archive_members(archive: Path) -> dict[str, int]:
    """Member name -> uncompressed size."""
    import py7zr

    with py7zr.SevenZipFile(archive, mode="r") as handle:
        return {entry.filename: int(entry.uncompressed) for entry in handle.list() if not entry.is_directory}


def extract_member(archive: Path, member: str, workdir: Path, expected_size: int) -> Path:
    target = workdir / member
    if target.exists() and target.stat().st_size == expected_size:
        LOG.info("%s already extracted", member)
        return target
    require_free_space(workdir, int(expected_size * 1.1), f"extract {member}")
    target.unlink(missing_ok=True)
    seven = shutil.which("7z") or shutil.which("7za") or shutil.which("7zz")
    started = time.perf_counter()
    if seven:
        subprocess.run([seven, "e", "-y", f"-o{workdir}", str(archive), member], check=True,
                       stdout=subprocess.DEVNULL)
    else:
        import py7zr

        with py7zr.SevenZipFile(archive, mode="r") as handle:
            handle.extract(path=workdir, targets=[member])
    if not target.exists() or target.stat().st_size != expected_size:
        raise RuntimeError(f"extraction of {member} incomplete")
    LOG.info("extracted %s (%.1f MB) in %.1fs", member, expected_size / 1e6, time.perf_counter() - started)
    return target


def find_archive_for(raw: Path, site: str, table: str) -> tuple[Path, str] | None:
    xml = XML_FILES[table]
    split = raw / f"{site}-{xml[:-4]}.7z"
    if split.exists():
        return split, xml
    whole = raw / f"{site}.7z"
    if whole.exists():
        return whole, xml
    return None


# ----------------------------------------------------------------------------- database

def ensure_database(admin_url: str, url: str) -> None:
    name = psycopg.conninfo.conninfo_to_dict(url)["dbname"]
    with psycopg.connect(admin_url, autocommit=True) as connection:
        exists = connection.execute("SELECT 1 FROM pg_database WHERE datname = %s", (name,)).fetchone()
        if not exists:
            connection.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
            LOG.info("created database %s", name)


def create_schema(connection: psycopg.Connection) -> None:
    connection.execute(f"CREATE SCHEMA IF NOT EXISTS {SCHEMA}")
    connection.execute(f"CREATE SCHEMA IF NOT EXISTS {META}")
    connection.execute(
        f"""CREATE TABLE IF NOT EXISTS {META}.import_progress(
               tbl text PRIMARY KEY, rows_processed bigint NOT NULL, rows_loaded bigint NOT NULL,
               rows_rejected bigint NOT NULL, finished boolean NOT NULL DEFAULT false,
               unknown_attributes jsonb NOT NULL DEFAULT '{{}}', updated_at timestamptz DEFAULT now())"""
    )
    connection.execute(
        f"""CREATE TABLE IF NOT EXISTS {META}.rejected_rows(
               tbl text NOT NULL, row_number bigint NOT NULL, reason text NOT NULL, raw jsonb NOT NULL,
               PRIMARY KEY (tbl, row_number))"""
    )
    connection.execute(
        f"""CREATE TABLE IF NOT EXISTS {META}.orphans(
               child text, child_column text, parent text, orphan_rows bigint, distinct_orphan_values bigint,
               sample jsonb, constraint_created text, PRIMARY KEY (child, child_column))"""
    )
    for table, columns in TABLES.items():
        body = ", ".join(f"{c.name} {c.pg_type}" + (" NOT NULL" if c.required else "") for c in columns)
        connection.execute(f"CREATE TABLE IF NOT EXISTS {SCHEMA}.{table} ({body}, extra jsonb)")
    connection.commit()


def load_table(
    connection: psycopg.Connection,
    table: str,
    rows: Iterable[dict[str, str]],
    *,
    chunk_rows: int = 200_000,
    limit_rows: int | None = None,
) -> dict[str, Any]:
    """COPY rows into ``se.<table>`` in checkpointed chunks (resumable)."""
    progress = connection.execute(
        f"SELECT rows_processed, rows_loaded, rows_rejected, finished, unknown_attributes "
        f"FROM {META}.import_progress WHERE tbl = %s", (table,)
    ).fetchone()
    connection.commit()
    if progress and progress[3]:
        LOG.info("%s already loaded (%s rows)", table, progress[1])
        return {"rows_loaded": progress[1], "rows_rejected": progress[2], "resumed": True, "skipped": True}
    processed, loaded, rejected = (progress[0], progress[1], progress[2]) if progress else (0, 0, 0)
    unknown: Counter[str] = Counter(progress[4] if progress else {})
    skip = processed
    columns = [c.name for c in TABLES[table]] + ["extra"]
    copy_sql = sql.SQL("COPY {}.{} ({}) FROM STDIN").format(
        sql.Identifier(SCHEMA), sql.Identifier(table), sql.SQL(", ").join(map(sql.Identifier, columns))
    )
    iterator = iter(rows)
    for _ in range(skip):
        next(iterator, None)
    if skip:
        LOG.info("%s: resuming after %s committed rows", table, skip)
    exhausted = False
    while not exhausted:
        batch_rejects: list[tuple[str, int, str, str]] = []
        batch_loaded = 0
        batch_processed = 0
        with connection.cursor() as cursor:
            with cursor.copy(copy_sql) as copy:
                while batch_processed < chunk_rows:
                    if limit_rows is not None and processed + batch_processed >= limit_rows:
                        exhausted = True
                        break
                    attrs = next(iterator, None)
                    if attrs is None:
                        exhausted = True
                        break
                    batch_processed += 1
                    try:
                        values, extra = convert_row(table, attrs)
                    except ConversionError as exc:
                        batch_rejects.append((table, processed + batch_processed, str(exc), json.dumps(attrs)))
                        continue
                    for key in extra:
                        unknown[key] += 1
                    copy.write_row([*values, json.dumps(extra) if extra else None])
                    batch_loaded += 1
            if batch_rejects:
                cursor.executemany(
                    f"INSERT INTO {META}.rejected_rows VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING",
                    batch_rejects,
                )
            processed += batch_processed
            loaded += batch_loaded
            rejected += len(batch_rejects)
            cursor.execute(
                f"""INSERT INTO {META}.import_progress
                       (tbl, rows_processed, rows_loaded, rows_rejected, finished, unknown_attributes)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    ON CONFLICT (tbl) DO UPDATE SET rows_processed = EXCLUDED.rows_processed,
                       rows_loaded = EXCLUDED.rows_loaded, rows_rejected = EXCLUDED.rows_rejected,
                       finished = EXCLUDED.finished, unknown_attributes = EXCLUDED.unknown_attributes,
                       updated_at = now()""",
                (table, processed, loaded, rejected, exhausted, json.dumps(dict(unknown))),
            )
        connection.commit()  # chunk and its checkpoint commit atomically
        LOG.info("%s: %s rows committed (%s rejected)", table, loaded, rejected)
    return {"rows_loaded": loaded, "rows_rejected": rejected, "rows_processed": processed,
            "unknown_attributes": dict(unknown), "resumed": skip > 0, "partial": limit_rows is not None}


def build_keys(connection: psycopg.Connection, table: str) -> None:
    exists = connection.execute(
        "SELECT 1 FROM pg_constraint WHERE conname = %s", (f"{table}_pkey",)
    ).fetchone()
    if not exists:
        connection.execute(f"ALTER TABLE {SCHEMA}.{table} ADD CONSTRAINT {table}_pkey PRIMARY KEY (id)")
    for reference in REFERENCES:
        if reference.child == table:
            connection.execute(
                f"CREATE INDEX IF NOT EXISTS {table}_{reference.column}_idx "
                f"ON {SCHEMA}.{table} ({reference.column})"
            )
    connection.commit()


def analyse_references(
    connection: psycopg.Connection, fk_mode: str, present: set[str]
) -> list[dict[str, Any]]:
    """Count orphans exactly; create constraints according to ``fk_mode``."""
    report = []
    for reference in REFERENCES:
        if reference.child not in present or reference.parent not in present:
            continue
        child, column, parent = reference.child, reference.column, reference.parent
        orphan_rows, distinct = connection.execute(
            f"""SELECT count(*), count(DISTINCT c.{column}) FROM {SCHEMA}.{child} c
                WHERE c.{column} IS NOT NULL
                  AND NOT EXISTS (SELECT 1 FROM {SCHEMA}.{parent} p WHERE p.id = c.{column})"""
        ).fetchone()
        sample = [r[0] for r in connection.execute(
            f"""SELECT DISTINCT c.{column} FROM {SCHEMA}.{child} c WHERE c.{column} IS NOT NULL
                AND NOT EXISTS (SELECT 1 FROM {SCHEMA}.{parent} p WHERE p.id = c.{column}) LIMIT 10"""
        ).fetchall()] if orphan_rows else []
        name = f"{child}_{column}_fkey"
        connection.execute(f"ALTER TABLE {SCHEMA}.{child} DROP CONSTRAINT IF EXISTS {name}")
        created = "none"
        if fk_mode == "validated" and orphan_rows == 0:
            connection.execute(
                f"ALTER TABLE {SCHEMA}.{child} ADD CONSTRAINT {name} FOREIGN KEY ({column}) "
                f"REFERENCES {SCHEMA}.{parent}(id)"
            )
            created = "validated NO ACTION"
        elif fk_mode == "cascade-experiment":
            not_valid = " NOT VALID" if orphan_rows else ""
            connection.execute(
                f"ALTER TABLE {SCHEMA}.{child} ADD CONSTRAINT {name} FOREIGN KEY ({column}) "
                f"REFERENCES {SCHEMA}.{parent}(id) ON DELETE {reference.experiment_action}{not_valid}"
            )
            created = f"experiment ON DELETE {reference.experiment_action}" + (" NOT VALID" if orphan_rows else "")
        connection.execute(
            f"""INSERT INTO {META}.orphans VALUES (%s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (child, child_column) DO UPDATE SET orphan_rows = EXCLUDED.orphan_rows,
                  distinct_orphan_values = EXCLUDED.distinct_orphan_values, sample = EXCLUDED.sample,
                  constraint_created = EXCLUDED.constraint_created""",
            (child, column, parent, orphan_rows, distinct, json.dumps(sample), created),
        )
        connection.commit()
        report.append({"child": child, "column": column, "parent": parent, "orphan_rows": orphan_rows,
                       "distinct_orphan_values": distinct, "sample": sample, "constraint": created})
    return report


def import_site(
    *,
    site: str,
    raw: Path,
    workdir: Path,
    url: str,
    admin_url: str,
    tables: Iterable[str] = LOAD_ORDER,
    fk_mode: str = "cascade-experiment",
    limit_rows: int | None = None,
    chunk_rows: int = 200_000,
    keep_xml: bool = False,
    state_path: Path | None = None,
) -> dict[str, Any]:
    started = time.perf_counter()
    state = ImportState.load(state_path or workdir / f"{site}.state.json")
    report: dict[str, Any] = {"site": site, "fk_mode": fk_mode, "limit_rows": limit_rows, "tables": {}}
    ensure_database(admin_url, url)
    present: set[str] = set()
    with psycopg.connect(url) as connection:
        create_schema(connection)
        for table in tables:
            located = find_archive_for(raw, site, table)
            if located is None:
                LOG.warning("no archive for %s/%s; skipped", site, table)
                report["tables"][table] = {"status": "archive missing"}
                continue
            archive, member = located
            entry: dict[str, Any] = {"archive": archive.name, "member": member}
            members = archive_members(archive)
            if member not in members:
                entry["status"] = "member missing from archive"
                report["tables"][table] = entry
                continue
            entry["xml_bytes"] = members[member]
            done = connection.execute(
                f"SELECT finished FROM {META}.import_progress WHERE tbl = %s", (table,)
            ).fetchone()
            connection.commit()
            if not (done and done[0]):
                require_free_space(workdir, int(members[member] * 2.2), f"load {table}")
                with timed(entry, "extract_seconds"):
                    xml_path = extract_member(archive, member, workdir, members[member])
                with timed(entry, "load_seconds"):
                    entry.update(load_table(connection, table, iter_rows(xml_path),
                                            chunk_rows=chunk_rows, limit_rows=limit_rows))
                if not keep_xml:
                    xml_path.unlink(missing_ok=True)
            else:
                entry["status"] = "previously loaded"
            with timed(entry, "index_seconds"):
                build_keys(connection, table)
            present.add(table)
            state.section("tables")[table] = {"loaded": True}
            state.save()
            report["tables"][table] = entry
        with timed(report, "reference_seconds"):
            report["references"] = analyse_references(connection, fk_mode, present)
        connection.execute("ANALYZE")
        connection.commit()
        for table in present:
            count, size = connection.execute(
                f"SELECT count(*), pg_total_relation_size('{SCHEMA}.{table}') FROM {SCHEMA}.{table}"
            ).fetchone()
            report["tables"][table].update({"exact_row_count": count, "total_relation_bytes": size})
            progress = connection.execute(
                f"SELECT rows_loaded, rows_rejected, unknown_attributes, finished "
                f"FROM {META}.import_progress WHERE tbl = %s", (table,)
            ).fetchone()
            report["tables"][table].update({"rows_loaded_total": progress[0], "rows_rejected_total": progress[1],
                                            "unknown_attributes_total": progress[2], "finished": progress[3]})
            if count != progress[0]:
                raise RuntimeError(f"{table}: count(*) {count} != rows loaded {progress[0]}")
        report["database_bytes"] = connection.execute("SELECT pg_database_size(current_database())").fetchone()[0]
    report["total_seconds"] = round(time.perf_counter() - started, 3)
    return report
