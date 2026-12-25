"""Pessimistic cardinality upper bounds as a competing guard (``baseline-pessbound``).

A re-implementation, in the spirit of pessimistic / degree-based cardinality
bounds (SafeBound, Deeds et al., SIGMOD 2023; LpBound, SIGMOD 2025), reduced
to what a DML guard needs: a guaranteed *upper* bound on the number of rows a
statement changes in every relation, computed from exact statistics.  It is
not the code of those systems, uses only their ℓ∞ (max-degree) ingredient
plus exact per-value / per-bucket counts, and is labelled as our
re-implementation wherever it is reported.

Statistics (built once per database, exact, with full scans; never optimizer
estimates):

* row count of every table;
* per column: NULL count, the ``TOP`` most frequent non-NULL values with their
  exact counts, and the largest frequency of any other value (``residual``);
* per orderable column (numbers, dates, times): an equi-depth histogram with
  ``BUCKETS`` buckets, each with its exact min, max and row count;
* the foreign keys with their ON DELETE actions.

Bound of a WHERE clause over table T (always ≤ |T|):

* ``c = v``: exact count if v is a frequent value, else min(residual, rows of
  the histogram buckets containing v); ``c IN (v1..vn)``: sum over the values;
* ``c <op> v`` / BETWEEN: rows of the buckets overlapping the range;
* ``c IS [NOT] NULL``: exact;
* ``c = (scalar subquery)``: the top frequency of c;
* ``c IN (SELECT x FROM S ...)``: (bound on the rows of S) × top frequency of c,
  the degree bound of a semi-join;
* AND: minimum over the conjuncts it can bound (a superset argument: any subset
  of the conjuncts bounds the rows); OR: sum; anything else: |T|.

Constants (``CURRENT_DATE - INTERVAL '180 days'``, casts, ...) are evaluated by
PostgreSQL in a read-only transaction and cast to the column's type.

Per relation, for the delta invariants of the evaluation: DELETE — target bound,
propagated along ON DELETE CASCADE edges as parent bound × top frequency of the
FK column (capped at |child|, iterated to a fixpoint); SET NULL / NO ACTION
children keep their row count (bound 0).  UPDATE — the target bound (the
invariant counts updated rows).  INSERT — number of VALUES rows, or the bound of
a single-table INSERT ... SELECT; other relations 0.  TRUNCATE — |T| (and all
rows of CASCADE descendants).  No bound (``None``) when a statement cannot be
analysed.

The guard executes statically iff the bound is ≤ K for every relation, otherwise
it falls back to shadow execution (an upper bound cannot prove a violation).
The bounds are sound for the database state the statistics were built on.
"""

from __future__ import annotations

import datetime as dt
import gzip
import pickle
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import psycopg
from psycopg import sql as psql

TOP = 64
BUCKETS = 64
WIDE_TEXT_BYTES = 64  # text columns wider than this on average (free text) get no value statistics
_HASHABLE = {"smallint", "integer", "bigint", "numeric", "real", "double precision", "boolean", "text",
             "character varying", "character", "date", "timestamp without time zone",
             "timestamp with time zone", "time without time zone", "uuid"}
_ORDERABLE = {"smallint", "integer", "bigint", "numeric", "real", "double precision", "date",
              "timestamp without time zone", "timestamp with time zone", "time without time zone"}


def _qt(schema: str, table: str) -> psql.Composable:
    return psql.Identifier(schema, table)


@dataclass
class ColumnStats:
    dtype: str  # format_type without typmod; also the type unknown-typed literals are cast to
    nulls: int
    top: dict[Any, int]
    residual: int  # largest frequency of a non-NULL value not in ``top``
    histogram: list[tuple[Any, Any, int]] = field(default_factory=list)

    @property
    def max_freq(self) -> int:
        return max([*self.top.values(), self.residual, 0])


@dataclass
class TableStats:
    rows: int
    columns: dict[str, ColumnStats]
    all_columns: set[str]


