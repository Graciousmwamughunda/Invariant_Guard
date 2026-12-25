"""Anytime certified interval (ACI): certificate and count in one interval, one stage before the trial.

The certificate gives, per relation R, an interval [L_R, U_R] that contains the true change A_R
without touching the data.  The count probe gives an exact count n_R, capped at m.  ACI keeps a
single interval per relation and only ever narrows it:

    [L_R(t), U_R(t)] = [ max(L_R^cert, l_R(t)),  min(U_R^cert, u_R(t)) ]

    l_R(t) = n_R              rows of R the statement would change, found by the counting rounds
                              finished by time t (always a lower bound: they are rows it changes)
    u_R(t) = n_R  if n_R < m and every relation R is reached from was not capped (exact)
             +inf otherwise

and decides each limit K as soon as the interval allows (A_R <= K is the invariant):

    execute  if U_R(t) <= K for every R
    block    if L_R(t) >  K for some R
    trial    if neither holds when the budget B runs out

Counting is done in rounds with growing caps m_1 < m_2 (default 11, 1001): round 1 decides every
small limit (K < 11) after reading at most 11 rows per relation, and everything if the statement is
small; round 2 decides the rest (K <= 1000).  A round that does not finish within the budget leaves
the interval of the previous round, which is still sound, so the decision is *anytime*.

Each round is ONE query compiled from the foreign-key graph: a CTE per relation of the
ON DELETE CASCADE closure (a recursive CTE for a self-reference), each capped by LIMIT m, and one
count per relation.  The probe of ``count_probe.py`` sent one query per relation and cascade level.

Soundness rests on what the probe's rests on: the counted state is the committed state (locks,
PO-W1, or a read-only snapshot in the experiment), and what cannot be counted exactly is refused
(volatile functions, triggers, rules, inheritance, data-modifying CTEs, LIMIT on a referenced
DELETE target, SET DEFAULT, cascade cycles through more than one relation).  RESTRICT / NO ACTION
references are not counted: if one is hit the statement fails and commits nothing, which no
verdict can make unsafe.
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from typing import Any

import psycopg
from psycopg import sql as psql

from invariantguard.extensions.count_probe import Catalog, CountProbe, _ident, _q, _Timeout, _Unsupported

INF = math.inf
DEFAULT_CAPS = (11, 1001)

#: The full design (v2) and the ablations: each switches off exactly one part.
CONFIGS: dict[str, dict[str, Any]] = {
    "full": {},
    "no-certificate": {"use_cert": False},          # start from [0, inf): counting alone
    "no-anytime": {"caps": (1001,)},                # one round only, capped at 1,001
    "no-compiled": {"compiled_first": False},       # every round as one query per relation (literal keys)
    "no-literal-keys": {"literal_keys": False},     # every round as one compiled query (= v1)
    "no-skip": {"skip_decided": False},             # count every relation to the full cap
    # every round runs for every relation and the verdict is taken only after the last round
    # (no anytime termination: neither after the certificate nor between rounds)
    "no-early-stop": {"early_stop": False},
    # no upper/lower-bound decision rule: a limit is decided only once the change is known exactly
    # (L = U), by comparing that number with K; one-sided bounds decide nothing
    "no-interval-rule": {"rule": "point"},
}


@dataclass(slots=True)
class Stage:
    ms: float  # time since the start of the decision (certificate included)
    lower: dict[str, float]
    upper: dict[str, float]
    name: str


@dataclass(slots=True)
class AciResult:
    stages: list[Stage] = field(default_factory=list)
    status: str = "ok"  # ok | unsupported | timeout | error (the stages so far are still valid)
    reason: str = ""
    queries: int = 0

    def interval(self, relation: str, budget_ms: float) -> tuple[float, float]:
        lo, hi = 0.0, INF
        for s in self.stages:
            if s.ms <= budget_ms:
                lo, hi = s.lower.get(relation, lo), s.upper.get(relation, hi)
        return lo, hi

    def to_json(self) -> dict[str, Any]:
        enc = lambda d: {k: (None if v == INF else v) for k, v in d.items()}  # noqa: E731
        return {"status": self.status, "reason": self.reason[:200], "queries": self.queries,
                "stages": [{"ms": round(s.ms, 3), "name": s.name, "lower": enc(s.lower), "upper": enc(s.upper)}
                           for s in self.stages]}

    @staticmethod
    def from_json(d: dict[str, Any]) -> "AciResult":
        dec = lambda m: {k: (INF if v is None else v) for k, v in m.items()}  # noqa: E731
        return AciResult([Stage(s["ms"], dec(s["lower"]), dec(s["upper"]), s["name"]) for s in d["stages"]],
                         d["status"], d.get("reason", ""), d.get("queries", 0))


def verdict(lo: float, hi: float, k: int) -> str:
    """The certificate's three-way rule on the combined interval."""
    if hi <= k:
        return "satisfied"
    if lo > k:
        return "violated"
    return "undecidable"


