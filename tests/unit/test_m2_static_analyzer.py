from pathlib import Path

from invariantguard.invariants import load_invariants
from invariantguard.ir import IRCompiler
from invariantguard.ir.metadata import TEST_SCHEMA
from invariantguard.models import RawAction, Verdict
from invariantguard.verifier.static_analyzer import (
    ColumnStatistics,
    StaticAnalyzer,
    StatisticsSnapshot,
    TableStatistics,
)


ROOT = Path(__file__).resolve().parents[2]
INVARIANT = load_invariants(ROOT / "config/invariants/chinook_v1.yaml")[0]
COMPILER = IRCompiler(TEST_SCHEMA)


def action(sql: str):
    return COMPILER.compile_one(RawAction(sql, "fixture", "trace"))


def certified_stats() -> StatisticsSnapshot:
    return StatisticsSnapshot(
        tables=(TableStatistics("public.customers", 5, 5, True),),
        columns=(
            ColumnStatistics(
                "public.customers",
                "country",
                n_distinct=3,
                conservative_selectivity_upper=0.6,
                certified_selectivity_upper=True,
            ),
        ),
        captured_at="fixture-v1",
    )


def test_unique_key_exact_upper_bound_proves_safe() -> None:
    result = StaticAnalyzer(certified_stats()).analyze(
        action("DELETE FROM customers WHERE customer_id = 1"), INVARIANT
    )
    assert result.verdict is Verdict.SATISFIED
    assert result.bound is not None and result.bound.upper == 1


def test_unconditional_exact_fixture_bound_cannot_prove_limit() -> None:
    result = StaticAnalyzer(certified_stats()).analyze(
        action("DELETE FROM customers"), INVARIANT
    )
    assert result.verdict is Verdict.UNDECIDABLE


def test_range_or_nonunique_bound_falls_back_when_too_loose() -> None:
    result = StaticAnalyzer(certified_stats()).analyze(
        action("DELETE FROM customers WHERE country = 'US'"), INVARIANT
    )
    assert result.verdict is Verdict.UNDECIDABLE


def test_uncertified_pg_stats_never_becomes_a_safety_proof() -> None:
    estimated = StatisticsSnapshot(
        tables=(TableStatistics("public.customers", 1, 1, False),),
        columns=(
            ColumnStatistics(
                "public.customers",
                "country",
                conservative_selectivity_upper=0.01,
                certified_selectivity_upper=False,
            ),
        ),
    )
    result = StaticAnalyzer(estimated).analyze(
        action("DELETE FROM customers WHERE country = 'US'"), INVARIANT
    )
    assert result.verdict is Verdict.UNDECIDABLE


def test_static_analyzer_has_no_violated_result_path() -> None:
    analyzer = StaticAnalyzer(certified_stats())
    sql_cases = [
        "DELETE FROM customers",
        "DELETE FROM customers WHERE customer_id = 1",
        "DELETE FROM customers WHERE country = 'US'",
        "DELETE FROM customers WHERE created_at > '2020-01-01'",
    ]
    verdicts = {analyzer.analyze(action(sql), INVARIANT).verdict for sql in sql_cases}
    assert Verdict.VIOLATED not in verdicts

