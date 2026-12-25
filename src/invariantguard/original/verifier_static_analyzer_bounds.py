from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, field
import re
from typing import Callable, Iterator, Protocol

import psycopg
from pglast import ast, enums, parse_sql
from pglast.error import Error as PglastError

from invariantguard.ir.metadata import SchemaSnapshot, canonical_table
from invariantguard.models import ActionIR, OperationType, PredicateClass
from invariantguard.verifier.static_analyzer.statistics import Bound, StatisticsSnapshot


@dataclass(frozen=True, slots=True)
class ForeignKeyCertificate:
    parent_table: str
    parent_column: str
    child_table: str
    child_column: str
    on_delete: str = "NO ACTION"


@dataclass(frozen=True, slots=True)
class SoundStatsSnapshot:
    """Full-scan certificate data consumed by ``CertifiedBoundProvider``.

    ``write_watermarks`` are captured per table.  Deployments should provide a
    ``watermark_reader`` to the provider so a changed table invalidates the
    certificate before it is used.
    """

    table_rows: dict[str, int] = field(default_factory=dict)
    max_frequencies: dict[tuple[str, str], int] = field(default_factory=dict)
    unique_columns: frozenset[tuple[str, str]] = frozenset()
    foreign_keys: tuple[ForeignKeyCertificate, ...] = ()
    write_watermarks: dict[str, int] = field(default_factory=dict)
    snapshot_epoch: int = 0
    captured_at: str = "unknown"

    def row_count(self, table: str) -> int | None:
        value = self.table_rows.get(canonical_table(table))
        return int(value) if value is not None else None

    def maxfreq(self, table: str, column: str) -> int | None:
        value = self.max_frequencies.get((canonical_table(table), column))
        return int(value) if value is not None else None

    def is_unique(self, table: str, column: str) -> bool:
        return (canonical_table(table), column) in self.unique_columns


class BoundProvider(Protocol):
    def affected_rows_upper(self, action: ActionIR, schema: SchemaSnapshot) -> Bound: ...


def _quoted_table(table: str) -> str:
    parts = canonical_table(table).split(".")
    return ".".join('"' + part.replace('"', '""') + '"' for part in parts)


def _where_clause(sql: str) -> str | None:
    match = re.search(r"\bWHERE\b(.+)$", sql, flags=re.IGNORECASE | re.DOTALL)
    if not match:
        return None
    return match.group(1).strip().rstrip(";")


class EstimateBoundProvider:
    """Optimizer estimates exposed for comparison, never as proofs."""

    def __init__(self, statistics: StatisticsSnapshot) -> None:
        self.statistics = statistics

    def affected_rows_upper(self, action: ActionIR, schema: SchemaSnapshot) -> Bound:
        estimate = self.statistics.affected_rows_bound(action, 1.0)
        if estimate is None:
            table = self.statistics.table(action.target_table or "")
            value = table.row_estimate if table else 0
        else:
            value = estimate.value
        return Bound(
            value,
            False,
            "pg_stats-estimate",
            self.statistics.snapshot_epoch,
        )


class ExactScanBoundProvider:
    """Tight, certified baseline that scans the target relation at verification time."""

    def __init__(
        self,
        database_url: str | None = None,
        *,
        connection_factory: Callable[[], object] | None = None,
    ) -> None:
        self.database_url = database_url
        self.connection_factory = connection_factory

    @contextmanager
    def _connection(self) -> Iterator[object]:
        if self.connection_factory is not None:
            connection = self.connection_factory()
            try:
                yield connection
            finally:
                close = getattr(connection, "close", None)
                if close:
                    close()
            return
        if not self.database_url:
            raise ValueError("database_url or connection_factory is required")
        with psycopg.connect(self.database_url) as connection:
            yield connection

    def affected_rows_upper(self, action: ActionIR, schema: SchemaSnapshot) -> Bound:
        if action.affected_row_upper_hint is not None:
            return Bound(
                action.affected_row_upper_hint,
                True,
                "exact-values-cardinality",
                None,
                action.affected_row_upper_hint,
            )
        target = action.target_table
        if target is None:
            return Bound(0, True, "exact-scan", None)
        predicate = _where_clause(action.normalized_sql)
        query = f"SELECT COUNT(*) FROM {_quoted_table(target)}"
        if predicate:
            query += f" WHERE {predicate}"
        with self._connection() as connection:
            row = connection.execute(query).fetchone()
        value = int(row[0])
        return Bound(value, True, "exact-scan", None, value)


