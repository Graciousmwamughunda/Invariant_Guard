"""Count probe: an exact, read-only, capped count of the rows a write would change.

Tier 2 between the certificate (tier 1, no database access) and the trial run
(tier 3, executes the write and rolls it back).  For a DELETE, UPDATE, INSERT or
TRUNCATE the probe answers, per relation, "how many rows would this statement
change?" with read-only queries, and stops counting a relation at ``cap`` rows:
a limit K < cap is decided by the first K + 1 rows, so a statement that would
delete millions of rows is refused after reading at most ``cap`` rows per
relation.

What is counted is exactly what the delta invariants of the evaluation measure
(``harness.delta_invariant`` / ``truth_violated``):

* DELETE: rows removed per relation, the target and everything reached through
  ON DELETE CASCADE, iterated to a fixpoint (self-references included).  SET NULL
  children are updated, not removed, so their row count is unchanged (0).
* UPDATE: the rows the statement matches in its target (PostgreSQL's row count).
* INSERT: VALUES rows, or the rows of the INSERT's SELECT.  With ON CONFLICT the
  count is only an upper bound on the rows added (``upper_only``).
* TRUNCATE: every row of the truncated relations (and of CASCADE descendants).

The probe reads; it never writes.  Its counts are exact only for the state it
reads, so a guard must use them on a state no writer can change before the write
commits: the locked executor runs it after taking the watermark locks and executes
the write in the same transaction; the experiment runs it on a database nobody
writes to, in one REPEATABLE READ READ ONLY transaction.

It refuses (``unsupported``) whatever it cannot count exactly: other statement
kinds, several statements, data-modifying CTEs, row-level or user triggers and
rules on a relation it would count (they can cancel or add changes), inheritance
and partitioning, ON DELETE SET DEFAULT, a DELETE that would hit a RESTRICT /
NO ACTION reference (the statement would fail), and an UPDATE of a referenced key.
A query that exceeds the time budget gives ``timeout``.  Either way the guard
falls back to the trial run.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

import psycopg
from psycopg import sql as psql

from invariantguard.extensions.watermarks import FUNCTION_NAME as WATERMARK_FUNCTION

DEFAULT_CAP = 1001  # decides every limit K <= 1000
DEFAULT_BUDGET_MS = 50


@dataclass(slots=True)
class ProbeResult:
    status: str  # exact | unsupported | timeout | error
    counts: dict[str, int] = field(default_factory=dict)  # relation -> rows changed (>= cap if capped)
    capped: set[str] = field(default_factory=set)  # relations with at least `cap` changed rows
    upper_only: bool = False  # counts are upper bounds only (INSERT ... ON CONFLICT)
    complete: bool = True  # False: counting stopped early (a relation hit the cap); other relations unknown
    seconds: float = 0.0
    queries: int = 0
    reason: str = ""

    def verdict(self, relation: str, threshold: int) -> str:
        """'satisfied' / 'violated' / 'undecidable' for "at most `threshold` rows of `relation` change"."""
        if self.status != "exact":
            return "undecidable"
        if relation in self.capped:
            return "undecidable" if self.upper_only or threshold >= self.counts[relation] else "violated"
        if not self.complete:
            return "undecidable"
        n = self.counts.get(relation, 0)
        if n <= threshold:
            return "satisfied"
        return "undecidable" if self.upper_only else "violated"

    def to_json(self) -> dict[str, Any]:
        return {"status": self.status, "counts": self.counts, "capped": sorted(self.capped),
                "upper_only": self.upper_only, "complete": self.complete,
                "seconds": round(self.seconds, 6), "queries": self.queries, "reason": self.reason[:200]}

    @staticmethod
    def from_json(d: dict[str, Any]) -> "ProbeResult":
        return ProbeResult(d["status"], dict(d.get("counts") or {}), set(d.get("capped") or ()),
                           bool(d.get("upper_only")), bool(d.get("complete", True)), d.get("seconds", 0.0),
                           d.get("queries", 0), d.get("reason", ""))


class _Unsupported(Exception):
    pass


@dataclass(frozen=True, slots=True)
class _FK:
    child: str
    child_cols: tuple[str, ...]
    parent: str
    parent_cols: tuple[str, ...]
    on_delete: str  # a r c n d
    on_update: str


class Catalog:
    """Foreign keys, triggers, rules and inheritance, read once per database."""

    def __init__(self, connection: psycopg.Connection) -> None:
        q = connection.execute
        self.fks: list[_FK] = []
        for child, ccols, parent, pcols, deltype, updtype in q(
            """
            SELECT cn.nspname || '.' || cc.relname,
                   ARRAY(SELECT a.attname FROM unnest(con.conkey) WITH ORDINALITY k(n, i)
                         JOIN pg_attribute a ON a.attrelid = con.conrelid AND a.attnum = k.n ORDER BY k.i),
                   pn.nspname || '.' || pc.relname,
                   ARRAY(SELECT a.attname FROM unnest(con.confkey) WITH ORDINALITY k(n, i)
                         JOIN pg_attribute a ON a.attrelid = con.confrelid AND a.attnum = k.n ORDER BY k.i),
                   con.confdeltype, con.confupdtype
            FROM pg_constraint con
            JOIN pg_class cc ON cc.oid = con.conrelid JOIN pg_namespace cn ON cn.oid = cc.relnamespace
            JOIN pg_class pc ON pc.oid = con.confrelid JOIN pg_namespace pn ON pn.oid = pc.relnamespace
            WHERE con.contype = 'f'
            """
        ).fetchall():
            self.fks.append(_FK(child, tuple(ccols), parent, tuple(pcols), deltype, updtype))
        # relations a probe cannot count exactly: user triggers (any non-internal trigger other than
        # the statement-level watermark triggers), rules, inheritance / partitioning
        self.blocked: dict[str, str] = {}
        for rel, name in q(
            """
            SELECT n.nspname || '.' || c.relname, t.tgname FROM pg_trigger t
            JOIN pg_class c ON c.oid = t.tgrelid JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE NOT t.tgisinternal
              AND NOT (t.tgname LIKE 'ig\\_watermark\\_%%' AND t.tgfoid = coalesce(to_regproc(%s)::oid, 0)
                       AND (t.tgtype & 1) = 0)
            """, (WATERMARK_FUNCTION,)
        ).fetchall():
            self.blocked.setdefault(rel, f"trigger {name}")
        for rel, name in q(
            """
            SELECT n.nspname || '.' || c.relname, r.rulename FROM pg_rewrite r
            JOIN pg_class c ON c.oid = r.ev_class JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE r.rulename <> '_RETURN'
            """
        ).fetchall():
            self.blocked.setdefault(rel, f"rule {name}")
        for rel, in q(
            """
            SELECT n.nspname || '.' || c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE c.relkind = 'p' OR c.relispartition
               OR EXISTS (SELECT 1 FROM pg_inherits i WHERE i.inhparent = c.oid OR i.inhrelid = c.oid)
            """
        ).fetchall():
            self.blocked.setdefault(rel, "inheritance or partitioning")
        self.children: dict[str, list[_FK]] = {}
        for fk in self.fks:
            self.children.setdefault(fk.parent, []).append(fk)

    def check(self, relation: str) -> None:
        if relation in self.blocked:
            raise _Unsupported(f"{relation}: {self.blocked[relation]}")


def _ident(relation: str) -> psql.Composable:
    schema, table = relation.split(".", 1)
    return psql.Identifier(schema, table)


class CountProbe:
    def __init__(self, connection: psycopg.Connection, catalog: Catalog | None = None, *,
                 cap: int = DEFAULT_CAP, budget_ms: float = DEFAULT_BUDGET_MS) -> None:
        if cap < 1:
            raise ValueError("cap must be positive")
        self.c = connection
        self.catalog = catalog or Catalog(connection)
        self.cap = cap
        self.budget_ms = budget_ms
        self._volatile: dict[tuple[str, ...], bool] = {}
        self._names: dict[str, str | None] = {}  # name as written -> schema.table (search_path is fixed)

    # ------------------------------------------------------------------ public
    def probe(self, sql_text: str) -> ProbeResult:
        """Count, in the connection's current transaction.  Runs under one savepoint that is rolled
        back at the end (the probe only reads), so a failed or timed-out query leaves the caller's
        transaction usable and its settings (statement_timeout) unchanged.  Every query runs with
        ``statement_timeout`` = the budget and none starts after the deadline, so a probe takes at
        most about twice its budget."""
        started = time.perf_counter()
        self._deadline = started + self.budget_ms / 1000
        self._queries = 0
        self._has_limit = False
        self.c.execute(f"SAVEPOINT ig_probe; SET LOCAL statement_timeout = '{max(1, int(self.budget_ms))}ms'")
        try:
            result = self._probe(sql_text)
        except _Unsupported as exc:
            result = ProbeResult("unsupported", reason=str(exc))
        except psycopg.errors.QueryCanceled:
            result = ProbeResult("timeout", reason=f"budget {self.budget_ms} ms exceeded")
        except _Timeout:
            result = ProbeResult("timeout", reason=f"budget {self.budget_ms} ms exceeded")
        except psycopg.Error as exc:
            result = ProbeResult("error", reason=f"{type(exc).__name__}: {exc}")
        finally:
            self._restore()
        result.seconds = time.perf_counter() - started
        result.queries = self._queries
        return result

    def _restore(self) -> None:
        """Roll back to the probe's savepoint (undoing its statement_timeout).  A timeout that fires
        as the last query ends can cancel the next statement, so the rollback is retried."""
        for attempt in range(5):
            try:
                self.c.execute("ROLLBACK TO SAVEPOINT ig_probe")
                break
            except psycopg.errors.QueryCanceled:
                if attempt == 4:
                    raise
        self.c.execute("RELEASE SAVEPOINT ig_probe")

    def referenced_relations(self, sql_text: str) -> set[str] | None:
        """Every existing relation the statement names (catalog lookups only), or None if it does
        not parse.  A name that resolves to no relation (a CTE) is skipped; a CTE that shadows a
        table name adds that table, which only widens a lock set."""
        from pglast import parse_sql
        from pglast.stream import RawStream
        from pglast.visitors import Visitor

        try:
            stmts = parse_sql(sql_text)
        except Exception:  # noqa: BLE001
            return None
        names: set[str] = set()

        class _V(Visitor):
            def visit_RangeVar(self, ancestors, node):  # noqa: N802
                names.add(RawStream()(type(node)(schemaname=node.schemaname, relname=node.relname,
                                                 inh=True, relpersistence="p")))

        for s in stmts:
            _V()(s.stmt)
        out: set[str] = set()
        for name in sorted(names):
            row = self.c.execute("SELECT n.nspname || '.' || c.relname FROM pg_class c "
                                 "JOIN pg_namespace n ON n.oid = c.relnamespace WHERE c.oid = to_regclass(%s)",
                                 (name,)).fetchone()
            if row and row[0]:
                out.add(row[0])
        return out

    # ------------------------------------------------------------------ queries
    def _fetch(self, query: psql.Composable | str, params: Any = None) -> list[tuple]:
        remaining = (self._deadline - time.perf_counter()) * 1000
        if remaining <= 0:
            raise _Timeout()
        self._queries += 1
        return self.c.execute(query, params).fetchall()

    def _resolve(self, rangevar: Any) -> str:
        from pglast.stream import RawStream

        name = RawStream()(type(rangevar)(schemaname=rangevar.schemaname, relname=rangevar.relname,
                                          inh=True, relpersistence="p"))
        if name not in self._names:
            row = self._fetch("SELECT n.nspname || '.' || c.relname FROM pg_class c "
                              "JOIN pg_namespace n ON n.oid = c.relnamespace WHERE c.oid = to_regclass(%s)", (name,))
            self._names[name] = row[0][0] if row and row[0][0] else None
        if self._names[name] is None:
            raise _Unsupported(f"relation {name} not found")
        return self._names[name]

    # ------------------------------------------------------------------ statements
    def _probe(self, sql_text: str) -> ProbeResult:
        from pglast import ast, parse_sql
        from pglast.stream import RawStream

        try:
            stmts = parse_sql(sql_text)
        except Exception as exc:  # noqa: BLE001
            raise _Unsupported(f"parse error: {exc}") from exc
        if len(stmts) != 1:
            raise _Unsupported("not exactly one statement")
        stmt = stmts[0].stmt
        self._check_deterministic(stmt)
        def deparse(node: Any) -> str:  # a fresh stream per node: RawStream keeps state between calls
            return RawStream()(node)
        prefix = ""
        wc = getattr(stmt, "withClause", None)
        if wc is not None:
            for cte in wc.ctes:
                if not isinstance(cte.ctequery, ast.SelectStmt):
                    raise _Unsupported("data-modifying CTE")
            prefix = "WITH " + ("RECURSIVE " if wc.recursive else "") + deparse(wc) + " "
        if isinstance(stmt, ast.DeleteStmt):
            target = self._resolve(stmt.relation)
            self.catalog.check(target)
            if self._has_limit and self.catalog.children.get(target):
                # which rows a LIMIT picks may differ between probe and execution, and with them
                # the cascaded rows (the target count would still be exact)
                raise _Unsupported("LIMIT/OFFSET in a DELETE whose target is referenced")
            ref = stmt.relation.alias.aliasname if stmt.relation.alias else stmt.relation.relname
            frm = [deparse(stmt.relation)] + [deparse(x) for x in (stmt.usingClause or ())]
            where = f" WHERE {deparse(stmt.whereClause)}" if stmt.whereClause is not None else ""
            # one row per target row unless USING joins it to several rows
            return self._delete(target, prefix, ref, ", ".join(frm), where, distinct=bool(stmt.usingClause))
        if isinstance(stmt, ast.UpdateStmt):
            target = self._resolve(stmt.relation)
            self.catalog.check(target)
            set_cols = {t.name for t in stmt.targetList}
            for fk in self.catalog.children.get(target, ()):
                if set_cols & set(fk.parent_cols):
                    raise _Unsupported(f"UPDATE of referenced key {fk.parent}({', '.join(fk.parent_cols)})")
            ref = stmt.relation.alias.aliasname if stmt.relation.alias else stmt.relation.relname
            frm = [deparse(stmt.relation)] + [deparse(x) for x in (stmt.fromClause or ())]
            where = f" WHERE {deparse(stmt.whereClause)}" if stmt.whereClause is not None else ""
            distinct = "DISTINCT " if stmt.fromClause else ""
            n = self._count_rows(f"{prefix}SELECT {distinct}{_q(ref)}.ctid FROM {', '.join(frm)}{where}")
            return self._result({target: n})
        if isinstance(stmt, ast.InsertStmt):
            target = self._resolve(stmt.relation)
            self.catalog.check(target)
            upper_only = stmt.onConflictClause is not None
            sel = stmt.selectStmt
            if sel is None:  # DEFAULT VALUES
                n = 1
            elif isinstance(sel, ast.SelectStmt) and sel.valuesLists is not None:
                n = len(sel.valuesLists)
            else:
                n = self._count_rows(f"{prefix}{deparse(sel)}")
            res = self._result({target: n})
            res.upper_only = upper_only
            return res
        if isinstance(stmt, ast.TruncateStmt):
            targets = [self._resolve(r) for r in stmt.relations]
            for t in targets:
                self.catalog.check(t)
            todo = list(targets)
            if stmt.behavior.name == "DROP_CASCADE":
                seen = set(todo)
                while todo:
                    for fk in self.catalog.children.get(todo.pop(), ()):
                        if fk.child not in seen:
                            self.catalog.check(fk.child)
                            seen.add(fk.child)
                            todo.append(fk.child)
                targets = sorted(seen)
            counts = {t: self._count_rows(psql.SQL("SELECT 1 FROM {}").format(_ident(t)).as_string(self.c))
                      for t in targets}
            return self._result(counts)
        raise _Unsupported(f"statement kind {type(stmt).__name__}")

    def _check_deterministic(self, stmt: Any) -> None:
        """Refuse statements whose matched rows can differ between probe and execution on the same
        state: volatile functions (random(), nextval(), clock_timestamp(), ...) and TABLESAMPLE.
        Records whether a LIMIT/OFFSET occurs (see the DELETE case)."""
        from pglast.visitors import Visitor

        names: set[tuple[str, ...]] = set()
        flags = {"limit": False, "sample": False}

        class _V(Visitor):
            def visit_FuncCall(self, ancestors, node):  # noqa: N802
                names.add(tuple(x.sval for x in node.funcname))

            def visit_SelectStmt(self, ancestors, node):  # noqa: N802
                if node.limitCount is not None or node.limitOffset is not None:
                    flags["limit"] = True

            def visit_RangeTableSample(self, ancestors, node):  # noqa: N802
                flags["sample"] = True

        _V()(stmt)
        self._has_limit = flags["limit"]
        if flags["sample"]:
            raise _Unsupported("TABLESAMPLE")
        for name in sorted(names):
            if name in self._volatile:
                if self._volatile[name]:
                    raise _Unsupported(f"volatile function {'.'.join(name)}()")
                continue
            # any function of that name that is volatile, in any schema: conservative
            row = self._fetch("SELECT 1 FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace "
                              "WHERE p.proname = %s AND (%s::text IS NULL OR n.nspname = %s) "
                              "AND p.provolatile = 'v' LIMIT 1",
                              (name[-1], name[0] if len(name) > 1 else None, name[0] if len(name) > 1 else None))
            self._volatile[name] = bool(row)
            if row:
                raise _Unsupported(f"volatile function {'.'.join(name)}()")

    def _count_rows(self, select_sql: str) -> int:
        """Rows of ``select_sql``, counted up to ``cap``."""
        row = self._fetch(f"SELECT count(*) FROM ({select_sql} LIMIT {self.cap}) ig_probe")
        return int(row[0][0])

    def _result(self, counts: dict[str, int]) -> ProbeResult:
        capped = {t for t, n in counts.items() if n >= self.cap}
        return ProbeResult("exact", counts, capped)

    # ------------------------------------------------------------------ DELETE with cascades
    def _delete(self, target: str, prefix: str, ref: str, frm: str, where: str, *, distinct: bool) -> ProbeResult:
        # key columns each relation must expose for its FK children
        def key_cols(rel: str) -> list[str]:
            cols: list[str] = []
            for fk in self.catalog.children.get(rel, ()):
                cols += [c for c in fk.parent_cols if c not in cols]
            return cols

        removed: dict[str, dict[str, tuple]] = {}  # relation -> ctid -> key values
        cols = key_cols(target)
        col_sql = "".join(f", {_q(ref)}.{_q(c)}" for c in cols)
        rows = self._fetch(f"{prefix}SELECT {'DISTINCT ' if distinct else ''}{_q(ref)}.ctid::text{col_sql} "
                           f"FROM {frm}{where} LIMIT {self.cap}")
        removed[target] = {r[0]: tuple(r[1:]) for r in rows}
        if len(rows) >= self.cap:
            return ProbeResult("exact", {target: len(rows)}, {target}, complete=False)
        frontier: dict[str, list[tuple]] = {target: [(r[0], tuple(r[1:])) for r in rows]}
        for _ in range(10_000):
            if not frontier:
                break
            nxt: dict[str, list[tuple]] = {}
            for parent, new_rows in frontier.items():
                pcols = key_cols(parent)
                for fk in self.catalog.children.get(parent, ()):
                    idx = [pcols.index(c) for c in fk.parent_cols]
                    keys = {tuple(vals[i] for i in idx) for _ctid, vals in new_rows}
                    keys = {k for k in keys if None not in k}
                    if not keys:
                        continue
                    self.catalog.check(fk.child)
                    if fk.on_delete in ("a", "r"):
                        # the statement fails unless every referencing row is itself removed: we do not
                        # model that check, so refuse to count
                        hits = self._children(fk, keys, [], 1)
                        if hits:
                            raise _Unsupported(f"{fk.child} references a removed {fk.parent} row "
                                               f"(ON DELETE {'RESTRICT' if fk.on_delete == 'r' else 'NO ACTION'})")
                        continue
                    if fk.on_delete == "d":
                        raise _Unsupported(f"ON DELETE SET DEFAULT on {fk.child}")
                    if fk.on_delete == "n":
                        continue  # rows updated, count unchanged
                    have = removed.setdefault(fk.child, {})
                    room = self.cap - len(have)
                    found = self._children(fk, keys, key_cols(fk.child), room, exclude=list(have))
                    fresh = [(ct, vals) for ct, vals in found if ct not in have]
                    for ct, vals in fresh:
                        have[ct] = vals
                    if len(have) >= self.cap:
                        counts = {t: len(v) for t, v in removed.items()}
                        return ProbeResult("exact", counts, {fk.child}, complete=False)
                    if fresh:
                        nxt.setdefault(fk.child, []).extend(fresh)
            frontier = nxt
        else:  # pragma: no cover - would need > 10,000 cascade rounds below the cap
            raise _Unsupported("cascade did not converge")
        return ProbeResult("exact", {t: len(v) for t, v in removed.items() if v}, set())

    def _children(self, fk: _FK, keys: set[tuple], cols: list[str], limit: int,
                  exclude: list[str] | None = None) -> list[tuple[str, tuple]]:
        """Rows of ``fk.child`` that reference one of ``keys`` (excluding ctids in ``exclude``),
        at most ``limit``."""
        if limit <= 0:
            return []
        values = psql.SQL(", ").join(
            psql.SQL("({})").format(psql.SQL(", ").join(psql.Literal(v) for v in key)) for key in sorted(keys, key=repr))
        lhs = psql.SQL("({})").format(psql.SQL(", ").join(psql.Identifier("c", col) for col in fk.child_cols))
        select = psql.SQL(", ").join([psql.SQL("c.ctid::text")] + [psql.Identifier("c", col) for col in cols])
        query = psql.SQL("SELECT {sel} FROM {child} c WHERE {lhs} IN ({vals}){excl} LIMIT {lim}").format(
            sel=select, child=_ident(fk.child), lhs=lhs, vals=values,
            excl=psql.SQL(" AND c.ctid <> ALL({}::tid[])").format(psql.Literal(exclude)) if exclude else psql.SQL(""),
            lim=psql.Literal(limit))
        return [(r[0], tuple(r[1:])) for r in self._fetch(query)]


class _Timeout(Exception):
    pass


def _q(identifier: str) -> str:
    """Quote an identifier exactly as written in the statement (pglast gives it unquoted)."""
    return '"' + identifier.replace('"', '""') + '"'


# ----------------------------------------------------------------------------- invariant decisions

def invariant_verdict(result: ProbeResult, invariant: Any, op: str) -> str:
    """Decide a delta invariant of the evaluation's shape (``harness.delta_invariant``; the E15 limits)
    from a probe result: 'satisfied' / 'violated' / 'undecidable'.  Any other invariant: 'undecidable'."""
    params = invariant.params()
    tables = list(invariant.scope.tables)
    if len(tables) != 1 or invariant.relation.name != "BOUNDED_DELTA":
        return "undecidable"
    from invariantguard.ir.metadata import canonical_table

    relation = canonical_table(tables[0])
    metric = params.get("static_metric")
    if metric == "affected_rows" and op == "update" and "max_affected_rows" in params:
        return result.verdict(relation, int(params["max_affected_rows"]))
    if metric != "table_row_count":
        return "undecidable"
    if op == "update":
        return "satisfied" if result.status == "exact" else "undecidable"  # row counts unchanged
    key = "max_decrease" if op in ("delete", "truncate") else "max_increase" if op == "insert" else None
    if key is None or key not in params:
        return "undecidable"
    return result.verdict(relation, int(params[key]))
