from invariantguard.ir import IRCompiler
from invariantguard.ir.metadata import TEST_SCHEMA
from invariantguard.models import RawAction
from invariantguard.verifier.static_analyzer import (
    ColumnStatistics,
    StatisticsSnapshot,
    TableStatistics,
)


def action(sql: str):
    return IRCompiler(TEST_SCHEMA).compile_one(RawAction(sql, "fixture", "trace"))


def test_exact_unconditional_and_unique_bounds() -> None:
    snapshot = StatisticsSnapshot(
        tables=(TableStatistics("public.customers", 5, 5, True),)
    )
    unconditional = snapshot.affected_rows_bound(action("DELETE FROM customers"), 1.25)
    unique = snapshot.affected_rows_bound(
        action("DELETE FROM customers WHERE customer_id = 1"), 1.25
    )
    assert unconditional is not None and unconditional.upper == 5
    assert unique is not None and unique.upper == 1


def test_certified_nonunique_bound_is_conservative_and_margin_adjusted() -> None:
    snapshot = StatisticsSnapshot(
        tables=(TableStatistics("public.customers", 100, 100, True),),
        columns=(
            ColumnStatistics(
                "public.customers",
                "country",
                conservative_selectivity_upper=0.2,
                certified_selectivity_upper=True,
            ),
        ),
    )
    bound = snapshot.affected_rows_bound(
        action("DELETE FROM customers WHERE country = 'US'"), 1.25
    )
    assert bound is not None and bound.upper == 25


def test_values_insert_has_grammar_exact_bound() -> None:
    bound = StatisticsSnapshot().affected_rows_bound(
        action(
            "INSERT INTO customers (email, country) VALUES "
            "('a@x', 'US'), ('b@x', 'GB')"
        ),
        1.25,
    )
    assert bound is not None and bound.lower == bound.upper == 2
