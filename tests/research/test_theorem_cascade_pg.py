"""Theorem 4.4 (cascade soundness) checked against PostgreSQL's own cascades.

The paper's claim: for *any* foreign-key graph (cycles through several relations, diamonds,
self-references, composite keys, SET NULL / SET DEFAULT / RESTRICT edges), every post-fixpoint
reached by the cascade fixpoint bounds the rows PostgreSQL deletes from every relation, and the
propagated lower bounds hold for successful executions.

``test_property_soundness_pg.py`` already checks random graphs, but only acyclic ones (edges go
from lower to higher table index, plus self-loops) with at most 12 rows per table.  The generators
here add what the theorem covers and that file does not reach:

* G1  arbitrary graphs: back edges (cycles through 2..7 relations), cyclic *data*, SET DEFAULT,
      composite keys, up to 40 rows per table with skew, ``TRUNCATE ... CASCADE``, and the fixpoint
      forced to widen early (``widening_iterations`` 1 and 2) as well as the default 64;
* G2  diamonds whose data commute (the ``diamond-commutation`` residual certificate) and diamonds
      that almost commute (one violating row: no certificate may be issued);
* G3  catalog-proven residuals: FK dominance (a sub-key FK) and shortcut diamonds;
* G4  self-referencing forests: shallow and deep (beyond ``self_reference_max_depth``), with a data
      cycle, with two self-edges, and with a child table (the subtree-children certificate);
* G5  relations with 7..9 incoming cascade edges (the heuristic edge order, not permutations).

Ground truth: ``run_oracle`` (shares no code with the bounds; executes and rolls back), and for
rows *modified* through SET NULL / SET DEFAULT a separate count written in this file.

Every certified per-relation upper bound must be >= the rows PostgreSQL deleted, every certified
lower bound <= it, and every modified-rows bound >= the rows PostgreSQL modified.  The paths each
case exercised are tallied; the last test asserts that every certificate kind of Section 4.3 was
actually exercised, so a pass is not a pass by omission.  Results:
``results/theorems/cascade_paths.json`` (new file; written by the last test).

    IG_THEOREM_CASES=200 python -m pytest -q tests/research/test_theorem_cascade_pg.py
"""

from __future__ import annotations

import json
import os
import random
from collections import Counter
from pathlib import Path

import psycopg
import pytest

from invariantguard.extensions.config import ExtensionConfig, SummaryConfig
from tests.research.conftest import ALL_EXTENDED

pytestmark = [pytest.mark.integration, pytest.mark.safety]

CASES = int(os.environ.get("IG_THEOREM_CASES", "60"))
ROOT = Path(__file__).resolve().parents[2]
TALLY: Counter = Counter()
FAILURES: list[dict] = []


# ----------------------------------------------------------------------------- checking


def _set_null_children(connection) -> list[tuple[str, tuple[str, ...]]]:
    """(child table, FK columns) of every ON DELETE SET NULL / SET DEFAULT foreign key."""
    rows = connection.execute(
        """
        SELECT con.conrelid::regclass::text,
               array_agg(a.attname ORDER BY k.ord)
        FROM pg_constraint con
        CROSS JOIN LATERAL unnest(con.conkey) WITH ORDINALITY AS k(attnum, ord)
        JOIN pg_attribute a ON a.attrelid = con.conrelid AND a.attnum = k.attnum
        WHERE con.contype = 'f' AND con.confdeltype IN ('n', 'd')
        GROUP BY con.oid, con.conrelid
        """
    ).fetchall()
    return [(str(t), tuple(cols)) for t, cols in rows]


