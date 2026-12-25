from pathlib import Path

from invariantguard.decision.controller import ThresholdConfig
from invariantguard.extraction.adapters import GenericAdapter
from invariantguard.invariants import load_invariants
from invariantguard.ir import IRCompiler
from invariantguard.ir.metadata import TEST_SCHEMA
from invariantguard.models import Decision, Verdict
from invariantguard.pipeline import VerificationPipeline
from invariantguard.verifier.engine import VerificationEngine
from invariantguard.verifier.shadow_executor.executor import ShadowExecutionReport, ShadowStepReport
from invariantguard.verifier.static_analyzer import StaticAnalyzer, StatisticsSnapshot


ROOT = Path(__file__).resolve().parents[2]


class NeverCalledShadow:
    def execute_action(self, action, invariants):
        raise AssertionError("not expected")

    def execute_sequence(self, actions, invariants_per_action):
        raise AssertionError("not expected")


def pipeline():
    invariants = load_invariants(ROOT / "config/invariants/chinook_v1.yaml")
    return VerificationPipeline(
        GenericAdapter(),
        IRCompiler(TEST_SCHEMA),
        VerificationEngine(StaticAnalyzer(StatisticsSnapshot()), NeverCalledShadow()),
        invariants,
        ThresholdConfig(),
    )


def test_malformed_action_is_blocked_and_explained() -> None:
    result = pipeline().decide({"sql": "UPDTE", "connection_target": "fixture", "trace_id": "x"})
    assert result.decision.decision is Decision.BLOCK
    assert result.decision.risk.contributing_invariants == ("system.malformed_action",)
    assert result.decision.verification.per_invariant[0].verdict is Verdict.VIOLATED


def test_irrelevant_action_is_safe_without_shadow() -> None:
    result = pipeline().decide(
        {
            "sql": "UPDATE albums SET title = 'new title' WHERE album_id = 1",
            "connection_target": "fixture",
            "trace_id": "x",
        }
    )
    assert result.decision.decision is Decision.SAFE


def test_unsupported_write_and_data_modifying_cte_are_blocked() -> None:
    for sql in (
        "GRANT SELECT ON customers TO PUBLIC",
        "WITH removed AS (DELETE FROM customers RETURNING customer_id) SELECT * FROM removed",
    ):
        result = pipeline().decide(
            {"sql": sql, "connection_target": "fixture", "trace_id": "unsupported"}
        )
        assert result.decision.decision is Decision.BLOCK
