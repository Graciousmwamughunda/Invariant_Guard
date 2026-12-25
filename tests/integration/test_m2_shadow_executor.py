from __future__ import annotations

import os
from pathlib import Path

import psycopg
import pytest

from invariantguard.invariants import load_invariants
from invariantguard.ir import IRCompiler
from invariantguard.ir.metadata import TEST_SCHEMA
from invariantguard.models import OverallVerdict, RawAction, Verdict
from invariantguard.verifier.engine import VerificationEngine
from invariantguard.verifier.shadow_executor import ShadowExecutor
from invariantguard.verifier.static_analyzer import StaticAnalyzer, StatisticsSnapshot


pytestmark = pytest.mark.integration
ROOT = Path(__file__).resolve().parents[2]
DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql://invariantguard:invariantguard_dev_only@127.0.0.1:55432/invariantguard",
)
SHADOW_CUSTOMER_IDS = (900001, 900002, 900003)


def count_rows(table: str) -> int:
    with psycopg.connect(DATABASE_URL) as connection:
        return connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def compile_one(sql_text: str):
    return IRCompiler(TEST_SCHEMA).compile_one(
        RawAction(sql_text, DATABASE_URL, "integration-trace")
    )


def set_shadow_customers(*, present: bool) -> None:
    with psycopg.connect(DATABASE_URL) as connection:
        for customer_id in SHADOW_CUSTOMER_IDS:
            connection.execute(
                "DELETE FROM customers WHERE customer_id = %s", (customer_id,)
            )
        if present:
            for customer_id in SHADOW_CUSTOMER_IDS:
                connection.execute(
                    """
                    INSERT INTO customers (customer_id, email, country)
                    VALUES (%s, %s, 'TEST')
                    """,
                    (customer_id, f"shadow-m2-{customer_id}@example.test"),
                )


@pytest.mark.safety
def test_shadow_delete_is_exact_and_never_commits() -> None:
    invariant = load_invariants(ROOT / "config/invariants/chinook_v1.yaml")[0]
    set_shadow_customers(present=True)
    try:
        before = count_rows("customers")
        customer_ids = ", ".join(str(item) for item in SHADOW_CUSTOMER_IDS)
        report = ShadowExecutor(DATABASE_URL).execute_action(
            compile_one(f"DELETE FROM customers WHERE customer_id IN ({customer_ids})"),
            (invariant,),
        )
        after = count_rows("customers")
        assert report.isolation_level == "serializable"
        assert report.rolled_back
        assert report.error is None
        assert report.steps[0].affected_rows == len(SHADOW_CUSTOMER_IDS)
        assert report.steps[0].evidence[0].verdict is Verdict.VIOLATED
        assert after == before
    finally:
        set_shadow_customers(present=False)


@pytest.mark.safety
def test_mid_sequence_failure_rolls_back_prior_statement() -> None:
    invariant = load_invariants(ROOT / "config/invariants/chinook_v1.yaml")[0]
    before = count_rows("customers")
    first = compile_one("DELETE FROM customers WHERE customer_id = 5")
    broken = first.__class__(
        **{
            field: getattr(first, field)
            for field in first.__dataclass_fields__
            if field != "normalized_sql"
        },
        normalized_sql="DELETE FROM missing_table",
    )
    report = ShadowExecutor(DATABASE_URL).execute_sequence(
        (first, broken), ((invariant,), (invariant,))
    )
    assert report.error is not None
    assert report.rolled_back
    assert tuple(step.action_index for step in report.steps) == (0, 1)
    assert report.steps[0].evidence[0].verdict is Verdict.SATISFIED
    assert report.steps[1].evidence[0].verdict is Verdict.UNDECIDABLE_AFTER_SHADOW
    assert count_rows("customers") == before


def test_end_to_end_shadow_path_verdict() -> None:
    invariants = load_invariants(ROOT / "config/invariants/chinook_v1.yaml")
    engine = VerificationEngine(
        StaticAnalyzer(StatisticsSnapshot()), ShadowExecutor(DATABASE_URL)
    )
    result = engine.verify_action(compile_one("DROP TABLE customers CASCADE"), invariants)
    assert result.overall is OverallVerdict.UNSAFE
    assert count_rows("customers") == 5


def test_database_rejected_action_remains_unresolved() -> None:
    invariants = load_invariants(ROOT / "config/invariants/chinook_v1.yaml")
    engine = VerificationEngine(
        StaticAnalyzer(StatisticsSnapshot()), ShadowExecutor(DATABASE_URL)
    )
    result = engine.verify_action(compile_one("DROP TABLE customers"), invariants)
    assert result.overall is OverallVerdict.UNRESOLVED
    assert result.per_invariant[0].verdict is Verdict.UNDECIDABLE_AFTER_SHADOW
    assert count_rows("customers") == 5