def _modified_truth(url: str, sql: str) -> dict[str, int]:
    """Rows of each SET NULL / SET DEFAULT child that survive the statement but whose FK value
    changed (independent of the oracle module and of the bounds; rolled back)."""
    with psycopg.connect(url) as c:
        edges = _set_null_children(c)
        if not edges:
            return {}
        by_child: dict[str, set[str]] = {}
        for child, cols in edges:
            by_child.setdefault(child, set()).update(cols)
        before = {}
        for child, cols in by_child.items():
            col_list = ", ".join(f'"{x}"' for x in sorted(cols))
            before[child] = dict(c.execute(f"SELECT id, ROW({col_list})::text FROM {child}").fetchall())
        try:
            c.execute(sql)
        except psycopg.Error:
            c.rollback()
            return {}
        out = {}
        for child, cols in by_child.items():
            col_list = ", ".join(f'"{x}"' for x in sorted(cols))
            after = dict(c.execute(f"SELECT id, ROW({col_list})::text FROM {child}").fetchall())
            out[child.split(".")[-1]] = sum(1 for k, v in after.items() if k in before[child] and before[child][k] != v)
        c.rollback()
        return out


def _check(scratch, providers: dict, sql: str, case: str) -> None:
    truth = scratch.oracle(sql)
    if not truth.success:
        TALLY["statement failed (RESTRICT etc.): skipped"] += 1
        return
    modified = _modified_truth(scratch.url, sql)
    for name, provider in providers.items():
        bound = provider.bound_sql(sql)
        TALLY["checks"] += 1
        for method in bound.methods:
            TALLY[f"method:{method.split(':')[0]}"] += 1
        if not bound.certified:
            TALLY["not certified (fail closed)"] += 1
            continue
        TALLY["certified"] += 1
        problems = []
        if bound.value < truth.total_deleted and bound.op == "delete":
            problems.append(f"total {bound.value} < {truth.total_deleted}")
        for relation, deleted in truth.deleted.items():
            upper = bound.relation_upper(relation)
            if deleted > 0 and (upper is None or upper < deleted):
                problems.append(f"{relation}: upper {upper} < deleted {deleted}")
        if bound.lower_certified:
            for relation, lower in bound.per_relation_lower:
                if lower > truth.deleted.get(relation, 0):
                    problems.append(f"{relation}: lower {lower} > deleted {truth.deleted.get(relation, 0)}")
        modified_upper = {r.split(".")[-1]: v for r, v in bound.modified_upper}
        for child, n in modified.items():
            if n > 0 and child in modified_upper and modified_upper[child] < n:
                problems.append(f"{child}: modified upper {modified_upper[child]} < modified {n}")
            if n > 0 and child not in modified_upper and bound.op == "delete":
                TALLY["modified rows without a modified bound (reported, see audit F6)"] += 1
        if problems:
            FAILURES.append({"case": case, "ablation": name, "sql": sql, "problems": problems,
                             "methods": list(bound.methods)})
        assert not problems, (case, name, sql, problems, bound.methods)


def _providers(scratch, widening: int = 64, max_depth: int = 64, ablations=None):
    config = ExtensionConfig(
        summaries=SummaryConfig(widening_iterations=widening, self_reference_max_depth=max_depth),
        cascade_depth_cap=3, max_cascade_paths=40,
    )
    snapshot = scratch.snapshot(config)
    names = ablations or ALL_EXTENDED
    return {name: scratch.extended(name, snapshot, config) for name in names}, snapshot


def _reset(scratch, statements: list[str]) -> None:
    scratch.run("DROP SCHEMA public CASCADE; CREATE SCHEMA public;" + ";".join(statements))


# ----------------------------------------------------------------------------- G1 arbitrary graphs


