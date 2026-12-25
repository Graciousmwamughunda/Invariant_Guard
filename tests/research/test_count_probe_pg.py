"""Count probe (tier 2): its exact counts equal the oracle's measured changes.

The oracle (``run_oracle``) executes each statement and counts rows before and after; the
probe only reads.  Different implementations, same state.
"""

from __future__ import annotations

import random

import psycopg
import pytest

from invariantguard.experiments.research.harness import delta_invariant
from invariantguard.extensions.count_probe import Catalog, CountProbe, ProbeResult, invariant_verdict
from invariantguard.extensions.oracle import run_oracle

from .test_pessbound_pg import SCHEMA, _statements

BIG = 10**6  # cap above every table size: every count is exact


def _probe(url: str, sql: str, **kw) -> ProbeResult:
    with psycopg.connect(url) as c:
        c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        out = CountProbe(c, **kw).probe(sql)
        c.rollback()
    return out


def _actual(truth, sql: str, table: str) -> int:
    op = sql.split()[0].lower()
    if op == "update":
        return truth.rowcount
    if op == "insert":
        return truth.inserted.get(table, 0)
    return truth.deleted.get(table, 0)


EXTRA = [
    "WITH x AS (SELECT id FROM p WHERE region = 2) DELETE FROM p USING x WHERE p.id = x.id AND p.tier = 'a'",
    "DELETE FROM c AS cc USING p WHERE cc.pid = p.id AND p.region = 4",
    "UPDATE c SET amount = 0 FROM p WHERE c.pid = p.id AND p.tier = 'b'",
    "UPDATE c SET amount = 1 FROM g WHERE g.cid = c.id",  # several g rows per c row: counted once
    "DELETE FROM self WHERE id < 40",
    "DELETE FROM self WHERE id IN (SELECT parent FROM self WHERE id > 450)",
    "INSERT INTO s SELECT id + 20000, NULL FROM p WHERE tier = 'c'",
    "INSERT INTO s DEFAULT VALUES",
    "TRUNCATE c CASCADE",
    "TRUNCATE s",
    "DELETE FROM p WHERE id = 5",  # heavy parent: 40+ cascaded c rows, grandchildren in g
    "DELETE FROM g WHERE false",
]


def test_exact_counts_equal_the_oracle(scratch) -> None:
    scratch.run(SCHEMA)
    with psycopg.connect(scratch.url) as c:
        tables = [r[0] for r in c.execute(
            "SELECT schemaname || '.' || relname FROM pg_stat_user_tables").fetchall()]
    statements = _statements(random.Random(11)) + EXTRA
    exact = checked = 0
    for sql in statements:
        res = _probe(scratch.url, sql, cap=BIG, budget_ms=60_000)
        truth = run_oracle(lambda: psycopg.connect(scratch.url), sql, tables=tables)
        if res.status != "exact" or not truth.success:
            continue
        exact += 1
        assert res.complete and not res.capped
        if sql.startswith("UPDATE"):  # the row count of the target, the only metric for UPDATE
            target = "public." + sql.split()[1]
            assert res.counts[target] == truth.rowcount, (sql, res.counts, truth)
            checked += 1
            continue
        for t in tables:
            if sql.startswith("INSERT") and "ON CONFLICT" in sql:
                assert res.counts.get(t, 0) >= _actual(truth, sql, t)
            else:
                assert res.counts.get(t, 0) == _actual(truth, sql, t), (sql, t, res.counts, truth)
            checked += 1
    assert exact > 120, exact


def test_cap_stops_counting_and_decides_violation(scratch) -> None:
    scratch.run(SCHEMA)
    res = _probe(scratch.url, "DELETE FROM p WHERE id <= 2000", cap=101, budget_ms=60_000)
    assert res.status == "exact" and res.capped == {"public.p"} and res.counts["public.p"] == 101
    assert not res.complete
    assert res.verdict("public.p", 100) == "violated"
    assert res.verdict("public.p", 1000) == "undecidable"  # the cap is below 1000
    assert res.verdict("public.c", 0) == "undecidable"  # stopped before the cascade was counted
    # a cascade child that reaches the cap
    res = _probe(scratch.url, "DELETE FROM p WHERE id <= 60", cap=101, budget_ms=60_000)
    assert "public.c" in res.capped and res.verdict("public.c", 10) == "violated"


def test_set_null_children_do_not_count_and_verdicts(scratch) -> None:
    scratch.run(SCHEMA)
    res = _probe(scratch.url, "DELETE FROM p WHERE id = 1", budget_ms=60_000)
    assert res.status == "exact" and res.counts.get("public.s", 0) == 0
    assert res.verdict("public.p", 0) == "violated" and res.verdict("public.p", 1) == "satisfied"
    inv = delta_invariant("public.p", 1, "delete")
    assert invariant_verdict(res, inv, "delete") == "satisfied"
    assert invariant_verdict(res, delta_invariant("public.p", 0, "delete"), "delete") == "violated"
    up = _probe(scratch.url, "UPDATE p SET note = 'q' WHERE tier = 'a'", budget_ms=60_000)
    assert invariant_verdict(up, delta_invariant("public.p", 1000, "update"), "update") == "satisfied"
    assert invariant_verdict(up, delta_invariant("public.p", 100, "update"), "update") == "violated"


