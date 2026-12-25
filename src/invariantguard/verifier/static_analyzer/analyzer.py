from __future__ import annotations

from invariantguard.models import (
    ActionIR,
    Invariant,
    InvariantEvidence,
    OperationType,
    RelationKind,
    Verdict,
)
from invariantguard.ir.metadata import SchemaSnapshot
from invariantguard.verifier.static_analyzer.bounds import BoundProvider
from invariantguard.verifier.static_analyzer.statistics import Bound, StatisticsSnapshot


class StaticAnalyzer:
    """Sound fast path: this class can only prove SATISFIED, never VIOLATED."""

    def __init__(
        self,
        statistics: StatisticsSnapshot,
        safety_margin: float = 1.25,
        *,
        bound_provider: BoundProvider | None = None,
        schema: SchemaSnapshot | None = None,
        cascade=None,
    ) -> None:
        if safety_margin < 1.0:
            raise ValueError("safety_margin must be at least 1.0")
        self.statistics = statistics
        self.safety_margin = safety_margin
        self.bound_provider = bound_provider
        self.schema = schema or SchemaSnapshot()
        # CascadeGraph or None. Without it the scope guard is stricter, never
        # looser: an unknown cascade topology cannot license a certification.
        self.cascade = cascade

    def analyze(self, action: ActionIR, invariant: Invariant) -> InvariantEvidence:
        params = invariant.params()
        metric = params.get("static_metric")

        if params.get("sequence_cumulative"):
            return self._undecidable(
                invariant, "cumulative sequence relation requires sequential state", None
            )

        if metric == "table_row_count" and action.op_type is OperationType.UPDATE:
            return InvariantEvidence(
                invariant.invariant_id,
                Verdict.SATISFIED,
                "static",
                explanation="UPDATE cannot change table row count",
            )

        bound = (
            self.bound_provider.affected_rows_upper(action, self.schema)
            if self.bound_provider is not None
            else self.statistics.affected_rows_bound(action, self.safety_margin)
        )
        if bound is None:
            return self._undecidable(invariant, "no certified conservative upper bound", None)
        if not isinstance(bound, Bound) or not bound.certified:
            return self._undecidable(
                invariant,
                "bound provenance is uncertified; shadow execution is required",
                bound,
            )

        if metric == "affected_rows":
            maximum = params.get("max_affected_rows")
            if maximum is not None and bound.upper <= maximum:
                return InvariantEvidence(
                    invariant.invariant_id,
                    Verdict.SATISFIED,
                    "static",
                    bound=bound,
                    explanation=f"conservative affected-row upper bound {bound.upper} <= {maximum}",
                )

        if not self._bound_applies_to_invariant(action, invariant):
            return self._undecidable(
                invariant,
                "row bound is computed on the action's target relation, which is "
                "not the relation this invariant constrains; cascading effects "
                "cannot be certified statically",
                bound,
            )

        if metric == "table_row_count" and invariant.relation is RelationKind.BOUNDED_DELTA:
            if action.op_type in {OperationType.DELETE, OperationType.TRUNCATE}:
                maximum = params.get("max_decrease")
            elif action.op_type is OperationType.INSERT:
                maximum = params.get("max_increase")
            else:
                maximum = None
            if maximum is not None and bound.upper <= maximum:
                return InvariantEvidence(
                    invariant.invariant_id,
                    Verdict.SATISFIED,
                    "static",
                    bound=bound,
                    explanation=f"worst-case row-count delta {bound.upper} <= {maximum}",
                )

        return self._undecidable(
            invariant, "bound cannot prove the declared relation safe", bound
        )

    def _bound_applies_to_invariant(self, action: ActionIR, invariant: Invariant) -> bool:
        """Is the affected-row bound a bound on the relation this invariant constrains?

        ``affected_rows_upper`` bounds rows touched in the action's *target*
        relation.  An invariant declared over a different relation is not
        discharged by that number: ``DELETE FROM customers WHERE id = 101``
        touches one customer row, but a cascading foreign key may remove many
        rows from ``orders``, which is what ``orders.delete.delta`` constrains.

        Certify only when the invariant's scope is confined to the target
        relation and that relation has no cascading children.  Anything else
        escalates to shadow execution, where the real post-state is observed.
        """
        targets = {table.split(".")[-1] for table in action.write_tables}
        scope = {table.split(".")[-1] for table in invariant.scope.tables}
        if not scope or not targets:
            return False
        if not scope.issubset(targets):
            return False
        if self.cascade is not None:
            for target in targets:
                if self.cascade.edges.get(target):
                    return False
        return True

    @staticmethod
    def _undecidable(
        invariant: Invariant, reason: str, bound=None
    ) -> InvariantEvidence:
        return InvariantEvidence(
            invariant.invariant_id,
            Verdict.UNDECIDABLE,
            "static",
            bound=bound,
            explanation=reason,
        )
