"""Transactional per-table write watermarks.

The original runner passed ``watermark_reader=lambda t: snapshot.write_watermarks.get(t)``,
i.e. it compared the certificate snapshot with itself, so a stale certificate
could never be detected.  This module provides a real, transactional watermark:

* ``install_watermarks`` creates ``invariantguard_meta.table_watermarks`` and a
  ``BEFORE INSERT OR UPDATE OR DELETE OR TRUNCATE ... FOR EACH STATEMENT``
  trigger on every ordinary table.  The trigger increments the table's version
  *before* the statement touches any row and holds the version row lock until
  the writer commits or aborts.  Foreign-key cascade actions run as SPI
  statements on the child tables, so they bump the child's watermark as well
  (verified by ``tests/research/test_watermarks_pg.py``).
* ``read_watermarks`` reads versions inside the caller's transaction.
* ``lock_watermarks`` takes ``FOR UPDATE`` locks on the version rows in a
  canonical order.  While held, no other transaction can start a write on those
  tables, which closes the time-of-check/time-of-use gap between certificate
  validation and commit (see ``WatermarkLockedExecutor``).
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from invariantguard.ir.metadata import canonical_table

META_SCHEMA = "invariantguard_meta"
TRIGGER_PREFIX = "ig_watermark_"
FUNCTION_NAME = f"{META_SCHEMA}.bump_watermark"

_INSTALL_SQL = f"""
CREATE SCHEMA IF NOT EXISTS {META_SCHEMA};
CREATE TABLE IF NOT EXISTS {META_SCHEMA}.table_watermarks (
    relname  text PRIMARY KEY,
    version  bigint NOT NULL DEFAULT 0
);
CREATE OR REPLACE FUNCTION {FUNCTION_NAME}() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    INSERT INTO {META_SCHEMA}.table_watermarks AS w (relname, version)
    VALUES (TG_TABLE_SCHEMA || '.' || TG_TABLE_NAME, 1)
    ON CONFLICT (relname) DO UPDATE SET version = w.version + 1;
    RETURN NULL;
END;
$$;
"""


def _quote_ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _quoted(table: str) -> str:
    return ".".join(_quote_ident(part) for part in canonical_table(table).split("."))


def user_tables(connection: Any) -> list[str]:
    rows = connection.execute(
        """
        SELECT n.nspname || '.' || c.relname
        FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE c.relkind IN ('r', 'p')
          AND n.nspname NOT IN ('pg_catalog', 'information_schema', %s)
          AND n.nspname NOT LIKE 'pg_toast%%'
        ORDER BY 1
        """,
        (META_SCHEMA,),
    ).fetchall()
    return [str(row[0]) for row in rows]


def install_watermarks(connection: Any, tables: Iterable[str] | None = None) -> list[str]:
    """Install watermark triggers; idempotent.  Returns the tables covered."""
    connection.execute(_INSTALL_SQL)
    covered: list[str] = []
    for table in tables if tables is not None else user_tables(connection):
        canonical = canonical_table(table)
        trigger = TRIGGER_PREFIX + canonical.split(".")[-1][:40]
        exists = connection.execute(
            "SELECT 1 FROM pg_trigger WHERE tgrelid = %s::regclass AND tgname = %s",
            (_quoted(canonical), trigger),
        ).fetchone()
        if not exists:
            connection.execute(
                f"CREATE TRIGGER {_quote_ident(trigger)} BEFORE INSERT OR UPDATE OR DELETE OR TRUNCATE "
                f"ON {_quoted(canonical)} FOR EACH STATEMENT EXECUTE FUNCTION {FUNCTION_NAME}()"
            )
        connection.execute(
            f"INSERT INTO {META_SCHEMA}.table_watermarks (relname, version) VALUES (%s, 0) "
            "ON CONFLICT (relname) DO NOTHING",
            (canonical,),
        )
        covered.append(canonical)
    return covered


def watermarks_installed(connection: Any) -> bool:
    row = connection.execute(
        "SELECT to_regclass(%s) IS NOT NULL", (f"{META_SCHEMA}.table_watermarks",)
    ).fetchone()
    return bool(row and row[0])


#: A version is only reported for a table whose watermark trigger exists, calls the bump
#: function and is enabled for ordinary sessions (``tgenabled`` 'O' = origin/local, 'A' = always).
#: A trigger that was dropped, ``DISABLE``d or set to ``ENABLE REPLICA`` no longer records
#: writes, so the table has no version and every certificate on it fails closed (PO-W1).
_ARMED = f"""
    EXISTS (SELECT 1 FROM pg_trigger t
            WHERE t.tgrelid = to_regclass(quote_ident(split_part(w.relname, '.', 1)) || '.'
                                          || quote_ident(split_part(w.relname, '.', 2)))
              AND t.tgname LIKE '{TRIGGER_PREFIX}%%'
              AND t.tgfoid = '{FUNCTION_NAME}'::regproc
              AND t.tgenabled IN ('O', 'A'))
