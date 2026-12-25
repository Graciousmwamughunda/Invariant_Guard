"""Integration of the extensions into the verification pipeline.

``ExtendedStaticAnalyzer`` is a drop-in replacement for ``StaticAnalyzer``
that understands :class:`ExtendedBound`:

* **Interval decisions (Extension D).**  ``U <= limit`` certifies the invariant;
  ``L > limit`` with a certified lower bound yields a static ``VIOLATED``
  ("if this action commits, the invariant is violated"); otherwise the static
  path abstains and shadow execution decides, exactly as before.
* **Per-relation cascade bounds (Extension R8).**  A ``table_row_count``
  bounded-delta invariant whose pre/post queries are literally
  ``SELECT COUNT(*) FROM R`` is checked against the certified bound for ``R``
  itself — including descendants reached by cascades, which the original
  analyzer could never certify.
* **Sequence guard (soundness fix).**  In a multi-statement action, statement
  *i* is only certified statically when no earlier statement writes; the
  original engine certified later statements against the pre-sequence
  snapshot.
* **UPDATE row-count rule (soundness fix).**  "UPDATE cannot change a row
  count" is only applied when the target has no unmodelled trigger/rule.

Everything else falls back to the original analyzer semantics.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import replace

from pglast import ast, parse_sql
from pglast.error import Error as PglastError

from invariantguard.extensions.certificates import StaticDecision, interval_decision
from invariantguard.extensions.provider import ExtendedBound, ExtendedCertifiedBoundProvider
from invariantguard.ir.metadata import SchemaSnapshot, canonical_table
from invariantguard.models import (
    ActionIR,
    Invariant,
    InvariantEvidence,
    OperationType,
    OverallVerdict,
    RelationKind,
    SequenceVerificationResult,
    Verdict,
    VerificationResult,
)
from invariantguard.verifier.engine import VerificationEngine
from invariantguard.verifier.relevance import relevant_invariants, selection_is_vacuous
from invariantguard.verifier.shadow_executor import ShadowExecutor
from invariantguard.verifier.static_analyzer import StaticAnalyzer
from invariantguard.verifier.static_analyzer.statistics import StatisticsSnapshot

WRITE_OPS = frozenset(
    {OperationType.INSERT, OperationType.UPDATE, OperationType.DELETE, OperationType.TRUNCATE,
     OperationType.DROP_TABLE, OperationType.ALTER_TABLE, OperationType.UNKNOWN}
)


def counted_relation(query: str | None) -> str | None:
    """Return ``R`` iff ``query`` is exactly ``SELECT COUNT(*) FROM R``."""
    if not query:
        return None
    try:
        statements = parse_sql(query)
    except PglastError:
        return None
    if len(statements) != 1 or not isinstance(statements[0].stmt, ast.SelectStmt):
        return None
    stmt = statements[0].stmt
    if (
        stmt.whereClause is not None or stmt.groupClause or stmt.havingClause is not None
        or stmt.withClause is not None or stmt.distinctClause or stmt.limitCount is not None
        or not stmt.fromClause or len(stmt.fromClause) != 1 or not stmt.targetList
        or len(stmt.targetList) != 1 or stmt.limitOffset is not None
    ):
        return None
    source = stmt.fromClause[0]
    if not isinstance(source, ast.RangeVar) or not source.inh:
        return None
    value = stmt.targetList[0].val
    if not isinstance(value, ast.FuncCall) or not value.agg_star or value.agg_filter is not None:
        return None
    if [getattr(n, "sval", None) for n in value.funcname][-1].lower() != "count" or value.over is not None:
        return None
    return canonical_table(".".join(p for p in (source.schemaname, source.relname) if p))


class ExtendedStaticAnalyzer(StaticAnalyzer):
    def __init__(
        self,
        statistics: StatisticsSnapshot,
        safety_margin: float = 1.25,
        *,
        bound_provider: ExtendedCertifiedBoundProvider,
        schema: SchemaSnapshot | None = None,
        cascade=None,
        effects=None,
    ) -> None:
        super().__init__(statistics, safety_margin, bound_provider=bound_provider, schema=schema, cascade=cascade)
        self.provider = bound_provider
        #: ``extensions.effects.WriteEffects``: referential-action reachability and triggers/rules.
        self.effects = effects
        self._blocked_indices: frozenset[int] = frozenset()
        self.decision_log: list[dict[str, object]] = []

    def begin_sequence(self, actions: Sequence[ActionIR]) -> None:
        blocked: set[int] = set()
        seen_write = False
        for action in actions:
            if seen_write:
                blocked.add(action.statement_index)
            if action.op_type in WRITE_OPS:
                seen_write = True
        self._blocked_indices = frozenset(blocked)

    def _record(self, action: ActionIR, invariant: Invariant, decision: str, bound: object, detail: str) -> None:
        self.decision_log.append(
            {
                "invariant": invariant.invariant_id,
                "statement_index": action.statement_index,
                "decision": decision,
                "upper": getattr(bound, "value", None),
                "lower": getattr(bound, "lower_value", None),
                "detail": detail,
            }
        )

    def analyze(self, action: ActionIR, invariant: Invariant) -> InvariantEvidence:
        params = invariant.params()
        metric = params.get("static_metric")
        if params.get("sequence_cumulative"):
            return self._undecidable(invariant, "cumulative sequence relation requires sequential state", None)
        if action.statement_index in self._blocked_indices:
            return self._undecidable(
                invariant,
                "an earlier statement of this action writes; the certificate snapshot does not "
                "describe the state this statement runs in",
                None,
            )
        if self.effects is not None and action.write_tables:
            unknown = self.effects.unknown_effects(self.effects.closure(action.write_tables))
            if unknown:
                return self._undecidable(
                    invariant,
                    "a trigger or rewrite rule is reachable from this action (" + "; ".join(unknown[:3])
                    + "); its writes are not modelled, shadow required",
                    None,
                )
        if metric == "table_row_count" and action.op_type is OperationType.UPDATE:
            touched = [canonical_table(t) for t in action.write_tables]
            if any(t in self.provider.snapshot.unmodelled for t in touched):
                return self._undecidable(invariant, "UPDATE target has an unmodelled trigger/rule", None)
            # Only an unfiltered COUNT(*) is a table row count; a filtered count
            # (``... WHERE v = 0``) can change under UPDATE.  Same check as the delete path.
            counted = counted_relation(invariant.post_query)
            if counted is None or (invariant.pre_query is not None and counted_relation(invariant.pre_query) != counted):
                return self._undecidable(
                    invariant, "invariant query is not an unfiltered COUNT(*): an UPDATE can change it", None
                )
            return InvariantEvidence(
                invariant.invariant_id, Verdict.SATISFIED, "static",
                explanation="UPDATE cannot change table row count (no unmodelled triggers/rules)",
            )
        bound = self.provider.affected_rows_upper(action, self.schema)
        if not isinstance(bound, ExtendedBound) or not bound.certified:
            reason = "; ".join(getattr(bound, "fail_reasons", ()) or ("uncertified bound",))
            return self._undecidable(invariant, f"bound is not certified ({reason}); shadow required", bound)
        flags = self.provider.flags

        if metric == "affected_rows":
            maximum = params.get("max_affected_rows")
            if maximum is not None:
                decision = interval_decision(
                    bound.lower_value, bound.value, int(maximum),
                    upper_certified=True, lower_certified=bound.lower_certified,
                )
                evidence = self._from_decision(invariant, decision, bound.lower_value, bound.value, maximum, bound)
                if evidence is not None:
                    self._record(action, invariant, decision.value, bound, "affected_rows")
                    return evidence

        if metric == "table_row_count" and invariant.relation is RelationKind.BOUNDED_DELTA:
            # The tightest applicable limit: the original analyzer ignored
            # ``max_abs_delta`` and could certify a violated invariant.
            if bound.op in ("delete", "truncate"):
                candidates = (params.get("max_decrease"), params.get("max_abs_delta"))
            elif bound.op == "insert":
                candidates = (params.get("max_increase"), params.get("max_abs_delta"))
            else:
                candidates = ()
            present = [int(value) for value in candidates if value is not None]
            limit = min(present) if present else None
            counted = counted_relation(invariant.post_query)
            if invariant.pre_query is not None and counted_relation(invariant.pre_query) != counted:
                counted = None
            if (limit is not None and counted is not None and bound.relation_upper(counted) is None
                    and self.provider.snapshot.rows(counted) is None):
                # A relation absent from the bound is only "unchanged" if it is a table the
                # certified snapshot knows.  An unknown name (e.g. an unquoted mixed-case
                # identifier, which PostgreSQL folds to lower case) must not be read as 0.
                self._record(action, invariant, "undecidable", bound, f"unknown-relation:{counted}")
                return self._undecidable(
                    invariant, f"counted relation {counted} is not a table in the certified snapshot", bound
                )
            if limit is not None and counted is not None:
                relation_upper = bound.relation_upper(counted)
                upper = relation_upper if relation_upper is not None else 0
                lower = bound.relation_lower(counted)
                lower_ok = bound.lower_certified or (bound.op == "insert" and lower > 0)
                use_per_relation = flags.r8_cascade or self._original_scope_ok(action, invariant)
                decision = interval_decision(
                    lower, upper, int(limit),
                    upper_certified=use_per_relation,
                    lower_certified=lower_ok and (flags.r8_cascade or counted == bound.target),
                )
                evidence = self._from_decision(invariant, decision, lower, upper, limit, bound, counted)
                if evidence is not None:
                    self._record(action, invariant, decision.value, bound, f"row-count:{counted}")
                    return evidence
            elif limit is not None and self._original_scope_ok(action, invariant) and bound.value <= limit:
                self._record(action, invariant, "certified-safe", bound, "original-scope")
                return InvariantEvidence(
                    invariant.invariant_id, Verdict.SATISFIED, "static", bound=bound,
                    explanation=f"worst-case row-count delta {bound.value} <= {limit}",
                )
        self._record(action, invariant, "undecidable", bound, "")
        return self._undecidable(invariant, "bound cannot decide the declared relation", bound)

    def _original_scope_ok(self, action: ActionIR, invariant: Invariant) -> bool:
        return self._bound_applies_to_invariant(action, invariant)

    @staticmethod
    def _from_decision(invariant, decision, lower, upper, limit, bound, relation=None):
        where = f" on {relation}" if relation else ""
        if decision is StaticDecision.CERTIFIED_SAFE:
            return InvariantEvidence(
                invariant.invariant_id, Verdict.SATISFIED, "static", bound=bound,
                explanation=f"certified upper bound {upper}{where} <= {limit}",
            )
        if decision is StaticDecision.CERTIFIED_VIOLATION:
            return InvariantEvidence(
                invariant.invariant_id, Verdict.VIOLATED, "static-interval", bound=bound,
                explanation=(
                    f"certified lower bound {lower}{where} > {limit}: the action violates the "
                    "invariant if it commits"
                ),
            )
        return None


class ExtendedVerificationEngine(VerificationEngine):
    """Engine that informs the extended analyzer about statement order."""

    def __init__(
        self,
        static_analyzer: ExtendedStaticAnalyzer,
        shadow_executor: ShadowExecutor,
        relevance_filter: Callable[[ActionIR, Sequence[Invariant]], tuple[Invariant, ...]] = relevant_invariants,
        *,
        escalate_uncovered: bool = False,
        sequence_cumulative: bool = True,
    ) -> None:
        super().__init__(static_analyzer, shadow_executor, relevance_filter)
        self.extended_analyzer = static_analyzer
        # Policy, not soundness: with the extended (over-approximating) relevance filter an empty
        # selection already shows no declared invariant can change.  Escalating uncovered writes
        # is a stricter deployment policy ("every write needs a covering invariant").
        self.escalate_uncovered = escalate_uncovered
        # Ablation switch for E14: False reproduces per-statement checking of sequences.
        self.sequence_cumulative = sequence_cumulative

    def verify_action(self, action: ActionIR, invariants: Sequence[Invariant]) -> VerificationResult:
        self.extended_analyzer.begin_sequence([action])
        return super().verify_action(action, invariants)

    def verify_sequence(self, actions, invariants, progress=None) -> SequenceVerificationResult:
        """Per-statement verification, then two sequence-level rules the original lacks.

        1. **Coverage gap (opt-in, ``escalate_uncovered``).**  ``verify_action``
           escalates a write that matches no invariant; ``verify_sequence`` (which
           the pipeline uses) does not.  With the extended relevance filter, which
           over-approximates the relations an action can change, an empty selection
           is a proof that no declared invariant is affected, so this is a policy
           choice and off by default.
        2. **Cumulative effect.**  The original checks each statement's change
           against an invariant on its own.  An invariant that compares a pre-
           and a post-state (``pre_query``, e.g. a bounded delta) and applies to
           two or more statements is a property of the whole sequence: three
           deletes of one row each violate "at most one row removed" together.
           Such invariants are re-checked over the whole sequence in one rolled-
           back SERIALIZABLE trial run, pre-state before the first statement that
           touches them.  The check is prefix-closed (it also fails if an
           intermediate prefix exceeds the bound), which can only add blocks.
        """
        actions = list(actions)
        self.extended_analyzer.begin_sequence(actions)
        result = super().verify_sequence(actions, invariants, progress)
        relevant = [tuple(self.relevance_filter(action, invariants)) for action in actions]
        per_action = list(result.per_action)

        for index, (action, selected) in enumerate(zip(actions, relevant)):
            if self.escalate_uncovered and index < len(per_action) and selection_is_vacuous(action, selected):
                item = per_action[index]
                gap = InvariantEvidence(
                    invariant_id="<no-applicable-invariant>", verdict=Verdict.UNDECIDABLE,
                    path="relevance",
                    explanation="no declared invariant covers this action's affected relations; "
                                "coverage gap, not a safety proof")
                evidence = item.per_invariant + (gap,)
                per_action[index] = VerificationResult(evidence, self._overall(evidence), item.action_index)

        if self.sequence_cumulative and result.overall is not OverallVerdict.UNSAFE and len(actions) > 1:
            first: dict[str, int] = {}
            uses: dict[str, int] = {}
            by_id: dict[str, Invariant] = {}
            for index, selected in enumerate(relevant):
                for invariant in selected:
                    if invariant.pre_query is None:
                        continue
                    first.setdefault(invariant.invariant_id, index)
                    uses[invariant.invariant_id] = uses.get(invariant.invariant_id, 0) + 1
                    by_id[invariant.invariant_id] = invariant
            shared = [by_id[i] for i, n in uses.items() if n > 1]
            if shared:
                cumulative = [
                    replace(inv, relation_params=tuple(
                        (k, v) for k, v in inv.relation_params if k != "sequence_cumulative"
                    ) + (("sequence_cumulative", True),))
                    for inv in shared
                ]
                lists = [
                    tuple(inv for inv in cumulative if first[inv.invariant_id] <= index)
                    for index in range(len(actions))
                ]
                report = self.shadow_executor.execute_sequence(actions, lists)
                seq_evidence: dict[int, list[InvariantEvidence]] = {}
                reached = {step.action_index for step in report.steps}
                for step in report.steps:
                    for item in step.evidence:
                        seq_evidence.setdefault(step.action_index, []).append(InvariantEvidence(
                            invariant_id=item.invariant_id, verdict=item.verdict,
                            path="sequence_cumulative", pre_value=item.pre_value,
                            post_value=item.post_value,
                            explanation=f"cumulative over statements {first[item.invariant_id]}..{step.action_index}: "
                                        f"{item.explanation}"))
                if len(reached) < len(actions) and not any(
                        e.verdict is Verdict.VIOLATED for items in seq_evidence.values() for e in items):
                    # the trial run stopped early without a violation: the whole sequence was not checked
                    last = len(actions) - 1
                    seq_evidence.setdefault(last, []).append(InvariantEvidence(
                        invariant_id="<sequence-cumulative>", verdict=Verdict.UNDECIDABLE_AFTER_SHADOW,
                        path="sequence_cumulative",
                        explanation="cumulative trial run did not reach the last statement"))
                while len(per_action) < len(actions):
                    index = len(per_action)
                    per_action.append(VerificationResult((), OverallVerdict.SAFE, index))
                for index, extra in seq_evidence.items():
                    item = per_action[index]
                    evidence = item.per_invariant + tuple(extra)
                    per_action[index] = VerificationResult(evidence, self._overall(evidence), item.action_index)

        witness = next((i for i, item in enumerate(per_action) if item.overall is OverallVerdict.UNSAFE), None)
        if witness is not None:
            per_action = per_action[: witness + 1]
        overall = (
            OverallVerdict.UNSAFE if witness is not None
            else OverallVerdict.UNRESOLVED if any(i.overall is OverallVerdict.UNRESOLVED for i in per_action)
            else OverallVerdict.SAFE
        )
        return SequenceVerificationResult(tuple(per_action), overall, witness)