def verdict_point(lo: float, hi: float, k: int) -> str:
    """Ablation without the interval rule: decide only on an exact value (L = U)."""
    if lo != hi:
        return "undecidable"
    return "satisfied" if hi <= k else "violated"


RULES = {"interval": verdict, "point": verdict_point}


class _Plan:
    """``compiled(m) -> (counts, exact)``; ``literal(m, open_k) -> (counts, exact, caps)`` (DELETE only)."""

    def __init__(self, compiled, literal=None, closure: set[str] | None = None) -> None:
        self.compiled = compiled
        self.literal = literal
        self.closure = closure  # relations the statement can change (None: exactly those every round counts)


class AnytimeInterval(CountProbe):
    """``decide(sql, cert, thresholds)``: the stages of the combined interval for every relation."""

    def __init__(self, connection: psycopg.Connection, catalog: Catalog | None = None, *,
                 caps: tuple[int, ...] = DEFAULT_CAPS, budget_ms: float = 100.0, use_cert: bool = True,
                 compiled_first: bool = True, literal_keys: bool = True, skip_decided: bool = True,
                 early_stop: bool = True, rule: str = "interval") -> None:
        """v2 (defaults): round 1 is one compiled query (cheap, decides small limits and small
        writes); later rounds count with the parent keys written into the query as literals (the
        planner sees how many keys there are and uses the index), and skip relations whose limits
        are all decided (or count them only to their largest open limit + 1).  The keyword
        switches turn each part off for the ablation (``CONFIGS``)."""
        super().__init__(connection, catalog, cap=max(caps), budget_ms=budget_ms)
        self.caps = tuple(sorted(caps))
        self.use_cert = use_cert
        self.compiled_first = compiled_first
        self.literal_keys = literal_keys
        self.skip_decided = skip_decided
        self.early_stop = early_stop
        self.rule = rule
        self._verdict = RULES[rule]

    @classmethod
    def configured(cls, connection, catalog=None, config: str = "full", **kw) -> "AnytimeInterval":
        return cls(connection, catalog, **{**CONFIGS[config], **kw})

    # ------------------------------------------------------------------ public
    def decide(self, sql_text: str, cert: dict[str, tuple[float, float]], relations: list[str],
               thresholds: tuple[int, ...], cert_ms: float = 0.0) -> AciResult:
        """``cert``: certified [L, U] per relation (missing = [0, inf)).  ``relations``: the relations
        the invariants are on.  Stage 0 is the certificate at ``cert_ms``; every counting round that
        finishes within the budget adds a stage."""
        out = AciResult()
        if not self.use_cert:
            cert, cert_ms = {}, 0.0
        lower = {r: float(cert.get(r, (0, INF))[0]) for r in relations}
        upper = {r: float(cert.get(r, (0, INF))[1]) for r in relations}
        out.stages.append(Stage(cert_ms, dict(lower), dict(upper), "certificate"))

        def open_checks() -> int:
            return sum(self._verdict(lower[r], upper[r], k) == "undecidable" for r in relations for k in thresholds)

        if self.early_stop and open_checks() == 0:
            return out  # the certificate decided everything: no database access
        started = time.perf_counter()
        self._deadline = started + self.budget_ms / 1000
        self._queries = 0
        self._has_limit = False
        self.c.execute(f"SAVEPOINT ig_probe; SET LOCAL statement_timeout = '{max(1, int(self.budget_ms))}ms'")
        try:
            plan = self._plan(sql_text)
            for round_no, m in enumerate(self.caps):
                compiled = (round_no == 0 and self.compiled_first) or not self.literal_keys
                if compiled or plan.literal is None:
                    counts, exact, caps_used = *plan.compiled(m), {}
                else:
                    open_k = {r: max((k for k in thresholds if self._verdict(lower[r], upper[r], k) == "undecidable"),
                                     default=None) for r in relations}
                    if self.rule == "point":  # an exact value is needed: count open relations to the full cap
                        open_k = {r: (None if v is None else m) for r, v in open_k.items()}
                    counts, exact, caps_used = plan.literal(
                        m, open_k if self.skip_decided and self.early_stop else None)
                for r in relations:
                    if r not in counts:
                        if plan.closure is not None and r in plan.closure:
                            continue  # not counted in this round (all its limits were decided)
                        counts[r] = 0  # outside what the statement can change: no row of r changes
                    n = counts[r]
                    cap_r = caps_used.get(r, m)
                    lower[r] = max(lower[r], n)
                    if exact.get(r, True) and n < cap_r:
                        upper[r] = min(upper[r], n)
                    if lower[r] > upper[r]:  # certificate and count disagree: fail closed
                        raise _Unsupported(f"inconsistent interval on {r}: [{lower[r]}, {upper[r]}]")
                ms = cert_ms + (time.perf_counter() - started) * 1000
                out.stages.append(Stage(ms, dict(lower), dict(upper), f"count<={m}"))
                if self.early_stop and open_checks() == 0:
                    break
        except _Unsupported as exc:
            out.status, out.reason = "unsupported", str(exc)
        except (psycopg.errors.QueryCanceled, _Timeout):
            out.status, out.reason = "timeout", f"budget {self.budget_ms} ms"
        except psycopg.Error as exc:
            out.status, out.reason = "error", f"{type(exc).__name__}: {exc}"
        finally:
            self._restore()
        out.queries = self._queries
        if not self.early_stop:
            # one decision only, when counting has ended (all rounds done, or stopped by the budget /
            # an unsupported construct): the last completed interval, available at that time
            last = out.stages[-1]
            end_ms = cert_ms + (time.perf_counter() - started) * 1000
            out.stages = [Stage(max(end_ms, last.ms), last.lower, last.upper, "final")]
        return out

    # ------------------------------------------------------------------ planning
    def _plan(self, sql_text: str):
        """Parse once; return ``count(m) -> (counts, exact)`` for the statement."""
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

        def deparse(node: Any) -> str:
            return RawStream()(node)

        prefix = ""
        wc = getattr(stmt, "withClause", None)
        if wc is not None:
            for cte in wc.ctes:
                if not isinstance(cte.ctequery, ast.SelectStmt):
                    raise _Unsupported("data-modifying CTE")
            prefix = "WITH " + ("RECURSIVE " if wc.recursive else "") + deparse(wc) + " "

        def single(target: str, select_sql: str):
            def count(m: int):
                n = int(self._fetch(f"SELECT count(*) FROM ({select_sql} LIMIT {m}) ig_c")[0][0])
                return {target: n}, {target: True}
            return _Plan(count)

        if isinstance(stmt, ast.DeleteStmt):
            target = self._resolve(stmt.relation)
            self.catalog.check(target)
            if self._has_limit and self.catalog.children.get(target):
                raise _Unsupported("LIMIT/OFFSET in a DELETE whose target is referenced")
            ref = stmt.relation.alias.aliasname if stmt.relation.alias else stmt.relation.relname
            frm = ", ".join([deparse(stmt.relation)] + [deparse(x) for x in (stmt.usingClause or ())])
            where = f" WHERE {deparse(stmt.whereClause)}" if stmt.whereClause is not None else ""
            return self._cascade_plan(target, prefix, ref, frm, where, bool(stmt.usingClause))
        if isinstance(stmt, ast.UpdateStmt):
            target = self._resolve(stmt.relation)
            self.catalog.check(target)
            set_cols = {t.name for t in stmt.targetList}
            for fk in self.catalog.children.get(target, ()):
                if set_cols & set(fk.parent_cols):
                    raise _Unsupported(f"UPDATE of referenced key {fk.parent}")
            ref = stmt.relation.alias.aliasname if stmt.relation.alias else stmt.relation.relname
            frm = ", ".join([deparse(stmt.relation)] + [deparse(x) for x in (stmt.fromClause or ())])
            where = f" WHERE {deparse(stmt.whereClause)}" if stmt.whereClause is not None else ""
            distinct = "DISTINCT " if stmt.fromClause else ""
            return single(target, f"{prefix}SELECT {distinct}{_q(ref)}.ctid FROM {frm}{where}")
        if isinstance(stmt, ast.InsertStmt):
            target = self._resolve(stmt.relation)
            self.catalog.check(target)
            if stmt.onConflictClause is not None:
                raise _Unsupported("INSERT ... ON CONFLICT (upper bound only; left to the certificate)")
            sel = stmt.selectStmt
            if sel is None or (isinstance(sel, ast.SelectStmt) and sel.valuesLists is not None):
                n = 1 if sel is None else len(sel.valuesLists)
                return _Plan(lambda m: ({target: n}, {target: True}) if n < m else ({target: m}, {target: True}))
            return single(target, f"{prefix}{deparse(sel)}")
        if isinstance(stmt, ast.TruncateStmt):
            targets = [self._resolve(r) for r in stmt.relations]
            seen = set(targets)
            if stmt.behavior.name == "DROP_CASCADE":
                todo = list(targets)
                while todo:
                    for fk in self.catalog.children.get(todo.pop(), ()):
                        if fk.child not in seen:
                            seen.add(fk.child)
                            todo.append(fk.child)
            for t in seen:
                self.catalog.check(t)
            rels = sorted(seen)

            def count_all(m: int):
                parts = psql.SQL(", ").join(
                    psql.SQL("(SELECT count(*) FROM (SELECT 1 FROM {} LIMIT {}) x)").format(_ident(t), psql.Literal(m))
                    for t in rels)
                row = self._fetch(psql.SQL("SELECT {}").format(parts))[0]
                return dict(zip(rels, map(int, row))), {t: True for t in rels}
            return _Plan(count_all)
        raise _Unsupported(f"statement kind {type(stmt).__name__}")

    def _cascade_plan(self, target: str, prefix: str, ref: str, frm: str, where: str, distinct: bool):
        """One query per cap: a CTE per relation of the ON DELETE CASCADE closure."""
        cascade: dict[str, list] = {}  # parent -> CASCADE edges
        closure, order = {target}, [target]
        i = 0
        while i < len(order):
            parent = order[i]
            i += 1
            for fk in self.catalog.children.get(parent, ()):
                if fk.on_delete == "d":
                    raise _Unsupported(f"ON DELETE SET DEFAULT on {fk.child}")
                if fk.on_delete != "c":
                    continue  # SET NULL: rows kept; RESTRICT / NO ACTION: the statement fails or not
                self.catalog.check(fk.child)
                cascade.setdefault(parent, []).append(fk)
                if fk.child not in closure:
                    closure.add(fk.child)
                    order.append(fk.child)
        incoming: dict[str, list] = {r: [] for r in order}
        for edges in cascade.values():
            for fk in edges:
                incoming[fk.child].append(fk)
        # topological order of the closure ignoring self-edges; a cycle through 2+ relations is refused
        topo, done = [], set()
        pending = list(order)
        while pending:
            ready = [r for r in pending if all(fk.parent in done or fk.parent == r for fk in incoming[r])]
            if not ready:
                raise _Unsupported("cascade cycle through several relations")
            for r in ready:
                topo.append(r)
                done.add(r)
                pending.remove(r)
        name = {r: f"ig_r{j}" for j, r in enumerate(topo)}

        def keys(r: str) -> list[str]:
            cols: list[str] = []
            for fk in cascade.get(r, ()):
                cols += [c for c in fk.parent_cols if c not in cols]
            return cols

        def sel_cols(alias: str, r: str) -> str:
            return ", ".join([f"{alias}.ctid AS ig_ctid"] + [f"{alias}.{_q(c)}" for c in keys(r)])

        def tuple_of(alias: str, cols) -> str:
            return "(" + ", ".join(f"{alias}.{_q(c)}" for c in cols) + ")"

        # self-edges' parent key columns must be exposed too
        for r in topo:
            for fk in incoming[r]:
                if fk.parent == r and not set(fk.parent_cols) <= set(keys(r)):
                    raise _Unsupported("self-reference on a non-key column set")  # pragma: no cover

        def template(m: int) -> str:
            ctes = []
            for r in topo:
                n = name[r]
                if r == target:
                    base_cols = ", ".join([f"{_q(ref)}.ctid AS ig_ctid"] + [f"{_q(ref)}.{_q(c)}" for c in keys(r)])
                    base = f"SELECT {'DISTINCT ' if distinct else ''}{base_cols} FROM {frm}{where}"
                    if prefix:
                        base = f"SELECT * FROM ({prefix}{base}) ig_b"
                    parts = [base]
                else:
                    parts = []
                    for fk in incoming[r]:
                        if fk.parent == r:
                            continue
                        parts.append(f"SELECT {sel_cols('c', r)} FROM {_ident(r).as_string(self.c)} c "
                                     f"WHERE {tuple_of('c', fk.child_cols)} IN "
                                     f"(SELECT {', '.join(_q(x) for x in fk.parent_cols)} FROM {name[fk.parent]})")
                selfs = [fk for fk in incoming[r] if fk.parent == r]
                body = " UNION ".join(parts)
                if selfs:
                    cond = " OR ".join(f"{tuple_of('c', fk.child_cols)} = {tuple_of('p', fk.parent_cols)}"
                                       for fk in selfs)
                    body = (f"SELECT * FROM ({body}) ig_s UNION SELECT {sel_cols('c', r)} "
                            f"FROM {_ident(r).as_string(self.c)} c JOIN {n}_all p ON {cond}")
                ctes.append(f"{n}_all AS ({body})")
                ctes.append(f"{n} AS (SELECT * FROM {n}_all LIMIT {m})")
            counts = ", ".join(f"(SELECT count(*) FROM {name[r]})" for r in topo)
            return f"WITH RECURSIVE {', '.join(ctes)} SELECT {counts}"

        # ancestors in the closure: a capped ancestor makes the count of its descendants a lower bound
        ancestors: dict[str, set[str]] = {r: set() for r in topo}
        for r in topo:
            for fk in incoming[r]:
                if fk.parent != r:
                    ancestors[r] |= {fk.parent} | ancestors[fk.parent]

        def count(m: int):
            row = self._fetch(template(m))[0]
            counts = dict(zip(topo, map(int, row)))
            exact = {r: all(counts[a] < m for a in ancestors[r]) for r in topo}
            return counts, exact

        children: dict[str, list] = {r: [fk for fk in cascade.get(r, ())] for r in topo}

        def literal(m: int, open_k: dict[str, int | None] | None):
            """One query per relation, parent keys as literals.  ``open_k``: largest open limit per
            relation of interest (None = decided); None = count everything to ``m``."""
            if open_k is None:
                wanted = set(topo)
                cap = {r: m for r in topo}
            else:
                interest = {r for r, k in open_k.items() if k is not None}
                wanted = set()
                for r in reversed(topo):  # descendants first
                    if r in interest or any(fk.child in wanted for fk in children[r] if fk.child != r) \
                            or (r == target and wanted):
                        wanted.add(r)
                has_wanted_child = {r: any(fk.child in wanted for fk in children[r]) for r in topo}
                cap = {r: m if has_wanted_child[r] or open_k.get(r) is None else min(m, open_k[r] + 1)
                       for r in topo}
            found: dict[str, dict[str, tuple]] = {r: {} for r in topo if r in wanted}
            if not found:
                return {}, {}, {}
            base_cols = ", ".join([f"{_q(ref)}.ctid::text"] + [f"{_q(ref)}.{_q(c)}" for c in keys(target)])
            base = f"{prefix}SELECT {'DISTINCT ' if distinct else ''}{base_cols} FROM {frm}{where} LIMIT {cap[target]}"
            rows = self._fetch(base)
            found[target] = {r[0]: tuple(r[1:]) for r in rows}
            frontier = {target: list(found[target].items())}
            while frontier:
                nxt: dict[str, list] = {}
                for parent, new_rows in frontier.items():
                    pk = keys(parent)
                    for fk in children[parent]:
                        child = fk.child
                        if child not in found:
                            continue
                        room = cap[child] - len(found[child])
                        if room <= 0:
                            continue
                        idx = [pk.index(c) for c in fk.parent_cols]
                        kv = {tuple(v[i] for i in idx) for _ct, v in new_rows}
                        kv = {k for k in kv if None not in k}
                        if not kv:
                            continue
                        got = self._children(fk, kv, keys(child), room, exclude=list(found[child]) or None)
                        fresh = [(ct, v) for ct, v in got if ct not in found[child]]
                        for ct, v in fresh:
                            found[child][ct] = v
                        if fresh:
                            nxt.setdefault(child, []).extend(fresh)
                frontier = nxt
            counts = {r: len(v) for r, v in found.items()}
            exact = {r: all(counts.get(a, 0) < cap[a] for a in ancestors[r] if a in counts)
                     and all(a in counts for a in ancestors[r]) for r in found}
            return counts, exact, {r: cap[r] for r in found}

        return _Plan(count, literal, set(topo))
