"""Generated adversarial soundness tests against the exact PostgreSQL oracle.

For random data (skewed, correlated, NULL-heavy) and random predicate trees,
every certified upper bound must be >= the true affected-row count and every
certified lower bound must be <= it (for statements that succeed), in every
ablation configuration.  Random foreign-key graphs (self references, diamonds,
composite keys, SET NULL / RESTRICT edges) exercise R8.
"""

from __future__ import annotations

import random
from decimal import Decimal

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from invariantguard.extensions.config import ExtensionConfig, SummaryConfig
from tests.research.conftest import ALL_EXTENDED

pytestmark = [pytest.mark.integration, pytest.mark.safety]

COLUMNS = {"a": "int", "b": "int", "c": "int", "s": "text", "flag": "bool", "k1": "int", "k2": "int"}
WORDS = ["x", "y", "z", "w", "Ab", "ab"]


def _literal(column: str, rng: random.Random) -> str:
    kind = COLUMNS[column]
    roll = rng.random()
    if roll < 0.04:
        return "NULL"
    if kind == "int":
        if roll < 0.12:
            return str(Decimal(rng.randint(-2, 14)) + Decimal("0.5"))
        return str(rng.randint(-2, 14))
    if kind == "text":
        return "'" + rng.choice(WORDS) + "'"
    return rng.choice(["true", "false"])


def _atom(rng: random.Random) -> str:
    column = rng.choice(list(COLUMNS))
    kind = COLUMNS[column]
    choice = rng.random()
    if choice < 0.12:
        return f"{column} IS {'NOT ' if rng.random() < 0.5 else ''}NULL"
    if choice < 0.30:
        values = ", ".join(_literal(column, rng) for _ in range(rng.randint(1, 4)))
        return f"{column} {'NOT ' if rng.random() < 0.25 else ''}IN ({values})"
    if kind == "int":
        op = rng.choice(["=", "=", "<>", "<", "<=", ">", ">="])
        if choice > 0.95:
            return f"{column} BETWEEN {rng.randint(-1, 6)} AND {rng.randint(3, 14)}"
    else:
        op = rng.choice(["=", "=", "<>"])
    if rng.random() < 0.1:
        return f"{_literal(column, rng)} {op} {column}"
    return f"{column} {op} {_literal(column, rng)}"


def _predicate(rng: random.Random, depth: int = 0) -> str:
    roll = rng.random()
    if depth >= 3 or roll < 0.35:
        return _atom(rng)
    if roll < 0.45:
        return f"NOT ({_predicate(rng, depth + 1)})"
    if roll < 0.50:
        return "id IN (SELECT id FROM t WHERE a = 1)"  # opaque sub-query
    op = " AND " if roll < 0.75 else " OR "
    parts = [_predicate(rng, depth + 1) for _ in range(rng.randint(2, 4))]
    if rng.random() < 0.2:
        parts.append(parts[0])  # identical disjunct / conjunct
    return "(" + op.join(parts) + ")"


def _populate(scratch, seed: int, rows: int) -> None:
    rng = random.Random(seed)
    values = []
    correlated = rng.random() < 0.6
    for i in range(1, rows + 1):
        a = None if rng.random() < 0.15 else min(int(rng.paretovariate(1.1)), 12)
        b = None if rng.random() < 0.1 else ((a or 0) * 2 % 13 if correlated else rng.randint(0, 12))
        c = rng.randint(0, 9)
        s = None if rng.random() < 0.2 else rng.choice(WORDS)
        flag = None if rng.random() < 0.1 else rng.random() < 0.3
        values.append(
            f"({i}, {'NULL' if a is None else a}, {'NULL' if b is None else b}, {c}, "
            f"{'NULL' if s is None else repr(s)}, {'NULL' if flag is None else flag}, {i // 3}, {i % 3})"
        )
    scratch.run(
        "DROP SCHEMA public CASCADE; CREATE SCHEMA public;"
        "CREATE TABLE t(id int PRIMARY KEY, a int, b int, c int, s text, flag bool, k1 int, k2 int, UNIQUE (k1, k2));"
        "CREATE INDEX t_ab ON t(a, b);"
        "CREATE UNIQUE INDEX t_partial ON t(c) WHERE c > 100;"
        + (f"INSERT INTO t VALUES {', '.join(values)};" if values else "")
    )


CONFIG = ExtensionConfig(summaries=SummaryConfig(topk=6, histogram_buckets=5, joint_topk=8,
                                                 joint_pairs=(("t", "a", "s"), ("t", "c", "flag"))))


