import pytest

from invariantguard.decision.controller import ThresholdConfig, decide
from invariantguard.decision.risk import RiskScorer
from invariantguard.models import (
    InvariantEvidence,
    OverallVerdict,
    RiskResult,
    VerificationResult,
    Verdict,
)


def verification(overall, verdict=Verdict.SATISFIED):
    return VerificationResult(
        (InvariantEvidence("inv", verdict, "test"),), overall
    )


def test_threshold_misconfiguration_is_rejected_at_startup() -> None:
    with pytest.raises(ValueError):
        ThresholdConfig(escalate=80, block=20)
    with pytest.raises(ValueError):
        ThresholdConfig(escalate=-1, block=20)
    with pytest.raises(ValueError):
        ThresholdConfig(escalate=20, block=101)


def test_unsafe_low_severity_can_escalate_but_never_pass() -> None:
    result = decide(
        verification(OverallVerdict.UNSAFE, Verdict.VIOLATED),
        RiskResult(10, ("inv",)),
        "trace",
        ThresholdConfig(30, 70),
    )
    assert result.decision.value == "ESCALATE"


def test_high_severity_violation_blocks() -> None:
    result = decide(
        verification(OverallVerdict.UNSAFE, Verdict.VIOLATED),
        RiskResult(80, ("inv",)),
        "trace",
        ThresholdConfig(30, 70),
    )
    assert result.decision.value == "BLOCK"


def test_unresolved_always_escalates_even_with_low_score() -> None:
    result = decide(
        verification(OverallVerdict.UNRESOLVED, Verdict.UNDECIDABLE_AFTER_SHADOW),
        RiskResult(1, ("inv",)),
        "trace",
        ThresholdConfig(30, 70),
    )
    assert result.decision.value == "ESCALATE"


def test_risk_is_severity_weighted_and_capped() -> None:
    inv = type("InvariantLike", (), {"invariant_id": "inv", "severity": 10})()
    result = RiskScorer().score(
        verification(OverallVerdict.UNSAFE, Verdict.VIOLATED), (inv,)
    )
    assert result.score == 100
    assert result.contributing_invariants == ("inv",)