def test_upsert_is_upper_only(scratch) -> None:
    scratch.run(SCHEMA)
    res = _probe(scratch.url, "INSERT INTO s VALUES (1, 1), (99999, 2) ON CONFLICT (id) DO NOTHING",
                 budget_ms=60_000)
    assert res.upper_only and res.counts["public.s"] == 2
    assert res.verdict("public.s", 2) == "satisfied" and res.verdict("public.s", 1) == "undecidable"


@pytest.mark.parametrize("setup, sql", [
    ("", "DELETE FROM p WHERE random() < 0.5"),
    ("", "DELETE FROM p WHERE id IN (SELECT pid FROM c LIMIT 3)"),  # LIMIT + referenced target
    ("", "WITH d AS (DELETE FROM g RETURNING cid) DELETE FROM c WHERE id IN (SELECT cid FROM d)"),
    ("", "UPDATE p SET id = id + 100000 WHERE id = 3"),  # referenced key
    ("", "DELETE FROM p WHERE id = 1; DELETE FROM p WHERE id = 2"),
    ("", "SELECT 1"),
    ("", "DELETE FROM c TABLESAMPLE SYSTEM (10)"),
    ("CREATE TABLE r (id int PRIMARY KEY, pid int REFERENCES p(id));"
     "INSERT INTO r VALUES (1, 7);", "DELETE FROM p WHERE id = 7"),  # NO ACTION hit
    ("CREATE TABLE d (id int PRIMARY KEY, pid int DEFAULT 1 REFERENCES p(id) ON DELETE SET DEFAULT);"
     "INSERT INTO d VALUES (1, 7);", "DELETE FROM p WHERE id = 7"),
    ("CREATE FUNCTION f() RETURNS trigger LANGUAGE plpgsql AS $$BEGIN RETURN NULL; END$$;"
     "CREATE TRIGGER t BEFORE DELETE ON g FOR EACH ROW EXECUTE FUNCTION f();", "DELETE FROM g WHERE id < 5"),
    ("CREATE TABLE part (id int) PARTITION BY RANGE (id); CREATE TABLE part1 PARTITION OF part "
     "FOR VALUES FROM (0) TO (10);", "DELETE FROM part"),
])
def test_unsupported(scratch, setup, sql) -> None:
    scratch.run(SCHEMA + setup)
    res = _probe(scratch.url, sql, budget_ms=60_000)
    assert res.status == "unsupported", res
    assert res.verdict("public.p", 1000) == "undecidable"


def test_restrict_hit_is_unsupported_but_unreferenced_row_is_counted(scratch) -> None:
    scratch.run(SCHEMA + "CREATE TABLE r (id int PRIMARY KEY, pid int REFERENCES p(id) ON DELETE RESTRICT);"
                         "INSERT INTO r VALUES (1, 7);")
    assert _probe(scratch.url, "DELETE FROM p WHERE id = 7", budget_ms=60_000).status == "unsupported"
    assert _probe(scratch.url, "DELETE FROM p WHERE id = 8", budget_ms=60_000).status == "exact"


def test_budget_gives_timeout_and_leaves_the_transaction_usable(scratch) -> None:
    scratch.run(SCHEMA)
    with psycopg.connect(scratch.url) as c:
        probe = CountProbe(c, Catalog(c), budget_ms=5)
        res = probe.probe("DELETE FROM p WHERE id IN (SELECT a.id FROM c a, c b, c d WHERE a.id + b.id + d.id = -1)")
        assert res.status == "timeout", res
        assert c.execute("SELECT 1").fetchone() == (1,)


def test_probe_writes_nothing(scratch) -> None:
    scratch.run(SCHEMA)
    with psycopg.connect(scratch.url) as c:
        c.execute("SET TRANSACTION READ ONLY")  # a write would raise
        assert CountProbe(c, budget_ms=60_000).probe("DELETE FROM p").status == "exact"


def test_watermark_triggers_are_allowed_other_triggers_are_not(scratch) -> None:
    from invariantguard.extensions.watermarks import install_watermarks

    scratch.run(SCHEMA)
    with scratch.connect() as c:
        install_watermarks(c, ["public.p", "public.c", "public.g", "public.s"])
    assert _probe(scratch.url, "DELETE FROM p WHERE id = 3", budget_ms=60_000).status == "exact"
    # a user trigger that merely borrows the watermark name prefix is still refused
    scratch.run("CREATE FUNCTION f() RETURNS trigger LANGUAGE plpgsql AS $$BEGIN RETURN NULL; END$$;"
                "CREATE TRIGGER ig_watermark_fake BEFORE DELETE ON g FOR EACH ROW EXECUTE FUNCTION f();")
    assert _probe(scratch.url, "DELETE FROM p WHERE id = 3", budget_ms=60_000).status == "unsupported"