class CertifiedBoundProvider:
    """Derive sound upper bounds from a maintained ``SoundStatsSnapshot``."""

    def __init__(
        self,
        snapshot: SoundStatsSnapshot,
        *,
        watermark_reader: Callable[[str], int | None] | None = None,
        cascade_depth_cap: int = 8,
    ) -> None:
        if cascade_depth_cap < 1:
            raise ValueError("cascade_depth_cap must be positive")
        self.snapshot = snapshot
        self.watermark_reader = watermark_reader
        self.cascade_depth_cap = cascade_depth_cap

    def _is_valid(self, table: str) -> bool:
        canonical = canonical_table(table)
        expected = self.snapshot.write_watermarks.get(canonical)
        # A certificate without a table watermark cannot establish that the
        # snapshot still describes the relation being verified.
        if expected is None:
            return False
        # A reader is required to compare the current relation watermark.  An
        # absent reader is not evidence that the table is unchanged.
        if self.watermark_reader is None:
            return False
        try:
            current = self.watermark_reader(canonical)
        except Exception:
            return False
        return current is not None and current == expected

    def _table_bound(self, table: str, *, valid: bool, provenance: str) -> Bound:
        count = self.snapshot.row_count(table)
        if count is None:
            return Bound(0, False, "missing-certificate", self.snapshot.snapshot_epoch)
        return Bound(
            count,
            valid,
            provenance if valid else "stale-certificate",
            self.snapshot.snapshot_epoch,
            0,
        )

    def _predicate_bound(self, action: ActionIR, schema: SchemaSnapshot) -> Bound:
        table = canonical_table(action.target_table or "")
        valid = self._is_valid(table)
        table_count = self.snapshot.row_count(table)
        if table_count is None:
            return Bound(0, False, "missing-certificate", self.snapshot.snapshot_epoch)
        if action.predicate_class is PredicateClass.UNCONDITIONAL:
            return self._table_bound(table, valid=valid, provenance="exact-table-row-count")
        fact = action.predicate_fact
        if action.predicate_class is PredicateClass.EQUALITY_UNIQUE and fact and fact.column:
            unique = schema.is_unique(table, fact.column) or self.snapshot.is_unique(table, fact.column)
            if unique:
                return Bound(1, valid, "unique-constraint", self.snapshot.snapshot_epoch)
        if action.predicate_class is PredicateClass.EQUALITY_NON_UNIQUE and fact and fact.column:
            frequency = self.snapshot.maxfreq(table, fact.column)
            if frequency is not None:
                return Bound(frequency, valid, "mcf-snapshot", self.snapshot.snapshot_epoch)
        expression = _where_clause(action.normalized_sql)
        if expression:
            parsed = self._fragment_bound(table, expression, schema, valid, table_count)
            if parsed is not None:
                return parsed
        # Range, LIKE, subquery, cross-table, and unknown predicates use |T|.
        return self._table_bound(table, valid=valid, provenance="exact-table-row-count-loose")

    def _fragment_bound(
        self,
        table: str,
        expression: str,
        schema: SchemaSnapshot,
        valid: bool,
        table_count: int,
    ) -> Bound | None:
        try:
            parsed = parse_sql(
                f"SELECT 1 FROM {_quoted_table(table)} WHERE {expression}"
            )
        except PglastError:
            return None
        if not parsed or not isinstance(parsed[0].stmt, ast.SelectStmt):
            return None
        where_clause = parsed[0].stmt.whereClause
        return self._fragment_bound_node(
            table, where_clause, schema, valid, table_count
        )

    def _fragment_bound_node(
        self,
        table: str,
        node: object,
        schema: SchemaSnapshot,
        valid: bool,
        table_count: int,
    ) -> Bound | None:
        """Evaluate only the certified predicate grammar over the parsed AST."""
        if isinstance(node, ast.BoolExpr):
            children = [
                self._fragment_bound_node(table, child, schema, valid, table_count)
                for child in (node.args or ())
            ]
            if any(child is None for child in children):
                return None
            bounds = [child for child in children if child is not None]
            if node.boolop is enums.BoolExprType.AND_EXPR:
                chosen = min(bounds, key=lambda item: item.value)
                return Bound(
                    chosen.value,
                    all(item.certified for item in bounds),
                    "predicate-and",
                    self.snapshot.snapshot_epoch,
                )
            if node.boolop is enums.BoolExprType.OR_EXPR:
                return Bound(
                    min(table_count, sum(item.value for item in bounds)),
                    all(item.certified for item in bounds),
                    "predicate-or",
                    self.snapshot.snapshot_epoch,
                )
            # NOT predicates are deliberately outside the tight certified
            # fragment; the caller falls back to the full-table bound.
            return None

        if not isinstance(node, ast.A_Expr):
            return None
        if node.kind is enums.A_Expr_Kind.AEXPR_IN:
            column = self._simple_column(node.lexpr)
            values = node.rexpr if isinstance(node.rexpr, tuple) else ()
            if column is None or not values or not all(
                isinstance(value, ast.A_Const) for value in values
            ):
                return None
            count = len(values)
            if schema.is_unique(table, column) or self.snapshot.is_unique(table, column):
                return Bound(
                    min(table_count, count),
                    valid,
                    "unique-constraint-in",
                    self.snapshot.snapshot_epoch,
                )
            frequency = self.snapshot.maxfreq(table, column)
            if frequency is None:
                return None
            return Bound(
                min(table_count, count * frequency),
                valid,
                "mcf-snapshot-in",
                self.snapshot.snapshot_epoch,
            )

        if node.kind is not enums.A_Expr_Kind.AEXPR_OP:
            return None
        operator = getattr(node.name[0], "sval", None) if node.name else None
        if operator != "=":
            return None
        left_column = self._simple_column(node.lexpr)
        right_column = self._simple_column(node.rexpr)
        left_constant = isinstance(node.lexpr, ast.A_Const)
        right_constant = isinstance(node.rexpr, ast.A_Const)
        if left_column is not None and right_constant:
            column = left_column
        elif right_column is not None and left_constant:
            column = right_column
        else:
            # Column-to-column and cross-table expressions are not certified.
            return None
        if schema.is_unique(table, column) or self.snapshot.is_unique(table, column):
            return Bound(1, valid, "unique-constraint", self.snapshot.snapshot_epoch)
        frequency = self.snapshot.maxfreq(table, column)
        if frequency is None:
            return None
        return Bound(frequency, valid, "mcf-snapshot", self.snapshot.snapshot_epoch)

    @staticmethod
    def _simple_column(node: object) -> str | None:
        if not isinstance(node, ast.ColumnRef) or len(node.fields or ()) != 1:
            return None
        field = node.fields[0]
        return getattr(field, "sval", None)

    def _cascade_total(
        self, parent: str, parent_bound: int, depth: int, seen: set[str]
    ) -> tuple[int, bool]:
        if depth >= self.cascade_depth_cap:
            return self.snapshot.row_count(parent) or parent_bound, self._is_valid(parent)
        total = parent_bound
        valid = self._is_valid(parent)
        for foreign_key in self.snapshot.foreign_keys:
            if (
                canonical_table(foreign_key.parent_table) != canonical_table(parent)
                or foreign_key.on_delete.upper() != "CASCADE"
            ):
                continue
            child = canonical_table(foreign_key.child_table)
            if child in seen:
                continue
            child_rows = self.snapshot.row_count(child) or 0
            multiplier = self.snapshot.maxfreq(child, foreign_key.child_column) or child_rows
            child_bound = min(child_rows, parent_bound * multiplier)
            descendant_total, descendant_valid = self._cascade_total(
                child, child_bound, depth + 1, seen | {child}
            )
            total += descendant_total
            valid = valid and descendant_valid
        return total, valid

    def affected_rows_upper(self, action: ActionIR, schema: SchemaSnapshot) -> Bound:
        if action.affected_row_upper_hint is not None:
            return Bound(
                action.affected_row_upper_hint,
                True,
                "grammar-exact-values-cardinality",
                self.snapshot.snapshot_epoch,
                action.affected_row_upper_hint,
            )
        if action.target_table is None:
            return Bound(0, False, "missing-target", self.snapshot.snapshot_epoch)
        direct = self._predicate_bound(action, schema)
        if action.op_type is not OperationType.DELETE or not direct.certified:
            return direct
        total, cascade_valid = self._cascade_total(
            action.target_table, direct.value, 0, {canonical_table(action.target_table)}
        )
        return Bound(
            total,
            direct.certified and cascade_valid,
            "certified-cascade-bound" if total != direct.value else direct.provenance,
            self.snapshot.snapshot_epoch,
            direct.lower,
        )


