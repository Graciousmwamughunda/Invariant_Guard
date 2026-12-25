from __future__ import annotations

from collections.abc import Iterable

from invariantguard.models import Invariant, OverallVerdict, RiskResult, VerificationResult, Verdict


class RiskScorer:
    """Deterministic 0-100 score; severity controls BLOCK vs ESCALATE."""

    def score(
        self,
        verification: VerificationResult,
        invariants: Iterable[Invariant],
    ) -> RiskResult:
        severities = {item.invariant_id: item.severity for item in invariants}
        total = 0.0
        contributors: list[str] = []
        for evidence in verification.per_invariant:
            severity = severities.get(evidence.invariant_id, 10)
            if evidence.verdict is Verdict.VIOLATED:
                contribution = severity * 10.0
            elif evidence.verdict is Verdict.UNDECIDABLE_AFTER_SHADOW:
                contribution = severity * 5.0
            elif evidence.verdict is Verdict.UNDECIDABLE:
                contribution = severity * 4.0
            else:
                contribution = 0.0
            if contribution:
                total += contribution
                contributors.append(evidence.invariant_id)

        if verification.overall is OverallVerdict.UNSAFE and not contributors:
            total = 100.0
        return RiskResult(min(100.0, total), tuple(contributors))

