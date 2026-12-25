#!/usr/bin/env python3
"""Experiment 9 - bound quality, at a sample size that can support a claim.

The previous run measured three actions and reported zero estimate
under-predictions, which is not evidence either way.  This builds a workload
where PostgreSQL's optimizer is known to be weak - correlated columns, skewed
value distributions and multi-column conjunctions - executes every predicate to
obtain the true row count, and compares three providers against it.

    python scripts/run_experiment9_bound_quality.py \
        --output artifacts/results/experiment9_bound_quality.json
"""

from __future__ import annotations

import argparse
import json
import os
import random
import sys
from pathlib import Path

import psycopg

from invariantguard.experiments.bound_quality import (
    measure_bound_quality,
    summarize_bound_quality,
)
from invariantguard.ir import IRCompiler
from invariantguard.ir.metadata import SchemaSnapshot
from invariantguard.models import RawAction
from invariantguard.verifier.static_analyzer import (
    CertifiedBoundProvider,
    EstimateBoundProvider,
    ExactScanBoundProvider,
    PostgresStatisticsLoader,
    SoundStatsSnapshot,
)

TABLE = "public.ig_bound_quality"
ROWS = 20_000


def build_table(connection, seed: int) -> None:
    rng = random.Random(seed)
    connection.execute(f"DROP TABLE IF EXISTS {TABLE}")
    connection.execute(
        f"""
        CREATE TABLE {TABLE} (
            id       INTEGER PRIMARY KEY,
            region   INTEGER NOT NULL,
            city     INTEGER NOT NULL,   -- correlated with region
            tier     INTEGER NOT NULL,   -- heavily skewed
            bucket   INTEGER NOT NULL,   -- uniform
            status   INTEGER NOT NULL
        )
        """
    )
    rows = []
    for identifier in range(1, ROWS + 1):
        region = rng.randrange(10)
        # city is a deterministic function of region: the optimizer assumes
        # independence between the two and under-counts conjunctions badly.
        city = region * 10 + rng.randrange(3)
        # tier follows a steep Zipf-like skew.
        tier = min(int(rng.paretovariate(1.2)), 40)
        rows.append((identifier, region, city, tier, rng.randrange(50), rng.randrange(4)))
    connection.executemany(
        f"INSERT INTO {TABLE} (id, region, city, tier, bucket, status) "
        "VALUES (%s, %s, %s, %s, %s, %s)",
        rows,
    )
    connection.commit()
    connection.execute("ANALYZE")


def sound_snapshot(connection) -> SoundStatsSnapshot:
    row_count = connection.execute(f"SELECT COUNT(*) FROM {TABLE}").fetchone()[0]
    frequencies: dict[tuple[str, str], int] = {}
    for column in ("region", "city", "tier", "bucket", "status", "id"):
        frequencies[(TABLE, column)] = connection.execute(
            f'SELECT COALESCE(MAX(freq), 0) FROM '
            f'(SELECT COUNT(*) AS freq FROM {TABLE} GROUP BY "{column}") counts'
        ).fetchone()[0]
    watermark = connection.execute("SELECT txid_current()::bigint").fetchone()[0]
    return SoundStatsSnapshot(
        table_rows={TABLE: int(row_count)},
        max_frequencies={key: int(value) for key, value in frequencies.items()},
        unique_columns=frozenset({(TABLE, "id")}),
        write_watermarks={TABLE: int(watermark)},
        snapshot_epoch=1,
    )


def predicates(seed: int, count: int) -> list[str]:
    rng = random.Random(seed)
    out: list[str] = []
    while len(out) < count:
        region = rng.randrange(10)
        city = region * 10 + rng.randrange(3)
        tier = rng.randrange(1, 12)
        bucket = rng.randrange(50)
        status = rng.randrange(4)
        out.extend(
            [
                # correlated conjunction - the classic independence-assumption trap
                f"region = {region} AND city = {city}",
                f"region = {region} AND city = {city} AND status = {status}",
                # skewed single-column equality
                f"tier = {tier}",
                f"tier = 1 AND status = {status}",
                # uniform, should be easy for the optimizer
                f"bucket = {bucket}",
                # disjunction
                f"region = {region} OR tier = {tier}",
                # precedence mix
                f"region = {region} OR city = {city} AND status = {status}",
                f"(region = {region} OR bucket = {bucket}) AND status = {status}",
                # unique
                f"id = {rng.randrange(1, ROWS + 1)}",
                # IN list
                f"tier IN ({tier}, {tier + 1}, {tier + 2})",
            ]
        )
    return out[:count]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="artifacts/results/experiment9_bound_quality.json")
    parser.add_argument("--rows-output", default="artifacts/results/experiment9_bound_quality.jsonl")
    parser.add_argument("--count", type=int, default=800)
    parser.add_argument("--seed", type=int, default=1729)
    args = parser.parse_args()

    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        print("DATABASE_URL is required", file=sys.stderr)
        return 2

    schema = SchemaSnapshot(unique_columns=frozenset({(TABLE, "id")}))
    compiler = IRCompiler(schema)

    with psycopg.connect(database_url, autocommit=True) as connection:
        build_table(connection, args.seed)
        snapshot = sound_snapshot(connection)
        estimates = PostgresStatisticsLoader().load(connection)

        certified = CertifiedBoundProvider(
            snapshot, watermark_reader=lambda table: snapshot.write_watermarks.get(table)
        )
        exact = ExactScanBoundProvider(database_url)
        estimate = EstimateBoundProvider(estimates)

        actions, truths = [], []
        for index, predicate in enumerate(predicates(args.seed, args.count)):
            sql = f"DELETE FROM {TABLE} WHERE {predicate}"
            try:
                action = compiler.compile_one(RawAction(sql, "e9", f"e9-{index}"))
            except Exception:
                continue
            true_count = connection.execute(
                f"SELECT COUNT(*) FROM {TABLE} WHERE {predicate}"
            ).fetchone()[0]
            actions.append(action)
            truths.append(int(true_count))

        rows = measure_bound_quality(actions, truths, schema, certified, exact, estimate)

    summary = summarize_bound_quality(rows)
    summary["seed"] = args.seed
    summary["table_rows"] = ROWS

    # Any certified under-prediction is a soundness failure, not a metric.
    if summary["certified_soundness_violations"]:
        offenders = [row for row in rows if row["certified_underprediction"]]
        print("CERTIFIED BOUND UNSOUND - stop and fix bounds.py", file=sys.stderr)
        for row in offenders[:5]:
            print(f"  {row['action']}  true={row['true_affected_rows']} "
                  f"bound={row['certified_bound']}", file=sys.stderr)

    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    Path(args.output).write_text(json.dumps(summary, indent=1, sort_keys=True) + "\n")
    Path(args.rows_output).write_text(
        "".join(json.dumps(row, sort_keys=True) + "\n" for row in rows)
    )
    print(json.dumps(summary, indent=1, sort_keys=True))
    return 1 if summary["certified_soundness_violations"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