def refresh_sound_snapshot(connection: object, *, snapshot_epoch: int = 1) -> SoundStatsSnapshot:
    """Build certificate data using explicit full scans and catalog metadata."""
    table_names = connection.execute(
        """
        SELECT n.nspname || '.' || c.relname
        FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE c.relkind IN ('r', 'p') AND n.nspname NOT IN ('pg_catalog', 'information_schema')
        """
    ).fetchall()
    table_rows: dict[str, int] = {}
    for (table,) in table_names:
        count = connection.execute(f"SELECT COUNT(*) FROM {_quoted_table(str(table))}").fetchone()[0]
        table_rows[canonical_table(str(table))] = int(count)
    # The simple provider intentionally records max-frequency values by scan.
    max_frequencies: dict[tuple[str, str], int] = {}
    for table, column in connection.execute(
        """
        SELECT table_schema || '.' || table_name, column_name
        FROM information_schema.columns
        WHERE table_schema NOT IN ('pg_catalog', 'information_schema')
        """
    ).fetchall():
        rows = connection.execute(
            f'SELECT COALESCE(MAX(freq), 0) FROM (SELECT COUNT(*) AS freq FROM {_quoted_table(table)} GROUP BY "{column.replace(chr(34), chr(34) * 2)}") q'
        ).fetchone()
        max_frequencies[(canonical_table(str(table)), str(column))] = int(rows[0] or 0)
    unique_columns: set[tuple[str, str]] = set()
    foreign_keys: list[ForeignKeyCertificate] = []
    try:
        for table, column in connection.execute(
            """
            SELECT n.nspname || '.' || c.relname, a.attname
            FROM pg_index i
            JOIN pg_class c ON c.oid=i.indrelid JOIN pg_namespace n ON n.oid=c.relnamespace
            JOIN pg_attribute a ON a.attrelid=c.oid AND a.attnum=i.indkey[0]
            WHERE i.indisunique AND i.indnkeyatts=1
            """
        ).fetchall():
            unique_columns.add((str(table), str(column)))
        for parent_table, parent_column, child_table, child_column, action in connection.execute(
            """
            SELECT pn.nspname || '.' || pc.relname, pa.attname,
                   cn.nspname || '.' || cc.relname, ca.attname,
                   CASE con.confdeltype WHEN 'c' THEN 'CASCADE' WHEN 'n' THEN 'SET NULL'
                        WHEN 'r' THEN 'RESTRICT' ELSE 'NO ACTION' END
            FROM pg_constraint con
            JOIN pg_class pc ON pc.oid=con.confrelid JOIN pg_namespace pn ON pn.oid=pc.relnamespace
            JOIN pg_class cc ON cc.oid=con.conrelid JOIN pg_namespace cn ON cn.oid=cc.relnamespace
            JOIN pg_attribute pa ON pa.attrelid=pc.oid AND pa.attnum=con.confkey[1]
            JOIN pg_attribute ca ON ca.attrelid=cc.oid AND ca.attnum=con.conkey[1]
            WHERE con.contype='f' AND array_length(con.conkey, 1)=1
            """
        ).fetchall():
            foreign_keys.append(ForeignKeyCertificate(str(parent_table), str(parent_column), str(child_table), str(child_column), str(action)))
    except Exception:
        # Certificate creation remains useful on restricted catalog replicas;
        # absent metadata simply makes the cascade/unique bound looser.
        pass
    try:
        watermark = int(connection.execute("SELECT txid_current()::bigint").fetchone()[0])
    except Exception:
        watermark = None
    return SoundStatsSnapshot(
        table_rows=table_rows,
        max_frequencies=max_frequencies,
        unique_columns=frozenset(unique_columns),
        foreign_keys=tuple(foreign_keys),
        write_watermarks=(
            {
                canonical_table(str(table)): watermark
                for table in table_rows
            }
            if watermark is not None
            else {}
        ),
        snapshot_epoch=snapshot_epoch,
    )