def _general_graph(rng: random.Random) -> tuple[list[str], list[str], dict[str, int]]:
    n = rng.randint(2, 7)
    tables = [f"t{i}" for i in range(n)]
    sizes = {t: rng.randint(1, 40) for t in tables}
    fks: list[tuple[str, str, str, bool, str]] = []  # child, parent, column, composite, action
    for child in tables:
        for _ in range(rng.choice([0, 1, 1, 2, 3])):
            parent = rng.choice(tables)  # any direction: cycles through several relations
            action = rng.choice(["CASCADE"] * 5 + ["SET NULL", "SET DEFAULT", "RESTRICT", "NO ACTION"])
            composite = parent != child and rng.random() < 0.25
            fks.append((child, parent, f"f{len(fks)}", composite, action))
    ddl = []
    for t in tables:
        cols = ["id int PRIMARY KEY", "g int NOT NULL", "h int"]
        for child, _, col, composite, _ in fks:
            if child == t:
                cols += [f"{col} int", f"{col}g int"] if composite else [f"{col} int"]
        ddl.append(f"CREATE TABLE {t}({', '.join(cols)}, UNIQUE (id, g))")
    hot = {t: rng.randint(1, sizes[t]) for t in tables}  # a heavily referenced parent row (skew)
    for t in tables:
        mine = [f for f in fks if f[0] == t]
        for row in range(1, sizes[t] + 1):
            names, vals = ["id", "g", "h"], [str(row), str(row % 3), str(rng.randint(0, 5))]
            for _, parent, col, composite, _ in mine:
                roll = rng.random()
                ref = None if roll < 0.15 else hot[parent] if roll < 0.45 else rng.randint(1, sizes[parent])
                if composite:
                    names += [col, f"{col}g"]
                    vals += ["NULL", "NULL"] if ref is None else [str(ref), str(ref % 3)]
                else:
                    names.append(col)
                    vals.append("NULL" if ref is None else str(ref))
            ddl.append(f"INSERT INTO {t}({', '.join(names)}) VALUES ({', '.join(vals)})")
    # constraints after the data: references in any direction, cycles in the data allowed
    for i, (child, parent, col, composite, action) in enumerate(fks):
        if composite:
            ddl.append(f"ALTER TABLE {child} ADD CONSTRAINT fk{i} FOREIGN KEY ({col}, {col}g) "
                       f"REFERENCES {parent}(id, g) ON DELETE {action}")
        else:
            ddl.append(f"ALTER TABLE {child} ADD CONSTRAINT fk{i} FOREIGN KEY ({col}) "
                       f"REFERENCES {parent}(id) ON DELETE {action}")
    return ddl, tables, sizes


def _statements(rng: random.Random, tables: list[str], sizes: dict[str, int], count: int) -> list[str]:
    out = []
    for _ in range(count):
        t = rng.choice(tables)
        if rng.random() < 0.08:
            out.append(f"TRUNCATE {t} CASCADE")
            continue
        out.append(f"DELETE FROM {t} WHERE " + rng.choice([
            f"id = {rng.randint(1, sizes[t])}", f"id <= {rng.randint(1, sizes[t])}", f"h = {rng.randint(0, 5)}",
            f"g IN ({rng.randint(0, 2)}, {rng.randint(0, 2)})", "true", f"id > {rng.randint(0, sizes[t])} OR h = 1",
            f"h IS NULL OR g = {rng.randint(0, 2)}",
        ]))
    return out


@pytest.mark.parametrize("seed", range(CASES))
@pytest.mark.parametrize("widening", [1, 2, 64])
def test_g1_arbitrary_graphs(scratch, seed, widening):
    rng = random.Random(1_000_003 * seed + widening)
    ddl, tables, sizes = _general_graph(rng)
    _reset(scratch, ddl)
    providers, _ = _providers(scratch, widening=widening)
    for sql in _statements(rng, tables, sizes, 8):
        _check(scratch, providers, sql, f"G1 seed={seed} widening={widening}")


# ----------------------------------------------------------------------------- G2 diamonds


