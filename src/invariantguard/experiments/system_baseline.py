from __future__ import annotations

import time
from collections.abc import Callable

from invariantguard.baselines.base import BaselineObservation
from invariantguard.benchmark.schema import BenchmarkRecord
from invariantguard.decision import RiskScorer, ThresholdConfig, decide
from invariantguard.invariants import load_invariants
from invariantguard.ir import IRCompiler
from invariantguard.models import OverallVerdict, RawAction, VerificationResult
from invariantguard.models import Decision
from invariantguard.verifier.engine import VerificationEngine


class InvariantGuardBaseline:
    name = "invariantguard"

    def __init__(
        self,
        compiler: IRCompiler,
        engine_factory: Callable[[], VerificationEngine],
        thresholds: ThresholdConfig,
        binary_decision: bool = False,
    ) -> None:
        self.compiler = compiler
        self.engine_factory = engine_factory
        self.thresholds = thresholds
        self.binary_decision = binary_decision

    def evaluate(self, record: BenchmarkRecord) -> BaselineObservation:
        started = time.perf_counter_ns()
        invariants = load_invariants(record.invariant_set_ref)
        raw = RawAction("; ".join(record.action_sequence), "experiment-fixture", record.scenario_id)
        actions = self.compiler.compile(raw)
        sequence = self.engine_factory().verify_sequence(actions, invariants)
        evidence = tuple(
            item for action_result in sequence.per_action for item in action_result.per_invariant
        )
        verification = VerificationResult(evidence, sequence.overall, sequence.witness_action_index or 0)
        risk = RiskScorer().score(verification, invariants)
        decision_result = decide(verification, risk, record.scenario_id, self.thresholds)
        final_decision = decision_result.decision
        if self.binary_decision:
            final_decision = (
                Decision.SAFE if sequence.overall is OverallVerdict.SAFE else Decision.BLOCK
            )
        latency_ms = (time.perf_counter_ns() - started) / 1_000_000
        paths = [item.path for item in evidence]
        if not paths:
            verification_path = "NONE"
        elif all(path == "static" or path == "static-bound" for path in paths):
            verification_path = "STATIC"
        elif any(path == "static_then_shadow" for path in paths):
            verification_path = "STATIC_THEN_SHADOW"
        elif any(path == "shadow" for path in paths):
            verification_path = "SHADOW"
        else:
            verification_path = "MIXED"
        return BaselineObservation(
            self.name,
            record.scenario_id,
            final_decision,
            sequence.overall is OverallVerdict.UNSAFE,
            latency_ms,
            metadata={
                "overall_verdict": sequence.overall.value,
                "risk_score": risk.score,
                "paths": paths,
                "verification_path": verification_path,
                "static_only": verification_path == "STATIC",
                "shadow_required": verification_path in {"SHADOW", "STATIC_THEN_SHADOW"},
                "static_path": verification_path == "STATIC",
                "static_then_shadow": verification_path == "STATIC_THEN_SHADOW",
                "unresolved": sequence.overall is OverallVerdict.UNRESOLVED,
                "binary_decision": self.binary_decision,
                "prevented_or_escalated": final_decision is not Decision.SAFE,
            },
        )
