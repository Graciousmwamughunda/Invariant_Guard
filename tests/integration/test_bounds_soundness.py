from __future__ import annotations

import os
import random

import psycopg
import pytest

from invariantguard.ir import IRCompiler
from invariantguard.ir.metadata import SchemaSnapshot
from invariantguard.models import RawAction
from invariantguard.verifier.static_analyzer import (
    CertifiedBoundProvider,
    SoundStatsSnapshot,
)


pytestmark = pytest.mark.integration

DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql://invariantguard:invariantguard_dev_only@127.0.0.1:55432/invariantguard",
)
TABLE = "public.ig_bounds_soundness"
SCHEMA = SchemaSnapshot(unique_columns=frozenset({(TABLE, "id")}))


@pytest.fixture(scope="module")
def database():
    try:
        connection = psycopg.connect(DATABASE_URL)
    except psycopg.Error as exc:
        pytest.skip(f"disposable PostgreSQL fixture unavailable: {exc}")
    with connection:
        connection.execute(f"DROP TABLE IF EXISTS {TABLE}")
        connection.execute(
            f"""
            CREATE TABLE {TABLE} (
                id INTEGER PRIMARY KEY,
                a INTEGER NOT NULL,
                b INTEGER NOT NULL,
                c INTEGER NOT NULL
            )
            """
        )
        rng = random.Random(20260827)
        rows = [(index, rng.randrange(8), rng.randrange(11), rng.randrange(13)) for index in range(1, 257)]
        with connection.cursor() as cursor:
            cursor.executemany(
                f"INSERT INTO {TABLE} (id, a, b, c) VALUES (%s, %s, %s, %s)",
                rows,
            )
        yield connection
        connection.execute(f"DROP TABLE IF EXISTS {TABLE}")


def _snapshot(connection) -> SoundStatsSnapshot:
    row_count = connection.execute(f"SELECT COUNT(*) FROM {TABLE}").fetchone()[0]
    max_frequencies = {}
    for column in ("a", "b", "c"):
        max_frequencies[(TABLE, column)] = connection.execute(
            f'SELECT MAX(freq) FROM (SELECT COUNT(*) AS freq FROM {TABLE} GROUP BY "{column}") values_by_column'
        ).fetchone()[0]
    watermark = connection.execute("SELECT txid_current()::bigint").fetchone()[0]
    return SoundStatsSnapshot(
        table_rows={TABLE: int(row_count)},
        max_frequencies={key: int(value) for key, value in max_frequencies.items()},
        unique_columns=frozenset({(TABLE, "id")}),
        write_watermarks={TABLE: int(watermark)},
        snapshot_epoch=1,
    )


def _predicates() -> list[str]:
    rng = random.Random(99173)
    predicates: list[str] = []
    for index in range(1200):
        a, b, c = (rng.randrange(limit) for limit in (8, 11, 13))
        if index % 6 == 0:
            predicates.append(f"a = {a}")
        elif index % 6 == 1:
            predicates.append(f"b IN ({b}, {b + 1}, {b + 2})")
        elif index % 6 == 2:
            predicates.append(f"(a = {a} AND b = {b})")
        elif index % 6 == 3:
            predicates.append(f"a = {a} OR b = {b} AND c = {c}")
        elif index % 6 == 4:
            predicates.append(f"(a = {a} OR b = {b}) AND c = {c}")
        else:
            predicates.append(f"(a = {a} AND b = {b}) OR (b = {b + 1} AND c = {c})")
    return predicates


def test_certified_bounds_dominate_true_counts_for_random_predicates(database) -> None:
    snapshot = _snapshot(database)
    provider = CertifiedBoundProvider(
        snapshot,
        watermark_reader=lambda table: snapshot.write_watermarks.get(table),
    )
    compiler = IRCompiler(SCHEMA)

    for index, predicate in enumerate(_predicates()):
        action = compiler.compile_one(
            RawAction(
                f"DELETE FROM {TABLE} WHERE {predicate}",
                DATABASE_URL,
                f"bounds-soundness-{index}",
            )
        )
        true_count = database.execute(
            f"SELECT COUNT(*) FROM {TABLE} WHERE {predicate}"
        ).fetchone()[0]
        bound = provider.affected_rows_upper(action, SCHEMA)
        if bound.certified:
            assert true_count <= bound.value, {
                "case": index,
                "predicate": predicate,
                "true_count": true_count,
                "bound": bound,
            }


def test_boolean_precedence_is_parsed_as_a_real_tree(database) -> None:
    snapshot = _snapshot(database)
    provider = CertifiedBoundProvider(
        snapshot,
        watermark_reader=lambda table: snapshot.write_watermarks.get(table),
    )
    compiler = IRCompiler(SCHEMA)
    predicate = "a = 1 OR b = 2 AND c = 3"
    action = compiler.compile_one(
        RawAction(f"DELETE FROM {TABLE} WHERE {predicate}", DATABASE_URL, "precedence")
    )
    bound = provider.affected_rows_upper(action, SCHEMA)
    assert bound.certified
    assert bound.value != 1
    true_count = database.execute(
        f"SELECT COUNT(*) FROM {TABLE} WHERE {predicate}"
    ).fetchone()[0]
    assert true_count <= bound.value
