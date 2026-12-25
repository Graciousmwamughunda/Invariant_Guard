"""The pessimistic-bound baseline never under-estimates (randomised statements vs. the exact oracle)."""

from __future__ import annotations

import random

import psycopg

from invariantguard.experiments.research.pessbound import Bounder, build_stats
from invariantguard.extensions.oracle import run_oracle

SCHEMA = """
CREATE TABLE p (id int PRIMARY KEY, region int, tier text, d date, ts timestamp, score numeric(6,2), flag boolean,
                code char(4), note text);
CREATE TABLE c (id int PRIMARY KEY, pid int REFERENCES p(id) ON DELETE CASCADE, kind int, amount numeric);
CREATE TABLE g (id int PRIMARY KEY, cid int REFERENCES c(id) ON DELETE CASCADE);
CREATE TABLE s (id int PRIMARY KEY, pid int REFERENCES p(id) ON DELETE SET NULL);
CREATE TABLE self (id int PRIMARY KEY, parent int REFERENCES self(id) ON DELETE CASCADE);
INSERT INTO p SELECT i, i % 7, (ARRAY['a','b','c','d'])[1 + i % 4], DATE '2024-01-01' + (i % 400),
       TIMESTAMP '2024-01-01' + i * INTERVAL '3 hours', ((i * 37) % 1000) / 10.0,
       i % 5 = 0, lpad((i % 50)::text, 3, '0'), repeat('x', i % 3)
  FROM generate_series(1, 3000) i;
UPDATE p SET region = NULL WHERE id % 13 = 0;
INSERT INTO c SELECT i, 1 + (i * 7) % 3000, i % 11, i % 97 FROM generate_series(1, 6000) i;
UPDATE c SET pid = 5 WHERE id <= 40;  -- one heavy parent
INSERT INTO g SELECT i, 1 + i % 6000 FROM generate_series(1, 4000) i;
INSERT INTO s SELECT i, 1 + i % 3000 FROM generate_series(1, 1000) i;
INSERT INTO self SELECT i, CASE WHEN i > 1 THEN i / 2 END FROM generate_series(1, 500) i;
"""


def _statements(rng: random.Random) -> list[str]:
    preds = [
        lambda: f"region = {rng.randint(0, 7)}",
        lambda: f"region IN ({rng.randint(0, 6)}, {rng.randint(0, 6)})",
        lambda: "region IS NULL",
        lambda: "region IS NOT NULL",
        lambda: f"id = {rng.randint(1, 3100)}",
        lambda: f"id < {rng.randint(1, 3100)}",
        lambda: f"id >= {rng.randint(1, 3100)}",
        lambda: f"id BETWEEN {rng.randint(1, 1500)} AND {rng.randint(1500, 3100)}",
        lambda: f"tier = '{rng.choice('abcde')}'",
        lambda: f"d < DATE '2024-01-01' + {rng.randint(0, 420)}",
        lambda: f"d >= '2024-{rng.randint(1, 12):02d}-15'",
        lambda: f"ts > CURRENT_DATE - INTERVAL '{rng.randint(100, 1200)} days'",
        lambda: f"ts <= DATE '2024-{rng.randint(1, 12):02d}-01'",
        lambda: f"score > {rng.uniform(0, 100):.3f}",
        lambda: f"score = {rng.randint(0, 99)}.{rng.randint(0, 9)}",
        lambda: "flag",
        lambda: "NOT flag",
        lambda: f"code = '{rng.randint(0, 60):03d}'",
        lambda: f"code = '{rng.randint(0, 60):03d} '",
        lambda: f"id IN (SELECT pid FROM c WHERE kind = {rng.randint(0, 11)})",
        lambda: f"id IN (SELECT pid FROM c WHERE amount < {rng.randint(0, 100)} LIMIT {rng.randint(1, 50)})",
        lambda: "id = (SELECT max(pid) FROM c)",
        lambda: f"note LIKE 'x%'",
        lambda: f"region <> {rng.randint(0, 6)}",
        lambda: f"id > 2.5 * {rng.randint(1, 1200)}",
        lambda: f"region > {rng.randint(0, 6)}.5",
    ]
    out = []
    for _ in range(160):
        parts = [rng.choice(preds)() for _ in range(rng.randint(1, 3))]
        glue = rng.choice([" AND ", " OR "])
        where = glue.join(f"({p})" for p in parts)
        op = rng.random()
        if op < 0.55:
            out.append(f"DELETE FROM p WHERE {where}")
        elif op < 0.8:
            out.append(f"UPDATE p SET note = 'y' WHERE {where}")
        elif op < 0.9:
            out.append(f"DELETE FROM c WHERE kind = {rng.randint(0, 11)} OR id IN (SELECT id FROM g LIMIT 3)")
        else:
            out.append(f"DELETE FROM self WHERE id = {rng.randint(1, 500)}")
    out += ["DELETE FROM p", "INSERT INTO s VALUES (5001, 1), (5002, 2)",
            "INSERT INTO s SELECT id + 10000, id FROM p WHERE region = 3", "TRUNCATE g"]
    return out


def test_bound_is_never_below_the_truth(scratch) -> None:
    scratch.run(SCHEMA)
    stats = build_stats(scratch.url, ["public"], log=lambda *_: None)
    tables = list(stats.tables)
    rng = random.Random(7)
    checked = bounded = 0
    with psycopg.connect(scratch.url, autocommit=True) as c:
        bounder = Bounder(stats, c)
        for sql in _statements(rng):
            bounds = bounder.bounds(sql)
            truth = run_oracle(lambda: psycopg.connect(scratch.url), sql, tables=tables)
            if not truth.success:
                continue
            checked += 1
            if bounds is None:
                continue
            bounded += 1
            op = sql.split()[0].lower()
            for t in tables:
                if op == "update":
                    actual = truth.rowcount
                elif op == "insert":
                    actual = truth.inserted.get(t, 0)
                else:
                    actual = truth.deleted.get(t, 0)
                assert bounds.get(t, 0) >= actual, (sql, t, bounds.get(t, 0), actual)
    print(f'checked {checked}, bounded {bounded}')
    assert checked > 120 and bounded > 100, (checked, bounded)


def test_bound_is_exact_on_simple_predicates(scratch) -> None:
    scratch.run(SCHEMA)
    stats = build_stats(scratch.url, ["public"], log=lambda *_: None)
    with psycopg.connect(scratch.url, autocommit=True) as c:
        b = Bounder(stats, c)
        assert b.bounds("DELETE FROM p WHERE id = 17")["public.p"] == 1
        assert b.bounds("DELETE FROM p WHERE region IS NULL")["public.p"] == 3000 // 13
        assert b.bounds("UPDATE p SET note = 'z' WHERE tier = 'a'")["public.p"] == 750
        # cascade: the heavy parent 5 has 40+ children, so the fan-out bound is >= 40
        assert b.bounds("DELETE FROM p WHERE id = 1")["public.c"] >= 40
        assert b.bounds("DELETE FROM p WHERE id = 1").get("public.s", 0) == 0  # SET NULL keeps the rows
        assert b.bounds("SELECT 1") is None
