"""E16 — scalability in schema structure (not data size; data size is E5/E6).

Generated schemas in schema ``st`` (each configuration rebuilds the database), ``N`` rows per table:

``depth``    chain ``t0 <- t1 <- ... <- tD`` (``ti.p`` references ``t(i-1)`` ON DELETE CASCADE,
             one-to-one), D in {1, 2, 4, 8, 16, 32, 64}; statements delete from ``t0``.  The
             original relevance filter and the ``fixed`` path-sum stop at 8 levels.
``fanout``   parent ``p`` with F child tables ``c1..cF`` (CASCADE), F in {1, 2, 4, 8, 16, 32, 64}.
``cycle``    a schema-level FK cycle of length L in {1, 2, 4, 8}: ``ai.nxt`` references
             ``a((i+1) mod L)`` ON DELETE CASCADE; for L = 1 a self-referencing forest
             (``nxt = id / 4``).  Data is acyclic (the last link is NULL); statements delete from
             ``a(L-1)`` so the cascade walks the whole cycle once.
``preds``    ``w(id, c0..c7)``, statements with n in {1, 2, 4, 8, 16, 32, 64} atoms joined by AND
             (half) or OR (half).

Every configuration runs through the real-data harness (exact oracle, every ablation, decisions
for K in {0, 1, 10, 100, 1000} on every reachable relation).  A *relevance probe* additionally
checks the pipeline entry point (``verify_sequence``) with two invariants: the root may lose
1000 rows (holds), the deepest relation may lose 0 (violated by every successful delete).
"""

from __future__ import annotations

import random
from typing import Any

import psycopg

from invariantguard.experiments.research.harness import delta_invariant
from invariantguard.experiments.research.workloads import Statement, Workload
from invariantguard.extensions.oracle import run_oracle
from invariantguard.models import RawAction

N = 2000
SIZES = {"depth": (1, 2, 4, 8, 16, 32, 64), "fanout": (1, 2, 4, 8, 16, 32, 64), "cycle": (1, 2, 4, 8),
         "preds": (1, 2, 4, 8, 16, 32, 64)}


def _run(url: str, statements: list[str]) -> None:
    with psycopg.connect(url, autocommit=True) as c:
        for s in statements:
            c.execute(s)


def build(url: str, kind: str, size: int) -> tuple[list[str], str, str]:
    """Create the schema; return (tables, root table, deepest table)."""
    ddl = ["DROP SCHEMA IF EXISTS st CASCADE", "CREATE SCHEMA st"]
    if kind == "depth":
        ddl.append(f"CREATE TABLE st.t0(id int PRIMARY KEY, v int NOT NULL)")
        ddl.append(f"INSERT INTO st.t0 SELECT g, g % 50 FROM generate_series(1, {N}) g")
        for i in range(1, size + 1):
            ddl.append(f"CREATE TABLE st.t{i}(id int PRIMARY KEY, p int REFERENCES st.t{i - 1} ON DELETE CASCADE, v int)")
            ddl.append(f"INSERT INTO st.t{i} SELECT g, g, g % 50 FROM generate_series(1, {N}) g")
            ddl.append(f"CREATE INDEX ON st.t{i}(p)")
        tables, root, deep = [f"st.t{i}" for i in range(size + 1)], "st.t0", f"st.t{size}"
    elif kind == "fanout":
        ddl.append(f"CREATE TABLE st.p(id int PRIMARY KEY, v int NOT NULL)")
        ddl.append(f"INSERT INTO st.p SELECT g, g % 50 FROM generate_series(1, {N}) g")
        for i in range(1, size + 1):
            ddl.append(f"CREATE TABLE st.c{i}(id int PRIMARY KEY, p int REFERENCES st.p ON DELETE CASCADE, v int)")
            ddl.append(f"INSERT INTO st.c{i} SELECT g, g, g % 50 FROM generate_series(1, {N}) g")
            ddl.append(f"CREATE INDEX ON st.c{i}(p)")
        tables, root, deep = ["st.p"] + [f"st.c{i}" for i in range(1, size + 1)], "st.p", f"st.c{size}"
    elif kind == "cycle":
        if size == 1:
            ddl.append("CREATE TABLE st.a0(id int PRIMARY KEY, nxt int REFERENCES st.a0 ON DELETE CASCADE, v int)")
            ddl.append(f"INSERT INTO st.a0 SELECT g, CASE WHEN g < 4 THEN NULL ELSE g / 4 END, g % 50 "
                       f"FROM generate_series(1, {N}) g")
            ddl.append("CREATE INDEX ON st.a0(nxt)")
            tables, root, deep = ["st.a0"], "st.a0", "st.a0"
        else:
            for i in range(size):
                ddl.append(f"CREATE TABLE st.a{i}(id int PRIMARY KEY, nxt int, v int)")
                last = i == size - 1
                ddl.append(f"INSERT INTO st.a{i} SELECT g, {'NULL' if last else 'g'}, g % 50 FROM generate_series(1, {N}) g")
            for i in range(size):
                ddl.append(f"ALTER TABLE st.a{i} ADD FOREIGN KEY (nxt) REFERENCES st.a{(i + 1) % size} ON DELETE CASCADE")
                ddl.append(f"CREATE INDEX ON st.a{i}(nxt)")
            tables, root, deep = [f"st.a{i}" for i in range(size)], f"st.a{size - 1}", "st.a0"
    elif kind == "preds":
        cols = ", ".join(f"c{j} int" for j in range(8))
        vals = ", ".join(f"(g * {p}) % 50" for p in (7, 11, 13, 17, 19, 23, 29, 31))
        ddl.append(f"CREATE TABLE st.w(id int PRIMARY KEY, {cols})")
        ddl.append(f"INSERT INTO st.w SELECT g, {vals} FROM generate_series(1, {10 * N}) g")
        tables, root, deep = ["st.w"], "st.w", "st.w"
    else:
        raise ValueError(kind)
    ddl.append("ANALYZE")
    _run(url, ddl)
    return tables, root, deep