@dataclass
class Stats:
    tables: dict[str, TableStats]  # "schema.table"
    fks: list[tuple[str, list[str], str, list[str], str]]  # child, cols, parent, ref cols, ON DELETE action
    build_seconds: float = 0.0
    built_at: str = ""
    database: str = ""


def build_stats(url: str, schemas: list[str], log=print) -> Stats:
    started = time.perf_counter()
    tables: dict[str, TableStats] = {}
    with psycopg.connect(url, autocommit=True) as c:
        c.execute("SET statement_timeout = 0")
        rels = c.execute(
            "SELECT n.nspname, c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
            "WHERE c.relkind IN ('r', 'p') AND NOT c.relispartition AND n.nspname = ANY(%s) ORDER BY 1, 2",
            (schemas,)).fetchall()
        for schema, table in rels:
            t0 = time.perf_counter()
            rows = c.execute(psql.SQL("SELECT count(*) FROM {}").format(_qt(schema, table))).fetchone()[0]
            cols = c.execute(
                "SELECT a.attname, format_type(a.atttypid, NULL), t.typtype, s.avg_width "
                "FROM pg_attribute a JOIN pg_type t ON t.oid = a.atttypid "
                "LEFT JOIN pg_stats s ON s.schemaname = %s AND s.tablename = %s AND s.attname = a.attname "
                "WHERE a.attrelid = %s::regclass AND a.attnum > 0 AND NOT a.attisdropped ORDER BY a.attnum",
                (schema, table, psql.Identifier(schema, table).as_string(c))).fetchall()
            stats: dict[str, ColumnStats] = {}
            for name, dtype, typtype, width in cols:
                if dtype == "character":
                    dtype = "bpchar"  # CAST(x AS character) would mean char(1)
                if not (dtype in _HASHABLE or dtype == "bpchar" or typtype == "e"):
                    continue
                if dtype in ("text", "character varying", "bpchar") and (width or 0) > WIDE_TEXT_BYTES:
                    continue
                col = psql.Identifier(name)
                freq = c.execute(psql.SQL("SELECT {c}, count(*) FROM {t} WHERE {c} IS NOT NULL GROUP BY {c} "
                                          "ORDER BY 2 DESC LIMIT %s").format(c=col, t=_qt(schema, table)),
                                 (TOP + 1,)).fetchall()
                nulls = c.execute(psql.SQL("SELECT count(*) FROM {t} WHERE {c} IS NULL")
                                  .format(c=col, t=_qt(schema, table))).fetchone()[0]
                top = {v: n for v, n in freq[:TOP]}
                residual = freq[TOP][1] if len(freq) > TOP else 0
                hist: list[tuple[Any, Any, int]] = []
                if dtype in _ORDERABLE and rows - nulls > 0:
                    hist = [tuple(r) for r in c.execute(psql.SQL(
                        "SELECT min(v), max(v), count(*) FROM (SELECT {c} AS v, ntile(%s) OVER (ORDER BY {c}) AS b "
                        "FROM {t} WHERE {c} IS NOT NULL) s GROUP BY b ORDER BY b").format(c=col, t=_qt(schema, table)),
                        (BUCKETS,)).fetchall()]
                stats[name] = ColumnStats(dtype, nulls, top, residual, hist)
            tables[f"{schema}.{table}"] = TableStats(rows, stats, {name for name, *_ in cols})
            log(f"  [pessbound] {schema}.{table}: {rows} rows, {len(stats)}/{len(cols)} columns "
                f"({time.perf_counter() - t0:.1f}s)")
        fks = []
        for child_s, child_t, cols, parent_s, parent_t, pcols, action in c.execute(
                "SELECT cn.nspname, cc.relname, (SELECT array_agg(attname ORDER BY k.i) FROM unnest(con.conkey) "
                "WITH ORDINALITY k(n, i) JOIN pg_attribute a ON a.attrelid = con.conrelid AND a.attnum = k.n), "
                "pn.nspname, pc.relname, (SELECT array_agg(attname ORDER BY k.i) FROM unnest(con.confkey) "
                "WITH ORDINALITY k(n, i) JOIN pg_attribute a ON a.attrelid = con.confrelid AND a.attnum = k.n), "
                "con.confdeltype FROM pg_constraint con JOIN pg_class cc ON cc.oid = con.conrelid "
                "JOIN pg_namespace cn ON cn.oid = cc.relnamespace JOIN pg_class pc ON pc.oid = con.confrelid "
                "JOIN pg_namespace pn ON pn.oid = pc.relnamespace WHERE con.contype = 'f' AND cn.nspname = ANY(%s)",
                (schemas,)).fetchall():
            fks.append((f"{child_s}.{child_t}", list(cols), f"{parent_s}.{parent_t}", list(pcols), action))
        db = c.execute("SELECT current_database()").fetchone()[0]
    return Stats(tables, fks, round(time.perf_counter() - started, 2),
                 time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), db)


