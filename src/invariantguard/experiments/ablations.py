from __future__ import annotations

from invariantguard.models import InvariantEvidence, Verdict
from invariantguard.verifier.shadow_executor.executor import (
    ShadowExecutionReport,
    ShadowStepReport,
)


class ForceShadowStaticAnalyzer:
    def analyze(self, action, invariant):
        return InvariantEvidence(
            invariant.invariant_id,
            Verdict.UNDECIDABLE,
            "static-disabled",
            explanation="ablation A: static analyzer disabled",
        )


class NoShadowExecutor:
    def execute_action(self, action, invariants):
        return self.execute_sequence((action,), (invariants,))

    def execute_sequence(self, actions, invariants_per_action):
        return ShadowExecutionReport(
            tuple(
                ShadowStepReport(
                    index,
                    tuple(
                        InvariantEvidence(
                            invariant.invariant_id,
                            Verdict.UNDECIDABLE_AFTER_SHADOW,
                            "shadow-disabled",
                            explanation="ablation B: shadow executor disabled",
                        )
                        for invariant in invariants
                    ),
                    None,
                )
                for index, invariants in enumerate(invariants_per_action)
            ),
            None,
            True,
        )


def all_invariants(action, invariants):
    return tuple(invariants)