@settings(max_examples=60, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(seed=st.integers(0, 10_000_000), rows=st.integers(0, 60))
def test_single_table_predicates_are_sound(scratch, seed, rows):
    _populate(scratch, seed, rows)
    snapshot = scratch.snapshot(CONFIG)
    providers = {name: scratch.extended(name, snapshot, CONFIG) for name in ALL_EXTENDED}
    rng = random.Random(seed ^ 0x5EED)
    for _ in range(8):
        predicate = _predicate(rng)
        for template, op in (("DELETE FROM t WHERE {}", "delete"), ("UPDATE t SET c = c WHERE {}", "update")):
            sql = template.format(predicate)
            truth = scratch.oracle(sql)
            for name, provider in providers.items():
                bound = provider.bound_sql(sql)
                if not truth.success:
                    continue
                actual = truth.total_affected(op)
                if bound.certified:
                    assert bound.value >= actual, (name, sql, bound.value, actual, bound.methods)
                if bound.lower_certified:
                    assert bound.lower_value <= actual, (name, sql, bound.lower_value, actual, bound.methods)


def _random_fk_schema(rng: random.Random) -> tuple[list[str], list[str]]:
    """Up to five tables; edges only from lower to higher index plus self loops."""
    n = rng.randint(2, 5)
    ddl = []
    tables = [f"r{i}" for i in range(n)]
    edges: list[tuple[int, int, str, bool]] = []
    for child in range(n):
        columns = ["id int PRIMARY KEY", "g int NOT NULL", "h int"]
        constraints = ["UNIQUE (id, g)"]
        for parent in range(child + 1):
            if parent == child and rng.random() > 0.3:
                continue
            for k in range(rng.choice([0, 1, 1, 2])):
                action = rng.choice(["CASCADE", "CASCADE", "CASCADE", "SET NULL", "RESTRICT", "NO ACTION"])
                composite = parent != child and rng.random() < 0.3
                col = f"f{parent}_{k}"
                if composite:
                    columns += [f"{col} int", f"{col}g int"]
                    constraints.append(
                        f"FOREIGN KEY ({col}, {col}g) REFERENCES r{parent}(id, g) ON DELETE {action}"
                    )
                else:
                    columns.append(f"{col} int")
                    constraints.append(f"FOREIGN KEY ({col}) REFERENCES r{parent}(id) ON DELETE {action}")
                edges.append((parent, child, col, composite))
        ddl.append(f"CREATE TABLE r{child}({', '.join(columns + constraints)})")
    inserts = []
    sizes = [rng.randint(1, 12) for _ in range(n)]
    for child in range(n):
        child_edges = [e for e in edges if e[1] == child]
        cols = ["id", "g", "h"]
        for _, _, col, composite in child_edges:
            cols += [col, f"{col}g"] if composite else [col]
        for row in range(1, sizes[child] + 1):
            vals = [str(row), str(row % 3), str(rng.randint(0, 4))]
            for parent, _, col, composite in child_edges:
                limit = sizes[parent] if parent != child else row - 1
                ref = rng.randint(1, limit) if limit >= 1 and rng.random() < 0.85 else None
                if composite:
                    vals += ["NULL", "NULL"] if ref is None else [str(ref), str(ref % 3)]
                else:
                    vals.append("NULL" if ref is None else str(ref))
            inserts.append(f"INSERT INTO r{child}({', '.join(cols)}) VALUES ({', '.join(vals)})")
    return ddl + inserts, tables


@settings(max_examples=50, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(seed=st.integers(0, 10_000_000))
def test_random_cascade_graphs_are_sound(scratch, seed):
    rng = random.Random(seed)
    statements, tables = _random_fk_schema(rng)
    scratch.run("DROP SCHEMA public CASCADE; CREATE SCHEMA public;" + ";".join(statements))
    config = ExtensionConfig(cascade_depth_cap=3, max_cascade_paths=40)
    snapshot = scratch.snapshot(config)
    providers = {name: scratch.extended(name, snapshot, config) for name in ALL_EXTENDED}
    for _ in range(6):
        table = rng.choice(tables[:2])
        predicate = rng.choice([
            f"id = {rng.randint(1, 6)}", f"id <= {rng.randint(1, 8)}", f"h = {rng.randint(0, 4)}",
            f"g IN ({rng.randint(0, 2)}, {rng.randint(0, 2)})", "true", f"id > {rng.randint(0, 5)} OR h = 1",
        ])
        sql = f"DELETE FROM {table} WHERE {predicate}"
        truth = scratch.oracle(sql)
        for name, provider in providers.items():
            bound = provider.bound_sql(sql)
            if not truth.success:
                continue
            actual = truth.total_deleted
            if bound.certified:
                assert bound.value >= actual, (name, sql, bound.value, actual, bound.methods)
                for relation, deleted in truth.deleted.items():
                    upper = bound.relation_upper(relation)
                    assert upper is not None and upper >= deleted, (name, sql, relation, upper, deleted)
            if bound.lower_certified:
                assert bound.lower_value <= actual, (name, sql, bound.lower_value, actual)
                for relation, lower in bound.per_relation_lower:
                    assert lower <= truth.deleted.get(relation, 0), (name, sql, relation, lower)
