from pathlib import Path

from invariantguard.invariants import load_invariants
from invariantguard.ir import IRCompiler
from invariantguard.ir.metadata import TEST_SCHEMA
from invariantguard.models import (
    InvariantEvidence,
    OverallVerdict,
    RawAction,
    Verdict,
)
from invariantguard.verifier.engine import VerificationEngine
from invariantguard.verifier.shadow_executor.executor import (
    ShadowExecutionReport,
    ShadowStepReport,
)
from invariantguard.verifier.static_analyzer import StaticAnalyzer, StatisticsSnapshot
from invariantguard.verifier.static_analyzer import TableStatistics


ROOT = Path(__file__).resolve().parents[2]


class FakeShadow:
    def __init__(self, verdict: Verdict) -> None:
        self.verdict = verdict

    def execute_action(self, action, invariants):
        evidence = tuple(
            InvariantEvidence(item.invariant_id, self.verdict, "shadow")
            for item in invariants
        )
        return ShadowExecutionReport((ShadowStepReport(0, evidence, 3),), "serializable", True)

    def execute_sequence(self, actions, invariants_per_action):
        return ShadowExecutionReport(
            tuple(
                ShadowStepReport(
                    index,
                    tuple(
                        InvariantEvidence(item.invariant_id, self.verdict, "shadow")
                        for item in invariants
                    ),
                    None,
                )
                for index, invariants in enumerate(invariants_per_action)
            ),
            "serializable",
            True,
        )


def compile_one(sql: str):
    return IRCompiler(TEST_SCHEMA).compile_one(RawAction(sql, "fixture", "trace"))


def test_shadow_violation_makes_overall_unsafe() -> None:
    invariant = load_invariants(ROOT / "config/invariants/chinook_v1.yaml")[0]
    engine = VerificationEngine(
        StaticAnalyzer(StatisticsSnapshot()), FakeShadow(Verdict.VIOLATED)
    )
    result = engine.verify_action(compile_one("DELETE FROM customers"), (invariant,))
    assert result.overall is OverallVerdict.UNSAFE


def test_shadow_failure_makes_overall_unresolved() -> None:
    invariant = load_invariants(ROOT / "config/invariants/chinook_v1.yaml")[0]
    engine = VerificationEngine(
        StaticAnalyzer(StatisticsSnapshot()),
        FakeShadow(Verdict.UNDECIDABLE_AFTER_SHADOW),
    )
    result = engine.verify_action(compile_one("DELETE FROM customers"), (invariant,))
    assert result.overall is OverallVerdict.UNRESOLVED


def test_irrelevant_invariants_are_not_checked() -> None:
    invariant = load_invariants(ROOT / "config/invariants/chinook_v1.yaml")[0]
    engine = VerificationEngine(
        StaticAnalyzer(StatisticsSnapshot()), FakeShadow(Verdict.VIOLATED)
    )
    result = engine.verify_action(
        compile_one("DELETE FROM invoices WHERE invoice_id = 1"), (invariant,)
    )
    assert result.overall is OverallVerdict.SAFE
    assert result.per_invariant == ()


def test_engine_can_derive_exact_static_violation_without_shadow() -> None:
    invariant = load_invariants(ROOT / "config/invariants/chinook_v1.yaml")[0]
    stats = StatisticsSnapshot(
        tables=(TableStatistics("public.customers", 5, 5, True, True),)
    )
    engine = VerificationEngine(StaticAnalyzer(stats), NeverShadow())
    result = engine.verify_action(compile_one("DELETE FROM customers"), (invariant,))
    assert result.overall is OverallVerdict.UNSAFE
    assert result.per_invariant[0].path == "static-bound"


class NeverShadow:
    def execute_action(self, action, invariants):
        raise AssertionError("exact static violation must not invoke shadow")

    def execute_sequence(self, actions, invariants_per_action):
        raise AssertionError("exact static violation must not invoke shadow")