"""


def read_watermarks(connection: Any, tables: Iterable[str] | None = None) -> dict[str, int]:
    """Current versions of tables whose watermark trigger is armed (see ``_ARMED``)."""
    if not watermarks_installed(connection):
        return {}
    if tables is None:
        rows = connection.execute(
            f"SELECT relname, version FROM {META_SCHEMA}.table_watermarks w WHERE {_ARMED}"
        ).fetchall()
    else:
        names = sorted({canonical_table(t) for t in tables})
        rows = connection.execute(
            f"SELECT relname, version FROM {META_SCHEMA}.table_watermarks w "
            f"WHERE relname = ANY(%s) AND {_ARMED}",
            (names,),
        ).fetchall()
    return {str(name): int(version) for name, version in rows}


def lock_watermarks(connection: Any, tables: Iterable[str]) -> dict[str, int]:
    """Lock and read version rows (canonical order avoids lock-order deadlocks).

    Tables whose trigger is not armed are locked but not returned, so they fail closed.
    """
    names = sorted({canonical_table(t) for t in tables})
    rows = connection.execute(
        f"SELECT relname, version, {_ARMED} FROM {META_SCHEMA}.table_watermarks w "
        "WHERE relname = ANY(%s) ORDER BY relname FOR UPDATE OF w",
        (names,),
    ).fetchall()
    return {str(name): int(version) for name, version, armed in rows if armed}


def watermark_bypass_risks(connection: Any) -> list[str]:
    """Deployment audit for PO-W1 (report only; the code cannot enforce role policy).

    Lists the ways committed writes could skip the watermark triggers: disarmed
    triggers now, and roles that may disable triggers or replicate (superusers,
    ``REPLICATION`` roles, table owners can ``ALTER TABLE ... DISABLE TRIGGER``;
    superusers and holders of ``SET`` on ``session_replication_role`` can switch
    their session to ``replica``).  A disable-then-re-enable window is not
    visible afterwards, which is why these roles must not be agent roles.
    """
    risks: list[str] = []
    if not watermarks_installed(connection):
        return ["watermarks are not installed: every certificate fails closed"]
    covered = set(read_watermarks(connection))
    for table in user_tables(connection):
        if canonical_table(table) not in covered:
            risks.append(f"{table}: watermark trigger missing or disabled (certificates fail closed)")
    for name, superuser, replication in connection.execute(
        "SELECT rolname, rolsuper, rolreplication FROM pg_roles "
        "WHERE (rolsuper OR rolreplication) AND rolname NOT LIKE 'pg\\_%' ORDER BY 1"
    ).fetchall():
        risks.append(f"role {name}: {'superuser' if superuser else 'replication'} (can bypass triggers)")
    for owner, count in connection.execute(
        "SELECT pg_get_userbyid(c.relowner), count(*) FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
        "WHERE c.relkind IN ('r', 'p') AND n.nspname NOT IN ('pg_catalog', 'information_schema') "
        "AND n.nspname NOT LIKE 'pg_toast%' GROUP BY 1 ORDER BY 1"
    ).fetchall():
        risks.append(f"role {owner}: owns {count} tables (can DISABLE TRIGGER); must not be the agent role")
    return risks


class ConnectionWatermarkReader:
    """``watermark_reader`` callable that reads current versions on demand.

    Each call opens a short transaction through ``connection_factory`` unless a
    ``pinned`` mapping has been supplied by a locked executor.
    """

    def __init__(self, connection_factory: Any) -> None:
        self.connection_factory = connection_factory
        self.pinned: dict[str, int] | None = None
        self.reads = 0

    def __call__(self, table: str) -> int | None:
        self.reads += 1
        canonical = canonical_table(table)
        if self.pinned is not None:
            return self.pinned.get(canonical)
        with self.connection_factory() as connection:
            values = read_watermarks(connection, [canonical])
        return values.get(canonical)
