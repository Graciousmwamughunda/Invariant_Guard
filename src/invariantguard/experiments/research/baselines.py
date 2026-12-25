"""Competing guard baselines, evaluated on exactly the same statements, relations, thresholds and oracle.

None of these is InvariantGuard code; each is a re-implementation of a guard
design used in practice, reduced to the same decision interface (per
statement x relation x threshold K: satisfied / violated / undecidable).

``baseline-explain``   Optimizer-estimate guard: block iff PostgreSQL's
                       EXPLAIN row estimate for the modified relation exceeds
                       K, otherwise allow.  This is the design of
                       "affected-row limit" review rules in SQL review tools
                       (e.g. Bytebase ``statement.affected-row-limit``), which
                       read EXPLAIN estimates.  Estimates are not bounds, so
                       the guard can be unsound; it also ignores cascades.
``baseline-lint-where`` Syntactic rule "DML must have a WHERE clause"
                       (Bytebase ``statement.where.require``, sqlfluff/squawk
                       style): allow iff a WHERE clause is present.
``baseline-lint-key``  Stricter syntactic rule: allow iff the WHERE clause has
                       a top-level conjunct ``k = const`` or ``k IN (consts)``
                       on a single-column primary/unique key of the target;
                       otherwise block.
``baseline-pessbound``  Pessimistic upper-bound guard (our re-implementation in the spirit of
                       SafeBound / LpBound, see pessbound.py): allow without shadow iff the
                       certified upper bound on the relation's change is <= K, otherwise shadow.
``baseline-shadow-only`` Never decides statically; every statement is
                       shadow-executed (the original system's fallback path
                       for everything).  Always sound; cost = execution.

Allow is recorded as verdict ``satisfied`` and block as ``violated``, so the
existing E1/E3 analysis (incorrect static SAFE, false blocks, statement-level
outcomes) applies unchanged.  Features (estimate, lint result) are computed in
the harness *before* the oracle runs and recorded on the oracle row.
"""

from __future__ import annotations

import json
import time
from typing import Any

import pglast
import psycopg

BASELINES = ["baseline-explain", "baseline-lint-where", "baseline-lint-key", "baseline-shadow-only"]
#: Added when its sidecar exists (scripts/run_pessbound.py; see pessbound.py).
PESSBOUND = "baseline-pessbound"
#: InvariantGuard (all extensions) combined with the pessimistic bound: both are sound, so
#: "satisfied if either proves it, violated if InvariantGuard proves it" is sound.
COMBINED = "all+pessbound"
#: InvariantGuard (all) followed by the count probe (tier 2, extensions/count_probe.py): the certificate
#: decides first; a check it leaves open is decided by the probe's exact capped count if it has one.
#: Added when its sidecar exists (scripts/run_countprobe.py).
PROBE = "all+probe"


def unique_keys(url: str) -> dict[str, set[str]]:
    """Single-column primary-key / unique columns per schema-qualified table."""
    query = """
        SELECT n.nspname || '.' || c.relname, a.attname
        FROM pg_index i JOIN pg_class c ON c.oid = i.indrelid JOIN pg_namespace n ON n.oid = c.relnamespace
        JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum = i.indkey[0]
        WHERE (i.indisunique OR i.indisprimary) AND i.indnatts = 1 AND i.indpred IS NULL
          AND n.nspname NOT IN ('pg_catalog', 'information_schema')"""
    out: dict[str, set[str]] = {}
    with psycopg.connect(url) as connection:
        for table, column in connection.execute(query):
            out.setdefault(table, set()).add(column)
    return out


def explain_estimate(connection: psycopg.Connection, sql: str) -> tuple[float | None, float]:
    """Planner row estimate of the rows fed into ModifyTable (no execution)."""
    t0 = time.perf_counter()
    try:
        plan = connection.execute("EXPLAIN (FORMAT JSON) " + sql).fetchone()[0]
        if isinstance(plan, str):
            plan = json.loads(plan)
        top = plan[0]["Plan"]
        children = top.get("Plans") or []
        rows = max((c.get("Plan Rows", 0) for c in children), default=top.get("Plan Rows", 0))
        return float(rows), time.perf_counter() - t0
    except Exception:  # noqa: BLE001 - an unplannable statement gets no estimate
        connection.rollback() if not connection.autocommit else None
        return None, time.perf_counter() - t0


def _conjuncts(node: Any) -> list[Any]:
    from pglast import ast
    from pglast.enums import BoolExprType

    if isinstance(node, ast.BoolExpr) and node.boolop == BoolExprType.AND_EXPR:
        out = []
        for arg in node.args:
            out.extend(_conjuncts(arg))
        return out
    return [node]


