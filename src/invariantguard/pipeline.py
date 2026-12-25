from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from uuid import uuid4

from invariantguard.decision.controller import ThresholdConfig, decide
from invariantguard.decision.risk import RiskScorer
from invariantguard.extraction.adapters import ActionAdapter, MalformedActionError
from invariantguard.ir.compiler import IRCompiler, SQLCompilationError, UnsupportedActionError
from invariantguard.logging.audit import DecisionLogger, decision_record
from invariantguard.models import (
    ActionIR,
    Decision,
    InvariantEvidence,
    OperationType,
    PredicateClass,
    OverallVerdict,
    PipelineResult,
    RawAction,
    RiskResult,
    SequenceVerificationResult,
    VerificationResult,
    Verdict,
)
from invariantguard.verifier.engine import VerificationEngine


class VerificationPipeline:
    def __init__(
        self,
        adapter: ActionAdapter,
        compiler: IRCompiler,
        engine: VerificationEngine,
        invariants: Sequence,
        thresholds: ThresholdConfig,
        logger: DecisionLogger | None = None,
    ) -> None:
        self.adapter = adapter
        self.compiler = compiler
        self.engine = engine
        self.invariants = tuple(invariants)
        self.thresholds = thresholds
        self.logger = logger

    def decide(self, payload: object) -> PipelineResult:
        trace_id = self._payload_trace(payload)
        try:
            raw_action = self.adapter.extract(payload)
            trace_id = raw_action.agent_trace_id
            actions = self.compiler.compile(raw_action)
            if any(action.op_type is OperationType.UNKNOWN for action in actions):
                raise UnsupportedActionError(
                    "valid SQL uses an operation outside the supported v1 action set"
                )
            sequence = self.engine.verify_sequence(actions, self.invariants)
            all_evidence = tuple(
                evidence
                for item in sequence.per_action
                for evidence in item.per_invariant
            )
            verification = VerificationResult(
                all_evidence,
                sequence.overall,
                sequence.witness_action_index or 0,
            )
            risk = RiskScorer().score(verification, self.invariants)
            result = decide(verification, risk, trace_id, self.thresholds)
            pipeline_result = PipelineResult(raw_action, actions, sequence, result)
            self._log(pipeline_result)
            return pipeline_result
        except (MalformedActionError, SQLCompilationError, ValueError) as exc:
            raw_action = self._fallback_raw_action(payload, trace_id)
            action = ActionIR(
                op_type=OperationType.UNKNOWN,
                target_table=None,
                target_tables=frozenset(),
                write_columns=frozenset(),
                predicate_class=PredicateClass.UNKNOWN,
                read_tables=frozenset(),
                normalized_sql=raw_action.sql_text,
            )
            evidence = InvariantEvidence(
                "system.malformed_action", Verdict.VIOLATED, "extraction", explanation=str(exc)
            )
            verification = VerificationResult((evidence,), OverallVerdict.UNSAFE)
            risk = RiskResult(100.0, ("system.malformed_action",))
            result = decide(verification, risk, trace_id, self.thresholds)
            pipeline_result = PipelineResult(
                raw_action,
                (action,),
                SequenceVerificationResult((verification,), OverallVerdict.UNSAFE, 0),
                result,
            )
            error_code = (
                "UNSUPPORTED_ACTION"
                if isinstance(exc, UnsupportedActionError)
                else "MALFORMED_ACTION"
            )
            self._log(pipeline_result, error_code=error_code)
            return pipeline_result

    def _log(self, result: PipelineResult, error_code: str | None = None) -> None:
        if self.logger is not None:
            self.logger.log(
                decision_record(
                    result.raw_action,
                    result.actions,
                    result.decision,
                    error_code=error_code,
                )
            )

    @staticmethod
    def _payload_trace(payload: object) -> str:
        if isinstance(payload, dict):
            value = payload.get("agent_trace_id", payload.get("trace_id"))
            if isinstance(value, str) and value:
                return value
        return f"malformed-{uuid4()}"

    @staticmethod
    def _fallback_raw_action(payload: object, trace_id: str) -> RawAction:
        sql_text = "<unparseable payload>"
        target = "unknown"
        if isinstance(payload, dict):
            candidate = payload.get("sql_text", payload.get("sql", payload.get("query")))
            if isinstance(candidate, str) and candidate:
                sql_text = candidate
            candidate_target = payload.get("connection_target")
            if isinstance(candidate_target, str) and candidate_target:
                target = candidate_target
        return RawAction(sql_text, target, trace_id)
