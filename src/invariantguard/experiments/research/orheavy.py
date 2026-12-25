"""E13 — OR-heavy workload for R7 (disjunction with certified overlap subtraction).

The template workloads contain few disjunctions, and on them R7 never changed a decision.
This workload isolates R7: every statement is ``DELETE``/``UPDATE ... WHERE p1 OR ... OR pk`` on
one table, with the number of disjuncts ``k`` and the *overlap structure* controlled:

``dup``          the same atom ``k`` times (total overlap; R7's tree bound recovers ``U(p1)``)
``nested``       ``a OR (a AND b1) OR (a AND b2) ...`` — every later disjunct is a subset of the first
``sliding-in``   ``c IN (v1, v2) OR c IN (v2, v3) ...`` — neighbours share one value (partial overlap)
``disjoint``     ``c = v1 OR c = v2 ...`` with distinct values (no overlap; R7 cannot help — control)
``tail-dup``     ``dup`` on a value outside the exact top-k summaries (no exact premise for the
                 overlap lower bound — control for R7's premise requirement)

``k`` ranges over 2, 4, 8, 16 and 24; 16 is ``max_disjuncts_for_overlap``, beyond which R7 falls
back to the plain sum (sound, looser).  Values are sampled from the data with a fixed seed.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Any

import psycopg

from invariantguard.experiments.research.workloads import Statement

FAMILIES = ("dup", "nested", "sliding-in", "disjoint", "tail-dup")
KS = (2, 4, 8, 16, 24)


@dataclass(frozen=True, slots=True)
class OrTarget:
    table: str
    column: str        # disjunct column
    sub_column: str    # column for the nested refinements
    num_column: str    # numeric column for nested thresholds
    top_query: str     # values with exact (top-k) frequencies
    tail_query: str    # values outside the top-k summaries
    sub_query: str
    set_clause: str    # UPDATE ... SET <set_clause>


TARGETS: dict[str, OrTarget] = {
    "se": OrTarget(
        "se.posts", "owner_user_id", "post_type_id", "score",
        "SELECT owner_user_id FROM se.posts WHERE owner_user_id IS NOT NULL "
        "GROUP BY 1 ORDER BY count(*) DESC, 1 LIMIT 200",
        "SELECT owner_user_id FROM (SELECT owner_user_id, count(*) n FROM se.posts "
        "WHERE owner_user_id IS NOT NULL GROUP BY 1 ORDER BY n DESC, 1 OFFSET 2000 LIMIT 400) s WHERE n >= 2",
        "SELECT DISTINCT post_type_id FROM se.posts ORDER BY 1",
        "score = score",
    ),
    "synthetic": OrTarget(
        "synth.items", "region", "tier", "score",
        "SELECT region FROM synth.items GROUP BY 1 ORDER BY count(*) DESC, 1 LIMIT 50",
        # bucket has ~1000 values; those past the 256 most frequent have no exact frequency
        "SELECT bucket FROM (SELECT bucket, count(*) n FROM synth.items GROUP BY 1 ORDER BY n DESC, 1 OFFSET 300) s",
        "SELECT DISTINCT tier FROM synth.items ORDER BY 1 LIMIT 20",
        "score = score",
    ),
}


def or_statements(url: str, target_name: str, seed: int, samples: int = 6) -> list[Statement]:
    t = TARGETS[target_name]
    rng = random.Random(seed)
    with psycopg.connect(url) as connection:
        def pool(query: str) -> list[Any]:
            return [r[0] for r in connection.execute(query).fetchall()]

        top, tail, subs = pool(t.top_query), pool(t.tail_query), pool(t.sub_query)
    tail_column = t.column if target_name != "synthetic" else "bucket"
    if len(top) < 25 or not tail or not subs:
        raise RuntimeError(f"{target_name}: not enough distinct values for the OR-heavy workload")

    def predicate(family: str, k: int) -> str:
        if family == "dup":
            v = rng.choice(top)
            return " OR ".join([f"{t.column} = {v}"] * k)
        if family == "tail-dup":
            v = rng.choice(tail)
            return " OR ".join([f"{tail_column} = {v}"] * k)
        if family == "nested":
            v = rng.choice(top)
            refinements = [f"({t.column} = {v} AND {t.sub_column} = {s})" for s in subs]
            refinements += [f"({t.column} = {v} AND {t.num_column} >= {x})" for x in range(0, 64)]
            return " OR ".join([f"{t.column} = {v}"] + refinements[: k - 1])
        if family == "sliding-in":
            values = rng.sample(top, k + 1)
            return " OR ".join(f"{t.column} IN ({values[i]}, {values[i + 1]})" for i in range(k))
        if family == "disjoint":
            return " OR ".join(f"{t.column} = {v}" for v in rng.sample(top, k))
        raise ValueError(family)

    out: list[Statement] = []
    for family in FAMILIES:
        for k in KS:
            for i in range(samples):
                p = predicate(family, k)
                name = f"{family}/k={k}"
                if i % 2 == 0:
                    out.append(Statement(f"DELETE FROM {t.table} WHERE {p}", "delete", name, t.table))
                else:
                    out.append(Statement(f"UPDATE {t.table} SET {t.set_clause} WHERE {p}", "update", name, t.table))
    return out