def _is_const(node: Any) -> bool:
    from pglast import ast

    return isinstance(node, (ast.A_Const, ast.ParamRef)) or (
        isinstance(node, ast.TypeCast) and isinstance(node.arg, ast.A_Const))


def lint(sql: str, keys: dict[str, set[str]], target: str) -> dict[str, str]:
    """Return {'where': allow|block, 'key': allow|block} for one statement."""
    from pglast import ast
    from pglast.enums import A_Expr_Kind

    try:
        stmt = pglast.parse_sql(sql)[0].stmt
    except Exception:  # noqa: BLE001
        return {"where": "block", "key": "block"}
    if isinstance(stmt, ast.InsertStmt):
        return {"where": "allow", "key": "allow"}
    if isinstance(stmt, ast.TruncateStmt):
        return {"where": "block", "key": "block"}
    where = getattr(stmt, "whereClause", None)
    if where is None:
        return {"where": "block", "key": "block"}
    key_cols = keys.get(target, set())
    pinned = False
    for c in _conjuncts(where):
        if not isinstance(c, ast.A_Expr):
            continue
        name = None
        if isinstance(c.lexpr, ast.ColumnRef):
            name = c.lexpr.fields[-1].sval if hasattr(c.lexpr.fields[-1], "sval") else None
        if name not in key_cols:
            continue
        op = c.name[-1].sval if c.name else None
        if c.kind == A_Expr_Kind.AEXPR_OP and op == "=" and _is_const(c.rexpr):
            pinned = True
        elif c.kind == A_Expr_Kind.AEXPR_IN and op == "=" and all(_is_const(x) for x in c.rexpr):
            pinned = True
    return {"where": "allow", "key": "allow" if pinned else "block"}


def decision_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Synthesize baseline decision rows from oracle features and the reference decision grid.

    The (statement, relation, threshold, truth) grid is taken from the
    ``all`` ablation's decision rows (all FK-reachable relations); each
    baseline decides every cell of that grid.
    """
    oracle = {(r.get("workload"), r["index"]): r for r in rows if r["kind"] == "oracle"}
    grid = [r for r in rows if r["kind"] == "decision" and r["ablation"] == "all"]
    out: list[dict[str, Any]] = []
    for g in grid:
        o = oracle.get((g.get("workload"), g["index"]))
        if o is None or "explain_rows" not in o:
            continue
        base = {k: g[k] for k in ("workload", "index", "family", "op", "target", "relation", "is_target",
                                  "threshold", "truth_violated", "oracle_success")}
        base["kind"] = "decision"
        k = g["threshold"]
        est = o.get("explain_rows")
        explain = "undecidable" if est is None else ("satisfied" if est <= k else "violated")
        lint_res = o.get("lint") or {}
        for name, verdict, seconds in (
            ("baseline-explain", explain, o.get("explain_seconds", 0.0)),
            ("baseline-lint-where", "satisfied" if lint_res.get("where") == "allow" else "violated", 0.0),
            ("baseline-lint-key", "satisfied" if lint_res.get("key") == "allow" else "violated", 0.0),
            ("baseline-shadow-only", "undecidable", 0.0),
        ):
            out.append({**base, "ablation": name, "verdict": verdict, "path": "baseline",
                        "analyze_seconds": seconds})
        bounds = o.get("pess_bounds")
        if bounds is not None:  # False = statement not analysable -> shadow
            b = None if bounds is False else bounds.get(g["relation"], 0)
            pess = "satisfied" if b is not None and b <= k else "undecidable"
            out.append({**base, "ablation": PESSBOUND, "path": "baseline", "verdict": pess,
                        "analyze_seconds": o.get("pess_seconds", 0.0)})
            combined = "satisfied" if "satisfied" in (g["verdict"], pess) else g["verdict"]
            out.append({**base, "ablation": COMBINED, "path": "baseline", "verdict": combined,
                        "analyze_seconds": g.get("analyze_seconds", 0.0) + o.get("pess_seconds", 0.0)})
        probe = o.get("probe")
        if probe is not None:
            from invariantguard.experiments.research.countprobe import verdict as probe_verdict

            if g["verdict"] in ("satisfied", "violated"):
                out.append({**base, "ablation": PROBE, "path": "static", "verdict": g["verdict"],
                            "analyze_seconds": g.get("analyze_seconds", 0.0)})
            else:
                out.append({**base, "ablation": PROBE, "path": "probe",
                            "verdict": probe_verdict(probe, g["relation"], k, g["op"]),
                            "analyze_seconds": g.get("analyze_seconds", 0.0) + probe.get("seconds", 0.0)})
    return out
