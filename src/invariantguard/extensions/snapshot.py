"""Exact relational summaries used as certificate premises.

Everything in :class:`ExtendedSnapshot` is computed by full scans or read from
the system catalog inside **one** ``REPEATABLE READ READ ONLY`` transaction, so
all summaries and the recorded watermarks describe the same database state.
Optimizer statistics (``pg_stats``) are consulted only to *choose* which
columns to summarise (a cost heuristic); they never become a certificate.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from invariantguard.extensions.config import SummaryConfig
from invariantguard.extensions.watermarks import META_SCHEMA, TRIGGER_PREFIX, read_watermarks
from invariantguard.ir.metadata import canonical_table

log = logging.getLogger("invariantguard.extensions.snapshot")

INTEGER_TYPES = frozenset({"int2", "int4", "int8"})
TEXT_TYPES = frozenset({"text", "varchar", "name"})
BOOL_TYPES = frozenset({"bool"})


def qi(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def qt(table: str) -> str:
    return ".".join(qi(part) for part in canonical_table(table).split("."))


@dataclass(frozen=True, slots=True)
class ColumnInfo:
    table: str
    column: str
    typname: str
    not_null: bool
    deterministic: bool
    avg_width: int | None

    @property
    def key_kind(self) -> str:
        if self.typname in INTEGER_TYPES:
            return "int"
        if self.typname in TEXT_TYPES and self.deterministic:
            return "str"
        if self.typname in BOOL_TYPES:
            return "bool"
        return "other"


@dataclass(frozen=True, slots=True)
class FrequencySummary:
    """Exact value frequencies over ``columns`` (rows with any NULL excluded).

    * ``entries`` maps a non-null key to its exact frequency (top-k by count).
    * ``complete`` is true when every distinct non-null key is listed, so an
      unlisted key provably has frequency 0.
    * ``residual_max`` bounds the frequency of every unlisted key.
    * ``max_nonnull`` is the exact maximum frequency of any non-null key.
    * ``max_with_null`` additionally counts the all-NULL group (original R4 semantics).
    * ``null_rows`` counts rows with a NULL in at least one of the columns.
    """

    table: str
    columns: tuple[str, ...]
    key_kinds: tuple[str, ...]
    entries: dict[Any, int]
    complete: bool
    residual_max: int
    max_nonnull: int
    max_with_null: int
    null_rows: int
    distinct_nonnull: int

    def upper(self, key: Any) -> int:
        if key in self.entries:
            return self.entries[key]
        return 0 if self.complete else self.residual_max

    def lower(self, key: Any) -> int:
        return self.entries.get(key, 0)

    def exact(self, key: Any) -> bool:
        return key in self.entries or self.complete


@dataclass(frozen=True, slots=True)
class Histogram:
    """Exact-count integer histogram.

    Buckets are ``(-inf, b0), [b0, b1), ..., [b_{k-1}, +inf)``; ``counts`` has
    ``len(boundaries) + 1`` entries computed with PostgreSQL's own comparison
    operators (``width_bucket``), so NULLs are excluded and ordering semantics
    are the database's.
    """

    table: str
    column: str
    boundaries: tuple[int, ...]
    counts: tuple[int, ...]

    def bucket_ranges(self) -> list[tuple[float | int, float | int, int]]:
        """Closed integer ranges ``[lo, hi]`` per bucket with exact counts."""
        out: list[tuple[float | int, float | int, int]] = []
        edges: list[float | int] = [float("-inf"), *self.boundaries, float("inf")]
        for index, count in enumerate(self.counts):
            low = edges[index]
            high = edges[index + 1]
            out.append((low, high - 1 if high != float("inf") else high, count))
        return out

    def interval(self, low: float | int, high: float | int) -> tuple[int, int]:
        """Exact-count bounds on ``|{r : low <= r.c <= high}|`` (integers)."""
        upper = 0
        lower = 0
        for bucket_low, bucket_high, count in self.bucket_ranges():
            if count == 0 or bucket_high < low or bucket_low > high:
                continue
            upper += count
            if low <= bucket_low and bucket_high <= high:
                lower += count
        return lower, upper


@dataclass(frozen=True, slots=True)
class UniqueKey:
    table: str
    columns: tuple[str, ...]
    name: str
    nulls_not_distinct: bool


@dataclass(frozen=True, slots=True)
class FKEdge:
    name: str
    parent: str
    parent_columns: tuple[str, ...]
    child: str
    child_columns: tuple[str, ...]
    on_delete: str  # CASCADE | SET NULL | SET DEFAULT | RESTRICT | NO ACTION
    on_update: str
    deferrable: bool
    max_children: int  # exact max #child rows referencing one parent key
    min_children: int  # exact min over *all* parent rows (0 if some parent unreferenced)
    referencing_rows: int  # child rows whose FK columns are all non-null
    validated: bool = True  # pg_constraint.convalidated (NOT VALID constraints may have orphans)


@dataclass(frozen=True, slots=True)
class ResidualCertificate:
    """``|E_new \\ E_prior| <= bound`` for two incoming cascade edges of ``child``.

    ``E_e`` is the set of child rows whose FK ``e`` references a deleted parent
    row.  ``method`` is ``fk-dominance`` (catalog-proven, bound 0) or
    ``diamond-commutation`` (data-verified by full scan at snapshot time).
    ``excluded_targets`` lists relations that must not be the action target for
    the certificate to apply; ``depends_on`` lists relations whose watermarks
    must be valid.
    """

    child: str
    edge_new: str
    edge_prior: str
    bound: int
    method: str
    depends_on: tuple[str, ...]
    excluded_targets: tuple[str, ...] = ()
    evidence: str = ""


@dataclass(frozen=True, slots=True)
class SelfClosureCertificate:
    """Data-verified bound on cascades through self-referencing FKs of ``table``.

    Let ``E`` be the self-referencing ``ON DELETE CASCADE`` edges of ``table``
    (single-column).  For every row ``r`` let ``sub(r)`` be the set of rows
    reachable from ``r`` through ``E`` (including ``r``).  At snapshot time a
    recursive scan established ``max_subtree = max_r |sub(r)|`` and that every
    chain ends within ``height`` levels (the data contains no reference
    cycle).  Then deleting a seed set ``S`` removes at most
    ``|S| * max_subtree`` rows of ``table`` through ``E``.  Valid only while the
    table's watermark is unchanged.
    """

    table: str
    edges: tuple[str, ...]
    max_subtree: int
    height: int
    evidence: str = ""
    # For each outgoing CASCADE edge e (to another relation C):
    # max over rows r of |{c in C : c references a row of sub(r) via e}|.
    subtree_children: tuple[tuple[str, int], ...] = ()


@dataclass(frozen=True, slots=True)
class ExtendedSnapshot:
    table_rows: dict[str, int]
    columns: dict[tuple[str, str], ColumnInfo]
    frequencies: dict[tuple[str, tuple[str, ...]], FrequencySummary]
    histograms: dict[tuple[str, str], Histogram]
    unique_keys: dict[str, tuple[UniqueKey, ...]]
    foreign_keys: tuple[FKEdge, ...]
    residuals: tuple[ResidualCertificate, ...]
    unmodelled: dict[str, tuple[str, ...]]
    watermarks: dict[str, int]
    snapshot_epoch: int
    captured_at: str
    build_seconds: dict[str, float] = field(default_factory=dict)
    xmin: str = ""
    self_closures: dict[str, SelfClosureCertificate] = field(default_factory=dict)

    def rows(self, table: str) -> int | None:
        return self.table_rows.get(canonical_table(table))

    def column(self, table: str, column: str) -> ColumnInfo | None:
        return self.columns.get((canonical_table(table), column))

    def freq(self, table: str, columns: Iterable[str]) -> FrequencySummary | None:
        return self.frequencies.get((canonical_table(table), tuple(columns)))

    def keys(self, table: str) -> tuple[UniqueKey, ...]:
        return self.unique_keys.get(canonical_table(table), ())

    def is_unique_column(self, table: str, column: str) -> bool:
        return any(key.columns == (column,) for key in self.keys(table))

    def incoming(self, table: str) -> tuple[FKEdge, ...]:
        canonical = canonical_table(table)
        return tuple(edge for edge in self.foreign_keys if edge.child == canonical)

    def outgoing(self, table: str) -> tuple[FKEdge, ...]:
        canonical = canonical_table(table)
        return tuple(edge for edge in self.foreign_keys if edge.parent == canonical)

    def size_estimate_bytes(self) -> int:
        """Approximate in-memory size of the certificate data (for Experiment 5)."""
        import pickle

        return len(pickle.dumps(self))

    def summary(self) -> dict[str, Any]:
        return {
            "tables": len(self.table_rows),
            "total_rows": sum(self.table_rows.values()),
            "frequency_summaries": len(self.frequencies),
            "joint_summaries": sum(1 for key in self.frequencies if len(key[1]) > 1),
            "histograms": len(self.histograms),
            "unique_keys": sum(len(v) for v in self.unique_keys.values()),
            "foreign_keys": len(self.foreign_keys),
            "residual_certificates": len(self.residuals),
            "self_closure_certificates": {k: v.max_subtree for k, v in self.self_closures.items()},
            "unmodelled_relations": {k: list(v) for k, v in self.unmodelled.items()},
            "watermarked_tables": len(self.watermarks),
            "snapshot_epoch": self.snapshot_epoch,
            "captured_at": self.captured_at,
            "build_seconds": dict(self.build_seconds),
        }


# ---------------------------------------------------------------------- builder

_ACTIONS = {"a": "NO ACTION", "r": "RESTRICT", "c": "CASCADE", "n": "SET NULL", "d": "SET DEFAULT"}


def _convert_key(kind: str, text: str | None) -> Any:
    if text is None:
        return None
    if kind == "int":
        return int(text)
    if kind == "bool":
        return text in ("t", "true")
    if kind == "str":
        return text
    return text


class SnapshotBuilder:
    def __init__(self, config: SummaryConfig | None = None) -> None:
        self.config = config or SummaryConfig()

    # ------------------------------------------------------------------ catalog
    @staticmethod
    def _tables(connection: Any) -> list[str]:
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
        return [str(r[0]) for r in rows]

    @staticmethod
    def _columns(connection: Any, tables: set[str]) -> dict[tuple[str, str], ColumnInfo]:
        rows = connection.execute(
            """
            SELECT n.nspname || '.' || c.relname, a.attname, t.typname, a.attnotnull,
                   COALESCE(col.collisdeterministic, TRUE), s.avg_width
            FROM pg_attribute a
            JOIN pg_class c ON c.oid = a.attrelid
            JOIN pg_namespace n ON n.oid = c.relnamespace
            JOIN pg_type t ON t.oid = a.atttypid
            LEFT JOIN pg_collation col ON col.oid = a.attcollation
            LEFT JOIN pg_stats s ON s.schemaname = n.nspname AND s.tablename = c.relname
                                 AND s.attname = a.attname
            WHERE a.attnum > 0 AND NOT a.attisdropped AND c.relkind IN ('r', 'p')
            """
        ).fetchall()
        out: dict[tuple[str, str], ColumnInfo] = {}
        for table, column, typname, not_null, deterministic, width in rows:
            if table in tables:
                out[(table, column)] = ColumnInfo(
                    table, column, typname, bool(not_null), bool(deterministic),
                    int(width) if width is not None else None,
                )
        return out

    @staticmethod
    def _unique_keys(connection: Any, tables: set[str]) -> dict[str, tuple[UniqueKey, ...]]:
        # Only unique indexes that constrain the *whole* relation qualify:
        # valid, ready, immediate (not deferrable), not partial, no expressions.
        rows = connection.execute(
            """
            SELECT n.nspname || '.' || t.relname, ic.relname,
                   array_agg(a.attname ORDER BY k.ord), i.indnullsnotdistinct
            FROM pg_index i
            JOIN pg_class t ON t.oid = i.indrelid
            JOIN pg_class ic ON ic.oid = i.indexrelid
            JOIN pg_namespace n ON n.oid = t.relnamespace
            JOIN LATERAL unnest(i.indkey) WITH ORDINALITY AS k(attnum, ord) ON k.ord <= i.indnkeyatts
            JOIN pg_attribute a ON a.attrelid = t.oid AND a.attnum = k.attnum
            WHERE i.indisunique AND i.indisvalid AND i.indisready AND i.indimmediate
              AND i.indpred IS NULL AND i.indexprs IS NULL
            GROUP BY 1, 2, 4
            """
        ).fetchall()
        out: dict[str, list[UniqueKey]] = {}
        for table, name, columns, nnd in rows:
            if table in tables:
                out.setdefault(table, []).append(UniqueKey(table, tuple(columns), name, bool(nnd)))
        return {k: tuple(v) for k, v in out.items()}

    @staticmethod
    def _fk_catalog(connection: Any, tables: set[str]) -> list[dict[str, Any]]:
        rows = connection.execute(
            """
            SELECT con.conname,
                   pn.nspname || '.' || pc.relname,
                   (SELECT array_agg(a.attname ORDER BY k.ord) FROM unnest(con.confkey) WITH ORDINALITY k(attnum, ord)
                     JOIN pg_attribute a ON a.attrelid = con.confrelid AND a.attnum = k.attnum),
                   cn.nspname || '.' || cc.relname,
                   (SELECT array_agg(a.attname ORDER BY k.ord) FROM unnest(con.conkey) WITH ORDINALITY k(attnum, ord)
                     JOIN pg_attribute a ON a.attrelid = con.conrelid AND a.attnum = k.attnum),
                   con.confdeltype, con.confupdtype, con.condeferrable,
                   con.confdelsetcols IS NOT NULL, con.convalidated
            FROM pg_constraint con
            JOIN pg_class pc ON pc.oid = con.confrelid JOIN pg_namespace pn ON pn.oid = pc.relnamespace
            JOIN pg_class cc ON cc.oid = con.conrelid JOIN pg_namespace cn ON cn.oid = cc.relnamespace
            WHERE con.contype = 'f' AND con.conparentid = 0
            ORDER BY con.conname
            """
        ).fetchall()
        out = []
        for name, parent, pcols, child, ccols, deltype, updtype, deferrable, partial_set, validated in rows:
            if parent in tables and child in tables:
                out.append(
                    {
                        "name": name,
                        "parent": parent,
                        "parent_columns": tuple(pcols),
                        "child": child,
                        "child_columns": tuple(ccols),
                        "on_delete": _ACTIONS.get(deltype, "NO ACTION"),
                        "on_update": _ACTIONS.get(updtype, "NO ACTION"),
                        "deferrable": bool(deferrable),
                        "partial_set": bool(partial_set),
                        "validated": bool(validated),
                    }
                )
        return out

    @staticmethod
    def _unmodelled(connection: Any, tables: set[str]) -> dict[str, list[str]]:
        out: dict[str, list[str]] = {}
        for table, trigger in connection.execute(
            """
            SELECT n.nspname || '.' || c.relname, t.tgname
            FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE NOT t.tgisinternal AND t.tgname NOT LIKE %s
            """,
            (TRIGGER_PREFIX + "%",),
        ).fetchall():
            out.setdefault(table, []).append(f"user trigger {trigger}")
        for table, rule in connection.execute(
            """
            SELECT n.nspname || '.' || c.relname, r.rulename
            FROM pg_rewrite r JOIN pg_class c ON c.oid = r.ev_class
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE r.rulename <> '_RETURN'
            """
        ).fetchall():
            out.setdefault(table, []).append(f"rewrite rule {rule}")
        for table, rls, has_sub, is_part in connection.execute(
            """
            SELECT n.nspname || '.' || c.relname, c.relrowsecurity, c.relhassubclass, c.relispartition
            FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE c.relkind IN ('r', 'p')
            """
        ).fetchall():
            if rls:
                out.setdefault(table, []).append("row-level security enabled")
            if has_sub or is_part:
                out.setdefault(table, []).append("inheritance/partitioning")
        return {k: v for k, v in out.items() if k in tables}

    # ------------------------------------------------------------------ scans
    def _frequency(
        self, connection: Any, table: str, columns: tuple[str, ...], kinds: tuple[str, ...], topk: int
    ) -> FrequencySummary:
        cols = ", ".join(qi(c) for c in columns)
        nonnull = " AND ".join(f"{qi(c)} IS NOT NULL" for c in columns)
        key_text = ", ".join(f"{qi(c)}::text" for c in columns)
        aggregate = connection.execute(
            f"""
            WITH g AS MATERIALIZED (
                SELECT ({nonnull}) AS nn, count(*) AS f FROM {qt(table)} GROUP BY {cols}
            )
            SELECT COALESCE(max(f) FILTER (WHERE nn), 0), COALESCE(max(f), 0),
                   COALESCE(sum(f) FILTER (WHERE NOT nn), 0), count(*) FILTER (WHERE nn)
            FROM g
            """
        ).fetchone()
        max_nonnull, max_with_null, null_rows, distinct = (int(v) for v in aggregate)
        entries: dict[Any, int] = {}
        residual = 0
        complete = distinct == 0
        if all(kind != "other" for kind in kinds) and topk > 0 and distinct > 0:
            rows = connection.execute(
                f"""
                SELECT {key_text}, count(*) AS f FROM {qt(table)} WHERE {nonnull}
                GROUP BY {cols} ORDER BY f DESC LIMIT %s
                """,
                (topk,),
            ).fetchall()
            for row in rows:
                values = tuple(_convert_key(kind, text) for kind, text in zip(kinds, row[:-1]))
                key = values[0] if len(values) == 1 else values
                entries[key] = int(row[-1])
            complete = distinct <= len(entries)
            residual = 0 if complete else min(entries.values())
        else:
            residual = max_nonnull
        return FrequencySummary(
            table, columns, kinds, entries, complete, residual, max_nonnull, max_with_null,
            null_rows, distinct,
        )

    def _histogram(self, connection: Any, table: str, column: str, buckets: int) -> Histogram | None:
        fractions = [i / buckets for i in range(1, buckets)]
        row = connection.execute(
            f"SELECT percentile_disc(%s::float8[]) WITHIN GROUP (ORDER BY {qi(column)}) "
            f"FROM {qt(table)} WHERE {qi(column)} IS NOT NULL",
            (fractions,),
        ).fetchone()
        if row is None or row[0] is None:
            return None
        boundaries = tuple(sorted({int(v) for v in row[0] if v is not None}))
        if not boundaries:
            return None
        counts = [0] * (len(boundaries) + 1)
        for bucket, count in connection.execute(
            f"SELECT width_bucket({qi(column)}::numeric, %s::numeric[]), count(*) FROM {qt(table)} "
            f"WHERE {qi(column)} IS NOT NULL GROUP BY 1",
            (list(boundaries),),
        ).fetchall():
            counts[int(bucket)] = int(count)
        return Histogram(table, column, boundaries, tuple(counts))

    def _fk_stats(self, connection: Any, fk: dict[str, Any], parent_rows: int) -> tuple[int, int, int]:
        ccols = fk["child_columns"]
        cols = ", ".join(qi(c) for c in ccols)
        nonnull = " AND ".join(f"{qi(c)} IS NOT NULL" for c in ccols)
        row = connection.execute(
            f"""
            SELECT COALESCE(max(f), 0), COALESCE(min(f), 0), count(*), COALESCE(sum(f), 0)
            FROM (SELECT count(*) AS f FROM {qt(fk['child'])} WHERE {nonnull} GROUP BY {cols}) g
            """
        ).fetchone()
        max_f, min_f, groups, referencing = (int(v) for v in row)
        # Every non-null child key references an existing parent row (the FK is
        # enforced), so #distinct child keys == |parent| iff every parent row
        # has at least one child; only then is the group minimum a minimum over
        # all parent rows.
        minimum = min_f if parent_rows > 0 and groups == parent_rows else 0
        return max_f, minimum, referencing

    def _commutation(
        self, connection: Any, edges: list[FKEdge], snapshot_unmodelled: dict[str, list[str]]
    ) -> list[ResidualCertificate]:
        cascade_in: dict[str, list[FKEdge]] = {}
        modify_in: set[str] = set()
        for edge in edges:
            if edge.on_delete == "CASCADE":
                cascade_in.setdefault(edge.child, []).append(edge)
            elif edge.on_delete in ("SET NULL", "SET DEFAULT"):
                modify_in.add(edge.child)
        out: list[ResidualCertificate] = []
        for child, incoming in cascade_in.items():
            if child in modify_in:
                continue
            for e1 in incoming:
                for e2 in incoming:
                    if e1 is e2 or e1.parent == e2.parent:
                        continue
                    a, b = e1.parent, e2.parent
                    if child in (a, b) or a in modify_in or b in modify_in:
                        continue
                    into_a = cascade_in.get(a, [])
                    into_b = cascade_in.get(b, [])
                    if len(into_a) != 1 or len(into_b) != 1:
                        continue
                    fa, fb = into_a[0], into_b[0]
                    if fa.parent != fb.parent or fa.parent in (a, b, child):
                        continue
                    # Both hops must reference the same key columns of the root.
                    if sorted(fa.parent_columns) != sorted(fb.parent_columns):
                        continue
                    order = sorted(fa.parent_columns)
                    a_cols = [fa.child_columns[fa.parent_columns.index(c)] for c in order]
                    b_cols = [fb.child_columns[fb.parent_columns.index(c)] for c in order]
                    join_a = " AND ".join(
                        f"c.{qi(cc)} = a.{qi(pc)}" for cc, pc in zip(e1.child_columns, e1.parent_columns)
                    )
                    join_b = " AND ".join(
                        f"c.{qi(cc)} = b.{qi(pc)}" for cc, pc in zip(e2.child_columns, e2.parent_columns)
                    )
                    a_tuple = "ROW(" + ", ".join(f"a.{qi(c)}" for c in a_cols) + ")"
                    b_tuple = "ROW(" + ", ".join(f"b.{qi(c)}" for c in b_cols) + ")"
                    violations = connection.execute(
                        f"SELECT count(*) FROM {qt(child)} c JOIN {qt(a)} a ON {join_a} "
                        f"JOIN {qt(b)} b ON {join_b} WHERE {a_tuple} IS DISTINCT FROM {b_tuple}"
                    ).fetchone()[0]
                    if int(violations) != 0:
                        continue
                    e1_null = " OR ".join(f"{qi(c)} IS NULL" for c in e1.child_columns)
                    e2_nonnull = " AND ".join(f"{qi(c)} IS NOT NULL" for c in e2.child_columns)
                    residual = connection.execute(
                        f"SELECT count(*) FROM {qt(child)} WHERE ({e1_null}) AND {e2_nonnull}"
                    ).fetchone()[0]
                    out.append(
                        ResidualCertificate(
                            child=child,
                            edge_new=e2.name,
                            edge_prior=e1.name,
                            bound=int(residual),
                            method="diamond-commutation",
                            depends_on=tuple(sorted({a, b, child})),
                            excluded_targets=(a, b),
                            evidence=(
                                f"0 rows of {child} whose {a}-ancestor and {b}-ancestor reference "
                                f"different {fa.parent} keys; {residual} rows with {e1.name} null and "
                                f"{e2.name} non-null"
                            ),
                        )
                    )
        return out

    @staticmethod
    def _self_closures(
        connection: Any, edges: list[FKEdge], max_depth: int
    ) -> dict[str, SelfClosureCertificate]:
        """Exact maximum subtree size of each self-referencing cascade forest.

        Runs inside the snapshot transaction.  If any chain reaches
        ``max_depth`` (deep or cyclic data) no certificate is produced and the
        fixpoint falls back to widening (sound, imprecise).
        """
        out: dict[str, SelfClosureCertificate] = {}
        by_table: dict[str, list[FKEdge]] = {}
        for edge in edges:
            if edge.parent == edge.child and edge.on_delete == "CASCADE":
                by_table.setdefault(edge.child, []).append(edge)
        for table, loops in by_table.items():
            if any(len(e.child_columns) != 1 for e in loops):
                continue
            steps = " UNION ALL ".join(
                f"SELECT d.root, c.{qi(e.parent_columns[0])} AS key, d.depth + 1 FROM d "
                f"JOIN {qt(table)} c ON c.{qi(e.child_columns[0])} = d.key WHERE d.depth < %(cap)s"
                for e in loops
            )
            # All loops must reference the same key column (the common case).
            keys = sorted({e.parent_columns[0] for e in loops})
            if len(keys) != 1:
                continue
            key = qi(keys[0])
            query = (
                f"WITH RECURSIVE d(root, key, depth) AS ("
                f"SELECT {key}, {key}, 0 FROM {qt(table)} WHERE {key} IS NOT NULL UNION ALL {steps}) "
                f"SELECT coalesce(max(n), 0), coalesce(max(h), 0) FROM "
                f"(SELECT root, count(*) AS n, max(depth) AS h FROM d GROUP BY root) s"
            )
            try:
                connection.execute("SAVEPOINT ig_self_closure")
                max_subtree, height = connection.execute(query, {"cap": max_depth}).fetchone()
                connection.execute("RELEASE SAVEPOINT ig_self_closure")
            except Exception as exc:  # noqa: BLE001 - no certificate on any failure
                connection.execute("ROLLBACK TO SAVEPOINT ig_self_closure")
                log.warning("self-closure certificate for %s failed: %s", table, exc)
                continue
            if int(height) >= max_depth:
                continue  # deep or cyclic: do not certify
            base = (
                f"WITH RECURSIVE d(root, key, depth) AS ("
                f"SELECT {key}, {key}, 0 FROM {qt(table)} WHERE {key} IS NOT NULL UNION ALL {steps}) "
            )
            children: list[tuple[str, int]] = []
            for edge in edges:
                if (edge.parent != table or edge.child == table or edge.on_delete != "CASCADE"
                        or edge.parent_columns != (keys[0],) or len(edge.child_columns) != 1):
                    continue
                try:
                    connection.execute("SAVEPOINT ig_self_children")
                    value = connection.execute(
                        base + f"SELECT coalesce(max(n), 0) FROM (SELECT d.root, count(*) AS n FROM d "
                        f"JOIN {qt(edge.child)} c ON c.{qi(edge.child_columns[0])} = d.key GROUP BY d.root) s",
                        {"cap": max_depth},
                    ).fetchone()[0]
                    connection.execute("RELEASE SAVEPOINT ig_self_children")
                    children.append((edge.name, int(value)))
                except Exception as exc:  # noqa: BLE001
                    connection.execute("ROLLBACK TO SAVEPOINT ig_self_children")
                    log.warning("subtree child count %s failed: %s", edge.name, exc)
            out[table] = SelfClosureCertificate(
                table, tuple(e.name for e in loops), int(max_subtree), int(height),
                evidence=f"recursive scan, height {height} < cap {max_depth}",
                subtree_children=tuple(children),
            )
        return out

    @staticmethod
    def _dominance(edges: list[FKEdge]) -> list[ResidualCertificate]:
        out: list[ResidualCertificate] = []
        for e_new in edges:
            for e_prior in edges:
                if e_new is e_prior or e_new.child != e_prior.child or e_new.parent != e_prior.parent:
                    continue
                if e_new.on_delete != "CASCADE" or e_prior.on_delete != "CASCADE":
                    continue
                if not (e_new.validated and e_prior.validated):
                    continue  # catalog proofs need constraints that hold for existing rows
                mapping_new = dict(zip(e_new.child_columns, e_new.parent_columns))
                if all(
                    mapping_new.get(cc) == pc
                    for cc, pc in zip(e_prior.child_columns, e_prior.parent_columns)
                ):
                    out.append(
                        ResidualCertificate(
                            child=e_new.child,
                            edge_new=e_new.name,
                            edge_prior=e_prior.name,
                            bound=0,
                            method="fk-dominance",
                            depends_on=(),
                            evidence=(
                                f"{e_prior.name} columns {e_prior.child_columns} are a sub-key of "
                                f"{e_new.name} columns {e_new.child_columns} mapping to the same "
                                f"unique key of {e_new.parent}"
                            ),
                        )
                    )
        out += SnapshotBuilder._shortcut_dominance(edges)
        return out

    @staticmethod
    def _shortcut_dominance(edges: list[FKEdge]) -> list[ResidualCertificate]:
        """Catalog-proven residual 0 for a shortcut diamond ``R -> P -> C``, ``R -> C``.

        ``e_direct``: C(x) -> R(k); ``e_via``: C(..y..) -> P(..z..); ``f``: P(w) -> R(k),
        all ``ON DELETE CASCADE`` and validated.  If for every pair (x, k) of
        ``e_direct`` the same child column x appears in ``e_via`` mapped to a
        P column z that ``f`` maps to k, then a C row matched (via ``e_via``)
        to a P row deleted *through f* carries the key of a deleted R row in
        x, hence is already in ``E_direct``.  Conditions: f is P's only
        incoming cascade/modify edge and P is not the action target
        (``excluded_targets``); no data is consulted.
        """
        incoming: dict[str, list[FKEdge]] = {}
        for edge in edges:
            incoming.setdefault(edge.child, []).append(edge)
        out: list[ResidualCertificate] = []
        for e_direct in edges:
            for e_via in edges:
                if e_via is e_direct or e_via.child != e_direct.child or e_via.parent == e_direct.parent:
                    continue
                root, middle, child = e_direct.parent, e_via.parent, e_direct.child
                if len({root, middle, child}) != 3:
                    continue
                if not all(e.on_delete == "CASCADE" and e.validated for e in (e_direct, e_via)):
                    continue
                into_middle = [e for e in incoming.get(middle, []) if e.on_delete != "NO ACTION"
                               and e.on_delete != "RESTRICT"]
                if len(into_middle) != 1:
                    continue
                f = into_middle[0]
                if f.parent != root or f.on_delete != "CASCADE" or not f.validated:
                    continue
                via_map = dict(zip(e_via.child_columns, e_via.parent_columns))
                f_map = dict(zip(f.child_columns, f.parent_columns))
                if all(
                    x in via_map and f_map.get(via_map[x]) == k
                    for x, k in zip(e_direct.child_columns, e_direct.parent_columns)
                ):
                    out.append(
                        ResidualCertificate(
                            child=child, edge_new=e_via.name, edge_prior=e_direct.name, bound=0,
                            method="fk-shortcut-dominance", depends_on=(), excluded_targets=(middle,),
                            evidence=(f"{e_via.name} carries {e_direct.child_columns} which {f.name} ties to "
                                      f"the deleted {root} key; {f.name} is {middle}'s only incoming action edge"),
                        )
                    )
        return out

    # ------------------------------------------------------------------ main
    def build(
        self,
        connection: Any,
        *,
        snapshot_epoch: int = 1,
        tables: Iterable[str] | None = None,
        extra_joint_pairs: Iterable[tuple[str, str, str]] = (),
    ) -> ExtendedSnapshot:
        """Build the snapshot.  ``connection`` must not be inside a transaction."""
        cfg = self.config
        timings: dict[str, float] = {}
        started = time.perf_counter()
        connection.execute("BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY")
        try:
            if cfg.statement_timeout_ms:
                connection.execute(f"SET LOCAL statement_timeout = {int(cfg.statement_timeout_ms)}")
            xmin = str(connection.execute("SELECT pg_current_snapshot()::text").fetchone()[0])
            all_tables = self._tables(connection)
            wanted = {canonical_table(t) for t in tables} if tables is not None else set(all_tables)
            selected = [t for t in all_tables if t in wanted]
            table_set = set(selected)
            t0 = time.perf_counter()
            table_rows = {
                t: int(connection.execute(f"SELECT count(*) FROM {qt(t)}").fetchone()[0])
                for t in selected
            }
            timings["row_counts"] = time.perf_counter() - t0
            t0 = time.perf_counter()
            columns = self._columns(connection, table_set)
            unique_keys = self._unique_keys(connection, table_set)
            fk_rows = self._fk_catalog(connection, table_set)
            unmodelled = self._unmodelled(connection, table_set)
            timings["catalog"] = time.perf_counter() - t0

            t0 = time.perf_counter()
            frequencies: dict[tuple[str, tuple[str, ...]], FrequencySummary] = {}
            histograms: dict[tuple[str, str], Histogram] = {}
            for (table, column), info in sorted(columns.items()):
                if info.avg_width is not None and info.avg_width > cfg.max_text_avg_width:
                    continue
                if info.typname in ("json", "xml", "bytea", "tsvector") or info.typname.startswith("_"):
                    continue
                kinds = (info.key_kind,)
                frequencies[(table, (column,))] = self._frequency(connection, table, (column,), kinds, cfg.topk)
            timings["frequencies"] = time.perf_counter() - t0

            t0 = time.perf_counter()
            for (table, column), info in sorted(columns.items()):
                if info.key_kind == "int" and cfg.histogram_buckets > 1 and table_rows.get(table, 0) > 0:
                    histogram = self._histogram(connection, table, column, cfg.histogram_buckets)
                    if histogram is not None:
                        histograms[(table, column)] = histogram
            timings["histograms"] = time.perf_counter() - t0

            t0 = time.perf_counter()
            pairs: set[tuple[str, tuple[str, str]]] = set()
            if cfg.joint_pairs_from_indexes:
                for table, a, b in connection.execute(
                    """
                    SELECT n.nspname || '.' || t.relname, a1.attname, a2.attname
                    FROM pg_index i JOIN pg_class t ON t.oid = i.indrelid
                    JOIN pg_namespace n ON n.oid = t.relnamespace
                    JOIN pg_attribute a1 ON a1.attrelid = t.oid AND a1.attnum = i.indkey[0]
                    JOIN pg_attribute a2 ON a2.attrelid = t.oid AND a2.attnum = i.indkey[1]
                    WHERE i.indnkeyatts >= 2
                    """
                ).fetchall():
                    pairs.add((table, (a, b)))
            for table, a, b in list(cfg.joint_pairs) + list(extra_joint_pairs):
                pairs.add((canonical_table(table), (a, b)))
            for table, (a, b) in sorted(pairs):
                if table not in table_set or (table, a) not in columns or (table, b) not in columns:
                    continue
                kinds = (columns[(table, a)].key_kind, columns[(table, b)].key_kind)
                frequencies[(table, (a, b))] = self._frequency(connection, table, (a, b), kinds, cfg.joint_topk)
            timings["joint_frequencies"] = time.perf_counter() - t0

            t0 = time.perf_counter()
            edges: list[FKEdge] = []
            for fk in fk_rows:
                max_c, min_c, referencing = self._fk_stats(connection, fk, table_rows.get(fk["parent"], 0))
                edges.append(
                    FKEdge(
                        fk["name"], fk["parent"], fk["parent_columns"], fk["child"], fk["child_columns"],
                        fk["on_delete"] if not fk["partial_set"] else fk["on_delete"] + " (column list)",
                        fk["on_update"], fk["deferrable"], max_c, min_c, referencing, fk["validated"],
                    )
                )
            timings["foreign_keys"] = time.perf_counter() - t0
            t0 = time.perf_counter()
            residuals = self._dominance(edges)
            if cfg.commutation_certificates:
                residuals += self._commutation(connection, edges, unmodelled)
            timings["residual_certificates"] = time.perf_counter() - t0
            t0 = time.perf_counter()
            self_closures = (
                self._self_closures(connection, edges, cfg.self_reference_max_depth)
                if cfg.self_reference_certificates else {}
            )
            timings["self_closure_certificates"] = time.perf_counter() - t0
            watermarks = read_watermarks(connection, selected)
            connection.execute("COMMIT")
        except Exception:
            connection.execute("ROLLBACK")
            raise
        timings["total"] = time.perf_counter() - started
        log.info("extended snapshot built", extra={"timings": timings, "tables": len(selected)})
        return ExtendedSnapshot(
            table_rows=table_rows,
            columns=columns,
            frequencies=frequencies,
            histograms=histograms,
            unique_keys=unique_keys,
            foreign_keys=tuple(edges),
            residuals=tuple(residuals),
            unmodelled={k: tuple(v) for k, v in unmodelled.items()},
            watermarks=watermarks,
            snapshot_epoch=snapshot_epoch,
            captured_at=datetime.now(UTC).isoformat(),
            build_seconds=timings,
            xmin=xmin,
            self_closures=self_closures,
        )
