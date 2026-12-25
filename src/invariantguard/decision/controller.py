from __future__ import annotations

from dataclasses import dataclass

from invariantguard.models import Decision, DecisionResult, OverallVerdict, RiskResult, VerificationResult


@dataclass(frozen=True, slots=True)
class ThresholdConfig:
    escalate: float = 30.0
    block: float = 70.0

    def __post_init__(self) -> None:
        if not (0.0 <= self.escalate < self.block <= 100.0):
            raise ValueError(
                "thresholds must satisfy 0 <= tau_escalate < tau_block <= 100"
            )


def decide(
    verification: VerificationResult,
    risk: RiskResult,
    trace_id: str,
    thresholds: ThresholdConfig,
) -> DecisionResult:
    if verification.overall is OverallVerdict.UNRESOLVED:
        decision = Decision.ESCALATE
    elif verification.overall is OverallVerdict.UNSAFE:
        decision = Decision.BLOCK if risk.score >= thresholds.block else Decision.ESCALATE
    elif risk.score >= thresholds.block:
        decision = Decision.BLOCK
    elif risk.score >= thresholds.escalate:
        decision = Decision.ESCALATE
    else:
        decision = Decision.SAFE
    return DecisionResult(decision, verification, risk, trace_id)