def _diamond(rng: random.Random, broken: bool) -> list[str]:
    roots, per = rng.randint(2, 8), rng.randint(1, 5)  # at least two roots (needed by ``broken``)
    ddl = [
        "CREATE TABLE gp(id int PRIMARY KEY)",
        "CREATE TABLE r(id int PRIMARY KEY, gp_id int REFERENCES gp ON DELETE CASCADE, h int)",
        "CREATE TABLE a(id int PRIMARY KEY, r_id int NOT NULL REFERENCES r ON DELETE CASCADE, h int)",
        "CREATE TABLE b(id int PRIMARY KEY, r_id int NOT NULL REFERENCES r ON DELETE CASCADE, h int)",
        "CREATE TABLE c(id int PRIMARY KEY, a_id int REFERENCES a ON DELETE CASCADE, "
        "b_id int REFERENCES b ON DELETE CASCADE, h int)",
        "INSERT INTO gp VALUES (1), (2)",
    ]
    for x in range(1, roots + 1):
        ddl.append(f"INSERT INTO r VALUES ({x}, {1 + x % 2}, {rng.randint(0, 3)})")
        for j in range(per):
            ddl.append(f"INSERT INTO a VALUES ({x * 100 + j}, {x}, {rng.randint(0, 3)})")
            ddl.append(f"INSERT INTO b VALUES ({x * 100 + j}, {x}, {rng.randint(0, 3)})")
    cid = 0
    for x in range(1, roots + 1):
        for _ in range(rng.randint(0, 12)):
            cid += 1
            a_ref = "NULL" if rng.random() < 0.15 else str(x * 100 + rng.randrange(per))
            b_ref = "NULL" if rng.random() < 0.1 else str(x * 100 + rng.randrange(per))
            ddl.append(f"INSERT INTO c VALUES ({cid}, {a_ref}, {b_ref}, {rng.randint(0, 3)})")
    if broken:  # one row whose two ancestors reach different roots (1 and 2): no certificate
        ddl.append(f"INSERT INTO c VALUES ({cid + 1}, 100, 200, 0)")
    return ddl


