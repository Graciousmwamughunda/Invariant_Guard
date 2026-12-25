"""Independent exact oracle.

The oracle shares **no code** with the bound providers: it executes the action
inside a transaction that is always rolled back and measures the effect with
plain ``COUNT(*)`` queries.  It never consults optimizer statistics.

For each action it reports:

* ``success`` / ``error`` — whether PostgreSQL accepted the statement;
* ``rowcount`` — rows matched in the target (PostgreSQL's command tag);
* ``deleted`` — per-relation decrease of ``COUNT(*)`` (cascade effects included);
* ``inserted`` — per-relation increase.

``total_affected`` follows the provider's definition: for DELETE the total
number of rows removed across all relations; for UPDATE/INSERT the command
tag row count; for TRUNCATE the total rows removed.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Callable

import psycopg


def _qi(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _qt(table: str) -> str:
    return ".".join(_qi(p) for p in table.split("."))


@dataclass(slots=True)
class OracleResult:
    sql: str
    success: bool
    error: str | None
    rowcount: int | None
    deleted: dict[str, int] = field(default_factory=dict)
    inserted: dict[str, int] = field(default_factory=dict)
    seconds: float = 0.0

    @property
    def total_deleted(self) -> int:
        return sum(self.deleted.values())

    def total_affected(self, op: str) -> int:
        if not self.success:
            return 0
        if op in ("delete", "truncate"):
            return self.total_deleted
        if op == "insert":
            return self.rowcount if self.rowcount is not None and self.rowcount >= 0 else sum(self.inserted.values())
        return self.rowcount or 0

    def relation_delta(self, table: str) -> tuple[int, int]:
        return self.deleted.get(table, 0), self.inserted.get(table, 0)


def oracle_tables(connection: Any) -> list[str]:
    rows = connection.execute(
        """
        SELECT n.nspname || '.' || c.relname FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE c.relkind IN ('r','p') AND n.nspname NOT IN ('pg_catalog','information_schema','invariantguard_meta')
          AND n.nspname NOT LIKE 'pg_toast%%'
        ORDER BY 1
        """
    ).fetchall()
    return [r[0] for r in rows]


def fk_reachable(connection: Any, roots: list[str]) -> list[str]:
    """Every table reachable from ``roots`` through *any* FK (catalog query only)."""
    rows = connection.execute(
        """
        WITH RECURSIVE r(rel) AS (
            SELECT unnest(%s::text[])::regclass
            UNION
            SELECT con.conrelid::regclass FROM pg_constraint con JOIN r ON con.confrelid = r.rel
            WHERE con.contype = 'f'
        )
        SELECT n.nspname || '.' || c.relname FROM r JOIN pg_class c ON c.oid = r.rel
        JOIN pg_namespace n ON n.oid = c.relnamespace ORDER BY 1
        """,
        (roots,),
    ).fetchall()
    return [r[0] for r in rows]


def _counts(connection: Any, tables: list[str]) -> dict[str, int]:
    if not tables:
        return {}
    query = " UNION ALL ".join(
        f"SELECT {i}, count(*) FROM {_qt(t)}" for i, t in enumerate(tables)
    )
    return {tables[i]: int(c) for i, c in connection.execute(query).fetchall()}


def run_oracle(
    connect: Callable[[], psycopg.Connection],
    sql: str,
    *,
    tables: list[str] | None = None,
    roots: list[str] | None = None,
    statement_timeout_ms: int = 0,
) -> OracleResult:
    """Execute ``sql`` in a rolled-back transaction and measure its effect."""
    started = time.perf_counter()
    with connect() as connection:
        connection.autocommit = False
        try:
            # The timeout bounds the statement under test only, never the
            # oracle's own COUNT(*) passes (on 100M-row tables they can take
            # longer than the statement itself).
            if tables is None:
                tables = fk_reachable(connection, roots) if roots else oracle_tables(connection)
            before = _counts(connection, tables)
            connection.execute("SAVEPOINT ig_oracle")
            try:
                if statement_timeout_ms:
                    connection.execute(f"SET LOCAL statement_timeout = {int(statement_timeout_ms)}")
                cursor = connection.execute(sql)
                rowcount = cursor.rowcount
                if statement_timeout_ms:
                    connection.execute("SET LOCAL statement_timeout = 0")
            except psycopg.Error as exc:
                connection.execute("ROLLBACK TO SAVEPOINT ig_oracle")
                return OracleResult(sql, False, f"{type(exc).__name__}: {exc}".strip(), None,
                                    seconds=time.perf_counter() - started)
            after = _counts(connection, tables)
        finally:
            connection.rollback()
    deleted = {t: before[t] - after[t] for t in tables if before[t] > after[t]}
    inserted = {t: after[t] - before[t] for t in tables if after[t] > before[t]}
    return OracleResult(sql, True, None, rowcount, deleted, inserted, time.perf_counter() - started)
