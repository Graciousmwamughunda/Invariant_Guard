from invariantguard.ir import IRCompiler
from invariantguard.ir.metadata import TEST_SCHEMA
from invariantguard.models import RawAction, Verdict
from invariantguard.invariants import load_invariants
from invariantguard.verifier.static_analyzer import StaticAnalyzer, StatisticsSnapshot, TableStatistics


def test_uncertified_snapshot_cannot_satisfy() -> None:
    action = IRCompiler(TEST_SCHEMA).compile_one(RawAction("DELETE FROM customers WHERE customer_id = 1", "fixture", "t"))
    invariant = load_invariants("config/invariants/chinook_v1.yaml")[0]
    snapshot = StatisticsSnapshot(tables=(TableStatistics("public.customers", 5, 5, True),), certified=False)
    assert StaticAnalyzer(snapshot).analyze(action, invariant).verdict is Verdict.UNDECIDABLE


def test_stale_certificate_is_not_accepted() -> None:
    from invariantguard.verifier.static_analyzer import CertifiedBoundProvider, SoundStatsSnapshot

    action = IRCompiler(TEST_SCHEMA).compile_one(RawAction("DELETE FROM customers", "fixture", "t"))
    invariant = load_invariants("config/invariants/chinook_v1.yaml")[0]
    provider = CertifiedBoundProvider(SoundStatsSnapshot({"public.customers": 5}, snapshot_epoch=4, write_watermarks={"public.customers": 7}), watermark_reader=lambda _: 8)
    evidence = StaticAnalyzer(StatisticsSnapshot(), bound_provider=provider, schema=TEST_SCHEMA).analyze(action, invariant)
    assert evidence.verdict is Verdict.UNDECIDABLE


def test_certificate_without_watermark_or_reader_fails_closed() -> None:
    from invariantguard.verifier.static_analyzer import CertifiedBoundProvider, SoundStatsSnapshot

    snapshot = SoundStatsSnapshot({"public.customers": 5}, snapshot_epoch=4)
    provider = CertifiedBoundProvider(snapshot)
    assert not provider._is_valid("customers")

    snapshot = SoundStatsSnapshot(
        {"public.customers": 5},
        snapshot_epoch=4,
        write_watermarks={"public.customers": 7},
    )
    provider = CertifiedBoundProvider(snapshot)
    assert not provider._is_valid("customers")


def test_pglast_boolean_precedence_is_not_flattened() -> None:
    from invariantguard.ir import IRCompiler
    from invariantguard.models import RawAction
    from invariantguard.verifier.static_analyzer import CertifiedBoundProvider, SoundStatsSnapshot

    schema = TEST_SCHEMA.__class__(
        unique_columns=frozenset(
            {
                ("public.customers", "country"),
                ("public.customers", "account_status"),
            }
        )
    )
    action = IRCompiler(schema).compile_one(
        RawAction(
            "DELETE FROM customers WHERE country = 'US' OR account_status = 'active' AND country = 'GB'",
            "fixture",
            "precedence",
        )
    )
    snapshot = SoundStatsSnapshot(
        {"public.customers": 5},
        max_frequencies={
            ("public.customers", "country"): 1,
            ("public.customers", "account_status"): 1,
        },
        unique_columns=frozenset(
            {
                ("public.customers", "country"),
                ("public.customers", "account_status"),
            }
        ),
        write_watermarks={"public.customers": 7},
    )
    bound = CertifiedBoundProvider(snapshot, watermark_reader=lambda _: 7).affected_rows_upper(
        action, schema
    )
    assert bound.certified
    assert bound.value == 2