def statements(kind: str, size: int, root: str, seed: int, count: int = 20) -> list[Statement]:
    rng = random.Random(seed)
    out = []
    for i in range(count):
        if kind == "preds":
            joiner = " AND " if i % 2 == 0 else " OR "
            atoms = [f"c{j % 8} = {rng.randrange(50)}" for j in range(size)]
            out.append(Statement(f"DELETE FROM {root} WHERE {joiner.join(atoms)}", "delete",
                                 f"{'and' if i % 2 == 0 else 'or'}", root))
            continue
        k = rng.randint(1, N - 10)
        if i % 4 in (0, 1):
            sql, fam = f"DELETE FROM {root} WHERE id = {k}", "key"
        elif i % 4 == 2:
            sql, fam = f"DELETE FROM {root} WHERE id BETWEEN {k} AND {k + 9}", "range"
        else:
            sql, fam = f"DELETE FROM {root} WHERE v = {rng.randrange(50)}", "value"
        out.append(Statement(sql, "delete", fam, root))
    return out


def workload(url: str, kind: str, size: int, seed: int) -> tuple[Workload, str, str]:
    tables, root, deep = build(url, kind, size)
    stmts = statements(kind, size, root, seed)
    return Workload(f"{kind}-{size}", "synthetic-structure", url, tables, stmts, seed,
                    {"experiment": "E16", "kind": kind, "size": size, "root": root, "deepest": deep}), root, deep


def relevance_probe(url: str, stacks: dict[str, Any], wl: Workload, root: str, deep: str) -> list[dict[str, Any]]:
    """Pipeline-level check: does an invariant on the deepest relation get checked at all?"""
    if root == deep:
        return []
    rows = []
    invariants = [delta_invariant(root, 1000, "delete"), delta_invariant(deep, 0, "delete")]
    for index, st in enumerate(wl.statements):
        truth = run_oracle(lambda: psycopg.connect(url), st.sql, tables=[root, deep])
        violated = truth.success and truth.deleted.get(deep, 0) > 0
        for ablation, stack in stacks.items():
            if stack.reader is not None:
                stack.reader.refresh()
            actions = stack.compiler.compile(RawAction(st.sql, url, "e16"))
            result = stack.engine.verify_sequence(actions, invariants)
            checked = any(e.invariant_id == invariants[1].invariant_id
                          for item in result.per_action for e in item.per_invariant)
            rows.append({"kind": "probe", "workload": wl.name, "index": index, "ablation": ablation,
                         "verdict": result.overall.value, "truth_violated": violated, "deep_checked": checked})
    return rows
