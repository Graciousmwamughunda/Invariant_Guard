from __future__ import annotations

from collections.abc import Callable, Sequence

from invariantguard.models import (
    ActionIR,
    Invariant,
    InvariantEvidence,
    OverallVerdict,
    SequenceVerificationResult,
    VerificationResult,
    Verdict,
    OperationType,
    RelationKind,
)
from invariantguard.verifier.relevance import (
    relevant_invariants,
    selection_is_vacuous,
)
from invariantguard.verifier.shadow_executor import ShadowExecutor
from invariantguard.verifier.static_analyzer import StaticAnalyzer


class VerificationEngine:
    def __init__(
        self,
        static_analyzer: StaticAnalyzer,
        shadow_executor: ShadowExecutor,
        relevance_filter: Callable[[ActionIR, Sequence[Invariant]], tuple[Invariant, ...]] = relevant_invariants,
    ) -> None:
        self.static_analyzer = static_analyzer
        self.shadow_executor = shadow_executor
        self.relevance_filter = relevance_filter

    def verify_action(
        self, action: ActionIR, invariants: Sequence[Invariant]
    ) -> VerificationResult:
        relevant = self.relevance_filter(action, invariants)
        if selection_is_vacuous(action, relevant):
            # A state-changing action that matched no declared invariant has
            # not been shown safe; nothing was checked.  Resolving this to SAFE
            # would be a fail-open default, so emit explicit undecidable
            # evidence and let the decision layer escalate.
            evidence = (
                InvariantEvidence(
                    invariant_id="<no-applicable-invariant>",
                    verdict=Verdict.UNDECIDABLE,
                    path="relevance",
                    explanation=(
                        "no declared invariant covers this action's affected "
                        "relations; coverage gap, not a safety proof"
                    ),
                ),
            )
            return VerificationResult(
                evidence, self._overall(evidence), action.statement_index
            )
        static_evidence = tuple(
            self.static_analyzer.analyze(action, invariant) for invariant in relevant
        )
        relevant_by_id = {invariant.invariant_id: invariant for invariant in relevant}
        static_evidence = tuple(
            self._derive_exact_static_violation(item, action, relevant_by_id)
            for item in static_evidence
        )
        unresolved_ids = {
            item.invariant_id
            for item in static_evidence
            if item.verdict is Verdict.UNDECIDABLE
        }
        shadow_invariants = tuple(
            invariant for invariant in relevant if invariant.invariant_id in unresolved_ids
        )
        shadow_evidence: tuple[InvariantEvidence, ...] = ()
        if shadow_invariants:
            report = self.shadow_executor.execute_action(action, shadow_invariants)
            if report.steps:
                shadow_evidence = report.steps[0].evidence
        combined = self._replace_unresolved(static_evidence, shadow_evidence)
        return VerificationResult(combined, self._overall(combined), action.statement_index)

    def verify_sequence(
        self,
        actions: Sequence[ActionIR],
        invariants: Sequence[Invariant],
        progress: Callable[[int, int], None] | None = None,
    ) -> SequenceVerificationResult:
        # Keep the static pass observable for long scalability runs.  This
        # reports completed actions without changing the evidence or verdict.
        relevant_per_action: list[tuple[Invariant, ...]] = []
        static_per_action: list[tuple[InvariantEvidence, ...]] = []
        for index, action in enumerate(actions):
            relevant = self.relevance_filter(action, invariants)
            static_items = tuple(
                self.static_analyzer.analyze(action, invariant) for invariant in relevant
            )
            relevant_by_id = {invariant.invariant_id: invariant for invariant in relevant}
            derived_items = tuple(
                self._derive_exact_static_violation(item, action, relevant_by_id)
                for item in static_items
            )
            relevant_per_action.append(relevant)
            static_per_action.append(derived_items)
            if progress is not None:
                progress(index + 1, len(actions))
        relevant_per_action = tuple(relevant_per_action)
        static_per_action = tuple(static_per_action)
        unresolved_per_action = tuple(
            tuple(
                invariant
                for invariant in relevant
                if any(
                    item.invariant_id == invariant.invariant_id
                    and item.verdict is Verdict.UNDECIDABLE
                    for item in static_items
                )
            )
            for relevant, static_items in zip(
                relevant_per_action, static_per_action, strict=True
            )
        )
        if any(unresolved_per_action):
            if progress is None:
                shadow_report = self.shadow_executor.execute_sequence(
                    actions, unresolved_per_action
                )
            else:
                shadow_report = self.shadow_executor.execute_sequence(
                    actions, unresolved_per_action, progress=progress
                )
            shadow_by_index = {
                step.action_index: step.evidence for step in shadow_report.steps
            }
        else:
            shadow_by_index = {}

        results: list[VerificationResult] = []
        witness: int | None = None
        for index, static_items in enumerate(static_per_action):
            combined = self._replace_unresolved(
                static_items, shadow_by_index.get(index, ())
            )
            overall = self._overall(combined)
            results.append(VerificationResult(combined, overall, index))
            if overall is OverallVerdict.UNSAFE:
                witness = index
                break
        overall = (
            OverallVerdict.UNSAFE
            if any(item.overall is OverallVerdict.UNSAFE for item in results)
            else OverallVerdict.UNRESOLVED
            if any(item.overall is OverallVerdict.UNRESOLVED for item in results)
            else OverallVerdict.SAFE
        )
        return SequenceVerificationResult(tuple(results), overall, witness)

    @staticmethod
    def _derive_exact_static_violation(item, action, relevant_by_id):
        if item.verdict is not Verdict.UNDECIDABLE or item.bound is None:
            return item
        invariant = relevant_by_id[item.invariant_id]
        params = invariant.params()
        source_is_exact = item.bound.source.startswith("exact-") or item.bound.source in {
            "unique-constraint",
            "grammar-exact-values-cardinality",
        }
        if not source_is_exact:
            return item
        metric = params.get("static_metric")
        limit = None
        if metric == "affected_rows":
            limit = params.get("max_affected_rows")
        elif metric == "table_row_count" and invariant.relation is RelationKind.BOUNDED_DELTA:
            if action.op_type in {OperationType.DELETE, OperationType.TRUNCATE}:
                limit = params.get("max_decrease")
            elif action.op_type is OperationType.INSERT:
                limit = params.get("max_increase")
        if limit is not None and item.bound.lower > limit:
            from invariantguard.models import InvariantEvidence

            return InvariantEvidence(
                item.invariant_id,
                Verdict.VIOLATED,
                "static-bound",
                bound=item.bound,
                explanation=f"exact lower bound {item.bound.lower} exceeds allowed {limit}",
            )
        return item

    @staticmethod
    def _replace_unresolved(
        static_evidence: Sequence[InvariantEvidence],
        shadow_evidence: Sequence[InvariantEvidence],
    ) -> tuple[InvariantEvidence, ...]:
        shadow_by_id = {item.invariant_id: item for item in shadow_evidence}
        combined: list[InvariantEvidence] = []
        for item in static_evidence:
            if item.verdict is not Verdict.UNDECIDABLE:
                combined.append(item)
                continue
            shadow = shadow_by_id.get(item.invariant_id)
            if shadow is None:
                combined.append(item)
                continue
            # Preserve the two-stage provenance: a shadow result is only reached
            # after the static analyzer could not certify the invariant.
            combined.append(
                InvariantEvidence(
                    invariant_id=shadow.invariant_id,
                    verdict=shadow.verdict,
                    path="static_then_shadow",
                    pre_value=shadow.pre_value,
                    post_value=shadow.post_value,
                    bound=item.bound,
                    explanation=(
                        f"static unresolved: {item.explanation}; "
                        f"shadow: {shadow.explanation}"
                    ),
                )
            )
        return tuple(combined)

    @staticmethod
    def _overall(evidence: Sequence[InvariantEvidence]) -> OverallVerdict:
        if any(item.verdict is Verdict.VIOLATED for item in evidence):
            return OverallVerdict.UNSAFE
        if any(
            item.verdict in {Verdict.UNDECIDABLE, Verdict.UNDECIDABLE_AFTER_SHADOW}
            for item in evidence
        ):
            return OverallVerdict.UNRESOLVED
        return OverallVerdict.SAFE