def load_or_build(url: str, schemas: list[str], path: Path, log=print) -> Stats:
    if path.exists():
        with gzip.open(path, "rb") as f:
            return pickle.load(f)  # noqa: S301 - our own file, written below
    stats = build_stats(url, schemas, log)
    path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(path, "wb") as f:
        pickle.dump(stats, f)
    return stats


# ----------------------------------------------------------------------------- bounds

class _Unbounded(Exception):
    pass


class Bounder:
    """Computes per-relation upper bounds for statements over one database."""

    def __init__(self, stats: Stats, connection: psycopg.Connection) -> None:
        self.stats = stats
        self.c = connection  # used only to evaluate constant expressions, read-only
        self.by_name: dict[str, list[str]] = {}
        for qualified in stats.tables:
            self.by_name.setdefault(qualified.split(".", 1)[1], []).append(qualified)

    # -- helpers
    def _table(self, rangevar: Any, ctes: dict[str, Any]) -> str | None:
        if rangevar.schemaname:
            name = f"{rangevar.schemaname}.{rangevar.relname}"
            return name if name in self.stats.tables else None
        if rangevar.relname in ctes:
            return None
        candidates = self.by_name.get(rangevar.relname, [])
        return candidates[0] if len(candidates) == 1 else None

    def _const(self, node: Any, dtype: str) -> Any:
        from pglast import ast
        from pglast.stream import RawStream
        from pglast.visitors import Visitor

        class Refs(Visitor):
            found = False

            def visit_ColumnRef(self, ancestors, n):  # noqa: N802
                Refs.found = True

            def visit_SubLink(self, ancestors, n):  # noqa: N802
                Refs.found = True

            def visit_ParamRef(self, ancestors, n):  # noqa: N802
                Refs.found = True

        Refs.found = False
        Refs()(ast.SelectStmt(targetList=(ast.ResTarget(val=node),)))
        if Refs.found:
            raise _Unbounded("not a constant")
        expr = RawStream()(node)
        try:
            with self.c.transaction():
                self.c.execute("SET TRANSACTION READ ONLY")
                self.c.execute("SET LOCAL statement_timeout = 1000")
                kind, value = self.c.execute(f"SELECT pg_typeof(({expr}))::text, ({expr})").fetchone()
                if kind == "unknown":  # a string literal takes the column's type, as in the comparison
                    value = self.c.execute(f"SELECT CAST(({expr}) AS {dtype})").fetchone()[0]
            return value
        except psycopg.Error as exc:
            raise _Unbounded(f"constant: {exc}") from None

    def _column(self, node: Any, aliases: set[str], table: str) -> str | None:
        from pglast import ast

        if isinstance(node, ast.TypeCast):  # col::type — value set unchanged for equality on the column
            return None
        if not isinstance(node, ast.ColumnRef):
            return None
        names = [getattr(f, "sval", None) for f in node.fields]
        if any(n is None for n in names):
            return None
        if len(names) == 1:
            col = names[0]
        elif len(names) == 2 and names[0] in aliases:
            col = names[1]
        else:
            return None
        return col if col in self.stats.tables[table].all_columns else None

    @staticmethod
    def _norm(cs: ColumnStats, x: Any) -> Any:
        """Python value compared as PostgreSQL compares it with the column (or TypeError)."""
        if isinstance(x, str):
            if cs.dtype == "bpchar":
                return x.rstrip(" ")  # char(n) comparison ignores trailing blanks
            if cs.dtype not in ("text", "character varying"):
                raise TypeError("string compared with a non-text column")
        if isinstance(x, dt.date) and not isinstance(x, dt.datetime):
            return dt.datetime(x.year, x.month, x.day)  # date vs timestamp: midnight, as PostgreSQL casts
        if isinstance(x, bool) != (cs.dtype == "boolean"):
            raise TypeError("boolean mismatch")
        return x

    def _range(self, cs: ColumnStats, lo: Any = None, lo_incl: bool = True, hi: Any = None,
               hi_incl: bool = True) -> int:
        if not cs.histogram:
            raise _Unbounded("no histogram")
        try:
            lo = None if lo is None else self._norm(cs, lo)
            hi = None if hi is None else self._norm(cs, hi)
            total = 0
            for bmin, bmax, n in cs.histogram:
                bmin, bmax = self._norm(cs, bmin), self._norm(cs, bmax)
                if lo is not None and (bmax < lo or (bmax == lo and not lo_incl)):
                    continue
                if hi is not None and (bmin > hi or (bmin == hi and not hi_incl)):
                    continue
                total += n
            return total
        except TypeError as exc:  # e.g. timestamptz vs naive timestamp
            raise _Unbounded(str(exc)) from None

    def _eq(self, cs: ColumnStats, value: Any) -> int:
        if value is None:
            return 0
        try:
            v = self._norm(cs, value)
            exact = [n for k, n in cs.top.items() if self._norm(cs, k) == v]
        except TypeError as exc:
            raise _Unbounded(str(exc)) from None
        if exact:
            return sum(exact)
        bound = cs.residual
        if cs.histogram:
            bound = min(bound, self._range(cs, value, True, value, True))
        return bound

    # -- predicates
    def where(self, node: Any, table: str, aliases: set[str], ctes: dict[str, Any]) -> int:
        n = self.stats.tables[table].rows
        if node is None:
            return n
        try:
            return min(n, self._pred(node, table, aliases, ctes))
        except _Unbounded:
            return n

    def _pred(self, node: Any, table: str, aliases: set[str], ctes: dict[str, Any]) -> int:
        from pglast import ast
        from pglast.enums import A_Expr_Kind, BoolExprType, NullTestType, SubLinkType

        ts = self.stats.tables[table]
        n = ts.rows
        if isinstance(node, ast.BoolExpr):
            if node.boolop == BoolExprType.AND_EXPR:
                best = n
                for arg in node.args:
                    try:
                        best = min(best, self._pred(arg, table, aliases, ctes))
                    except _Unbounded:
                        pass
                return best
            if node.boolop == BoolExprType.OR_EXPR:
                return min(n, sum(self._pred(arg, table, aliases, ctes) for arg in node.args))
            if node.boolop == BoolExprType.NOT_EXPR and len(node.args) == 1:
                col = self._column(node.args[0], aliases, table)
                if col and col in ts.columns and ts.columns[col].dtype == "boolean":
                    return self._eq(ts.columns[col], False)
            raise _Unbounded("NOT")
        if isinstance(node, ast.NullTest):
            col = self._column(node.arg, aliases, table)
            if col is None or col not in ts.columns:
                raise _Unbounded("null test")
            nulls = ts.columns[col].nulls
            return nulls if node.nulltesttype == NullTestType.IS_NULL else n - nulls
        if isinstance(node, ast.ColumnRef):  # WHERE flag
            col = self._column(node, aliases, table)
            if col and col in ts.columns and ts.columns[col].dtype == "boolean":
                return self._eq(ts.columns[col], True)
            raise _Unbounded("bare column")
        if isinstance(node, ast.SubLink) and node.subLinkType == SubLinkType.ANY_SUBLINK:
            op = node.operName[0].sval if node.operName else "="
            col = self._column(node.testexpr, aliases, table)
            if op != "=" or col is None or col not in ts.columns:
                raise _Unbounded("IN subquery")
            rows = self.select_rows(node.subselect, ctes)
            return min(n, rows * ts.columns[col].max_freq)
        if isinstance(node, ast.A_Expr):
            op = node.name[-1].sval if node.name else ""
            left, right = node.lexpr, node.rexpr
            col = self._column(left, aliases, table)
            if col is None and node.kind == A_Expr_Kind.AEXPR_OP:
                col, left, right = self._column(right, aliases, table), right, left
                op = {"<": ">", "<=": ">=", ">": "<", ">=": "<="}.get(op, op)
            if col is None or col not in ts.columns:
                raise _Unbounded("no column")
            cs = ts.columns[col]
            if node.kind == A_Expr_Kind.AEXPR_IN and op == "=":
                values = {self._const(v, cs.dtype) for v in right}
                return min(n, sum(self._eq(cs, v) for v in values))
            if node.kind == A_Expr_Kind.AEXPR_BETWEEN:
                lo, hi = (self._const(v, cs.dtype) for v in right)
                return self._range(cs, lo, True, hi, True)
            if node.kind == A_Expr_Kind.AEXPR_OP:
                if isinstance(right, ast.SubLink) and right.subLinkType == SubLinkType.EXPR_SUBLINK and op == "=":
                    return cs.max_freq  # one value, whatever it is
                if op not in ("=", "<", "<=", ">", ">="):
                    raise _Unbounded(f"operator {op}")
                value = self._const(right, cs.dtype)
                if value is None:
                    return 0
                if op == "=":
                    return self._eq(cs, value)
                if op in ("<", "<="):
                    return self._range(cs, None, True, value, op == "<=")
                return self._range(cs, value, op == ">=", None, True)
        raise _Unbounded(type(node).__name__)

    def select_rows(self, select: Any, ctes: dict[str, Any]) -> int:
        """Upper bound on the number of rows (hence distinct values) a sub-SELECT returns."""
        from pglast import ast

        if not isinstance(select, ast.SelectStmt) or select.op.name != "SETOP_NONE":
            raise _Unbounded("set operation")
        local = dict(ctes)
        for cte in (select.withClause.ctes if select.withClause else ()):
            local[cte.ctename] = cte.ctequery
        limit = None
        if select.limitCount is not None:
            try:
                limit = int(self._const(select.limitCount, "bigint"))
            except (_Unbounded, TypeError, ValueError):
                limit = None
        if not select.fromClause:
            bound = 1 if select.valuesLists is None else len(select.valuesLists)
            return bound if limit is None else min(bound, limit)
        if select.groupClause is None and select.distinctClause is None and self._aggregate_only(select):
            return 1
        # The selected column comes from one FROM item; its distinct values are bounded by that item's rows.
        items = [f for f in select.fromClause]
        source = None
        if len(items) == 1:
            source = items[0]
        elif len(select.targetList or ()) == 1:
            source = self._owner(select.targetList[0].val, items)
        if isinstance(source, ast.RangeVar):
            if source.relname in local and not source.schemaname:
                bound = self.select_rows(local[source.relname], local)
            else:
                table = self._table(source, local)
                if table is None:
                    raise _Unbounded("unknown table")
                aliases = {source.relname, *( [source.alias.aliasname] if source.alias else [])}
                bound = self.where(select.whereClause, table, aliases, local) if len(items) == 1 \
                    else self.stats.tables[table].rows
        elif isinstance(source, ast.RangeSubselect):
            bound = self.select_rows(source.subquery, local)
        else:
            raise _Unbounded("FROM item")
        return bound if limit is None else min(bound, limit)

    @staticmethod
    def _aggregate_only(select: Any) -> bool:
        from pglast import ast

        return bool(select.targetList) and all(
            isinstance(t.val, ast.FuncCall) and t.val.funcname[-1].sval in ("count", "max", "min", "sum", "avg")
            and t.val.over is None for t in select.targetList)

    def _owner(self, node: Any, items: list[Any]) -> Any:
        from pglast import ast

        if not isinstance(node, ast.ColumnRef) or len(node.fields) != 2:
            return None
        qualifier = getattr(node.fields[0], "sval", None)
        for item in items:
            if isinstance(item, ast.RangeVar) and qualifier in (item.relname, item.alias.aliasname if item.alias else None):
                return item
            if isinstance(item, ast.RangeSubselect) and item.alias and item.alias.aliasname == qualifier:
                return item
        return None

    # -- statements
    def bounds(self, sql_text: str) -> dict[str, int] | None:
        """Upper bound per relation of the change the delta invariants count, or None."""
        from pglast import ast, parse_sql

        try:
            stmt = parse_sql(sql_text)[0].stmt
        except Exception:  # noqa: BLE001
            return None
        if not isinstance(stmt, (ast.DeleteStmt, ast.UpdateStmt, ast.InsertStmt, ast.TruncateStmt)):
            return None
        ctes = {cte.ctename: cte.ctequery for cte in (stmt.withClause.ctes if getattr(stmt, "withClause", None) else ())}
        try:
            if isinstance(stmt, ast.TruncateStmt):
                targets = [self._table(r, ctes) for r in stmt.relations]
                if None in targets:
                    return None
                out = {t: self.stats.tables[t].rows for t in targets}
                if stmt.behavior.name == "DROP_CASCADE":
                    return self._cascade(out, all_rows=True)
                return out
            target = self._table(stmt.relation, ctes)
            if target is None:
                return None
            aliases = {stmt.relation.relname, *([stmt.relation.alias.aliasname] if stmt.relation.alias else [])}
            if isinstance(stmt, ast.DeleteStmt):
                return self._cascade({target: self.where(stmt.whereClause, target, aliases, ctes)})
            if isinstance(stmt, ast.UpdateStmt):
                b = self.where(stmt.whereClause, target, aliases, ctes)
                return {t: b for t in self.stats.tables}  # the invariant counts updated rows
            if isinstance(stmt, ast.InsertStmt):
                return {target: self.select_rows(stmt.selectStmt, ctes) if stmt.selectStmt is not None else 1}
        except _Unbounded:
            return None
        return None

    def _cascade(self, deleted: dict[str, int], all_rows: bool = False) -> dict[str, int]:
        """Least fixpoint of D[t] = min(|t|, direct[t] + sum over CASCADE edges p->t of D[p] * fan(t.fk)),
        where fan is the top frequency of the FK's first column (≥ that of the column tuple)."""
        edges = [(child, parent, cols) for child, cols, parent, _p, action in self.stats.fks
                 if action == "c" and child in self.stats.tables and parent in self.stats.tables]
        out = dict(deleted)
        for _ in range(64):
            new = dict(deleted)
            for child, parent, cols in edges:
                if out.get(parent, 0) == 0:
                    continue
                cts = self.stats.tables[child]
                if all_rows:
                    add = cts.rows
                else:
                    cs = cts.columns.get(cols[0])
                    add = out[parent] * (cs.max_freq if cs is not None else cts.rows)
                new[child] = min(cts.rows, new.get(child, 0) + add)
            if new == out:
                return out
            out = new
        # not converged (cyclic growth): every relation still growing may lose all its rows
        return {t: (self.stats.tables[t].rows if v else 0) for t, v in out.items()}


# ----------------------------------------------------------------------------- report integration

SIDECARS = Path(__file__).resolve().parents[4] / "results/realdata/pessbound"


def attach(rows: list[dict[str, Any]], raw: Path) -> list[dict[str, Any]]:
    """Copy the bounds of ``raw``'s sidecar (scripts/run_pessbound.py) onto its oracle rows."""
    import json

    stem = raw.name.removesuffix(".gz").removesuffix(".jsonl")
    sidecar = SIDECARS / f"{stem}.jsonl.gz"
    if not sidecar.exists():
        return rows
    with gzip.open(sidecar, "rt", encoding="utf-8") as f:
        found = {(x.get("workload"), x["index"]): x for x in map(json.loads, f)}
    for r in rows:
        if r["kind"] == "oracle" and (r.get("workload"), r["index"]) in found:
            x = found[(r.get("workload"), r["index"])]
            r["pess_bounds"] = x["bounds"] if x["bounds"] is not None else False
            r["pess_seconds"] = x["seconds"]
    return rows