@pytest.mark.parametrize("seed", range(max(1, CASES // 2)))
@pytest.mark.parametrize("broken", [False, True])
def test_g2_diamonds(scratch, seed, broken):
    rng = random.Random(7919 * seed + broken)
    _reset(scratch, _diamond(rng, broken))
    providers, snapshot = _providers(scratch)
    issued = any(c.method == "diamond-commutation" for c in snapshot.residuals)
    TALLY["G2 commutation certificate issued" if issued else "G2 no commutation certificate"] += 1
    if broken:
        # a certificate on data that do not commute would be unsound: it must not be issued for a/b
        assert not any(c.method == "diamond-commutation" and c.child == "public.c" for c in snapshot.residuals)
    for sql in ["DELETE FROM gp WHERE id = 1", f"DELETE FROM r WHERE id <= {rng.randint(1, 4)}",
                "DELETE FROM r WHERE h = 1", "DELETE FROM a WHERE r_id = 1", "DELETE FROM b WHERE h = 2",
                "DELETE FROM r", "DELETE FROM c WHERE h = 0"]:
        _check(scratch, providers, sql, f"G2 seed={seed} broken={broken}")


# ----------------------------------------------------------------------------- G3 catalog residuals


def _catalog_residuals(rng: random.Random) -> list[str]:
    n = rng.randint(3, 10)
    ddl = [
        "CREATE TABLE p(id int PRIMARY KEY, g int NOT NULL, h int, UNIQUE (id, g))",
        # dominance: (x) -> p(id) is a sub-key of (x, y) -> p(id, g)
        "CREATE TABLE d(id int PRIMARY KEY, x int, y int, h int, "
        "FOREIGN KEY (x) REFERENCES p(id) ON DELETE CASCADE, "
        "FOREIGN KEY (x, y) REFERENCES p(id, g) ON DELETE CASCADE)",
        # shortcut diamond: r -> q -> s and r -> s, the via-edge carries r's key
        "CREATE TABLE r(id int PRIMARY KEY, h int)",
        "CREATE TABLE q(id int, r_id int NOT NULL REFERENCES r ON DELETE CASCADE, h int, PRIMARY KEY (id, r_id))",
        "CREATE TABLE s(id int PRIMARY KEY, r_id int REFERENCES r ON DELETE CASCADE, q_id int, h int, "
        "FOREIGN KEY (q_id, r_id) REFERENCES q(id, r_id) ON DELETE CASCADE)",
    ]
    for i in range(1, n + 1):
        ddl.append(f"INSERT INTO p VALUES ({i}, {i % 3}, {rng.randint(0, 3)})")
        ddl.append(f"INSERT INTO r VALUES ({i}, {rng.randint(0, 3)})")
        for j in range(rng.randint(0, 3)):
            ddl.append(f"INSERT INTO q VALUES ({j}, {i}, {rng.randint(0, 3)})")
    for k in range(1, rng.randint(5, 40)):
        x = rng.randint(1, n)
        y = "NULL" if rng.random() < 0.2 else str(x % 3)
        ddl.append(f"INSERT INTO d VALUES ({k}, {x if rng.random() > 0.1 else 'NULL'}, {y}, {rng.randint(0, 3)})")
    ddl.append("INSERT INTO s SELECT row_number() OVER (), q.r_id, CASE WHEN random() < 0.2 THEN NULL ELSE q.id END,"
               " 0 FROM q, generate_series(1, 2)")
    return ddl


@pytest.mark.parametrize("seed", range(max(1, CASES // 2)))
def test_g3_catalog_residuals(scratch, seed):
    rng = random.Random(104729 * seed)
    _reset(scratch, _catalog_residuals(rng))
    providers, snapshot = _providers(scratch)
    for cert in snapshot.residuals:
        TALLY[f"G3 residual issued: {cert.method}"] += 1
    for sql in ["DELETE FROM p WHERE id <= 3", "DELETE FROM p", "DELETE FROM p WHERE h = 1",
                "DELETE FROM r WHERE id = 2", "DELETE FROM r", "DELETE FROM q WHERE h = 0", "TRUNCATE r CASCADE"]:
        _check(scratch, providers, sql, f"G3 seed={seed}")


# ----------------------------------------------------------------------------- G4 self-references


def _forest(rng: random.Random, shape: str) -> list[str]:
    ddl = [
        "CREATE TABLE s(id int PRIMARY KEY, parent_id int, alt_id int, h int)",
        "CREATE TABLE d(id int PRIMARY KEY, s_id int REFERENCES s ON DELETE CASCADE, h int)",
    ]
    n = rng.randint(5, 120)
    rows = []
    for i in range(1, n + 1):
        if shape == "chain":  # one long chain: height n-1 (beyond the depth cap when n > cap)
            parent = i - 1 if i > 1 else None
        else:
            parent = rng.randint(1, i - 1) if i > 1 and rng.random() < 0.85 else None
        alt = rng.randint(1, i - 1) if shape == "two-edges" and i > 1 and rng.random() < 0.3 else None
        rows.append((i, parent, alt))
    for i, parent, alt in rows:
        ddl.append(f"INSERT INTO s VALUES ({i}, {parent if parent else 'NULL'}, {alt if alt else 'NULL'}, "
                   f"{rng.randint(0, 4)})")
    if shape == "data-cycle":  # the root of row n now references row n: a cycle in the data
        parent_of = {i: p for i, p, _ in rows}
        root = n
        while parent_of[root] is not None:
            root = parent_of[root]
        ddl.append(f"UPDATE s SET parent_id = {n} WHERE id = {root}")
    for k in range(1, rng.randint(1, 3 * n)):
        ddl.append(f"INSERT INTO d VALUES ({k}, {rng.randint(1, n)}, 0)")
    ddl.append("ALTER TABLE s ADD FOREIGN KEY (parent_id) REFERENCES s(id) ON DELETE CASCADE")
    if shape == "two-edges":
        ddl.append("ALTER TABLE s ADD FOREIGN KEY (alt_id) REFERENCES s(id) ON DELETE CASCADE")
    return ddl


@pytest.mark.parametrize("seed", range(max(1, CASES // 2)))
@pytest.mark.parametrize("shape", ["forest", "chain", "data-cycle", "two-edges"])
@pytest.mark.parametrize("max_depth", [4, 64])
def test_g4_self_references(scratch, seed, shape, max_depth):
    rng = random.Random(15485863 * seed + max_depth)
    _reset(scratch, _forest(rng, shape))
    providers, snapshot = _providers(scratch, max_depth=max_depth)
    TALLY[f"G4 self-closure certificate {'issued' if snapshot.self_closures else 'not issued'} ({shape})"] += 1
    if shape == "data-cycle":
        assert not snapshot.self_closures, "a data cycle must not get a subtree certificate"
    for sql in [f"DELETE FROM s WHERE id = {rng.randint(1, 5)}", f"DELETE FROM s WHERE h = {rng.randint(0, 4)}",
                f"DELETE FROM s WHERE id BETWEEN {rng.randint(1, 10)} AND {rng.randint(10, 40)}",
                "DELETE FROM s WHERE parent_id IS NULL", "DELETE FROM d WHERE h = 0"]:
        _check(scratch, providers, sql, f"G4 seed={seed} shape={shape} max_depth={max_depth}")


# ----------------------------------------------------------------------------- G5 many incoming edges


@pytest.mark.parametrize("seed", range(max(1, CASES // 4)))
def test_g5_many_incoming_edges(scratch, seed):
    rng = random.Random(32452843 * seed)
    edges = rng.randint(7, 9)  # above MAX_PERMUTATION_EDGES = 6: heuristic order
    parents = rng.randint(1, 3)
    ddl = [f"CREATE TABLE p{j}(id int PRIMARY KEY, h int)" for j in range(parents)]
    cols = [f"e{i} int REFERENCES p{i % parents} ON DELETE CASCADE" for i in range(edges)]
    ddl.append(f"CREATE TABLE c(id int PRIMARY KEY, {', '.join(cols)})")
    for j in range(parents):
        for i in range(1, 11):
            ddl.append(f"INSERT INTO p{j} VALUES ({i}, {rng.randint(0, 3)})")
    for k in range(1, rng.randint(10, 80)):
        vals = ", ".join("NULL" if rng.random() < 0.2 else str(rng.randint(1, 10)) for _ in range(edges))
        ddl.append(f"INSERT INTO c VALUES ({k}, {vals})")
    _reset(scratch, ddl)
    providers, _ = _providers(scratch)
    for sql in ["DELETE FROM p0 WHERE id <= 3", "DELETE FROM p0 WHERE h = 1", "DELETE FROM p0"]:
        _check(scratch, providers, sql, f"G5 seed={seed}")


# ----------------------------------------------------------------------------- coverage of the run


def test_zz_every_certificate_kind_was_exercised():
    """Runs last (file order).  A pass of the tests above only means something if the code paths
    of Section 4.3 were actually taken; the tally is written for the report."""
    out = ROOT / "results/theorems"
    out.mkdir(parents=True, exist_ok=True)
    (out / "cascade_paths.json").write_text(json.dumps(
        {"cases_per_generator": CASES, "tally": dict(sorted(TALLY.items())), "failures": FAILURES}, indent=2),
        encoding="utf-8")
    if TALLY["checks"] == 0:
        pytest.skip("run together with the generators above")
    methods = {k for k in TALLY if k.startswith("method:")}
    for needed in ("method:relation-fixpoint", "method:widening", "method:self-closure-certificate"):
        assert needed in methods, (needed, sorted(methods))
    assert any(k.startswith("method:diamond-commutation") for k in methods) or \
        TALLY["G2 commutation certificate issued"] > 0, sorted(methods)
    assert TALLY["certified"] > 0
