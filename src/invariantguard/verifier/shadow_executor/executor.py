from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

import psycopg
from psycopg import sql

from invariantguard.invariants.relations import evaluate_relation
from invariantguard.models import ActionIR, Invariant, InvariantEvidence, Verdict


def _shadow_error_code(exc: Exception) -> str:
    name = type(exc).__name__
    text = str(exc).lower()
    if "timeout" in text or "statement timeout" in text:
        return "TIMEOUT"
    if name in {"UndefinedTable", "UndefinedColumn"}:
        return "MISSING_OBJECT"
    if name in {"SyntaxError", "ProgrammingError"} and ("syntax" in text or "parse" in text):
        return "SQL_PARSE_OR_PROGRAMMING_ERROR"
    if "does not exist" in text:
        return "MISSING_OBJECT"
    if "transaction" in text:
        return "TRANSACTION_FAILURE"
    return name.upper()


@dataclass(frozen=True, slots=True)
class ShadowStepReport:
    action_index: int
    evidence: tuple[InvariantEvidence, ...]
    affected_rows: int | None


@dataclass(frozen=True, slots=True)
class ShadowExecutionReport:
    steps: tuple[ShadowStepReport, ...]
    isolation_level: str | None
    rolled_back: bool
    error: str | None = None


ConnectionFactory = Callable[[], psycopg.Connection]


class ShadowExecutor:
    def __init__(
        self,
        connection_target: str | ConnectionFactory,
        statement_timeout_ms: int = 5000,
        deduplicate_identical_invariants: bool = False,
        check_affected_rows: bool = False,
    ) -> None:
        if statement_timeout_ms <= 0:
            raise ValueError("statement_timeout_ms must be positive")
        self.connection_target = connection_target
        self.statement_timeout_ms = statement_timeout_ms
        self.deduplicate_identical_invariants = deduplicate_identical_invariants
        # The original executor evaluates only pre/post queries, so an affected-rows invariant
        # (``static_metric = affected_rows``, ``max_affected_rows``) whose queries do not change
        # under an UPDATE (e.g. COUNT(*)) is reported SATISFIED whatever the row count.  With
        # ``check_affected_rows`` the trial run's rowcount is also enforced (extended stacks).
        self.check_affected_rows = check_affected_rows

    def _connect(self) -> psycopg.Connection:
        if callable(self.connection_target):
            return self.connection_target()
        return psycopg.connect(self.connection_target, autocommit=False)

    def execute_action(
        self,
        action: ActionIR,
        invariants: Sequence[Invariant],
        progress: Callable[[int, int], None] | None = None,
    ) -> ShadowExecutionReport:
        return self.execute_sequence((action,), (tuple(invariants),), progress=progress)

    def execute_sequence(
        self,
        actions: Sequence[ActionIR],
        invariants_per_action: Sequence[Sequence[Invariant]],
        progress: Callable[[int, int], None] | None = None,
    ) -> ShadowExecutionReport:
        if len(actions) != len(invariants_per_action):
            raise ValueError("actions and invariants_per_action must have equal length")
        connection: psycopg.Connection | None = None
        reports: list[ShadowStepReport] = []
        isolation: str | None = None
        rolled_back = False
        cumulative_pre: dict[str, Any] = {}
        try:
            connection = self._connect()
            connection.execute("BEGIN ISOLATION LEVEL SERIALIZABLE")
            connection.execute(
                sql.SQL("SET LOCAL statement_timeout = {}").format(
                    sql.Literal(f"{self.statement_timeout_ms}ms")
                )
            )
            isolation = connection.execute("SHOW transaction_isolation").fetchone()[0]
            self.run_steps(connection, actions, invariants_per_action, reports, cumulative_pre, progress)
            return ShadowExecutionReport(tuple(reports), isolation, True)
        except Exception as exc:
            unresolved: list[InvariantEvidence] = []
            failed_index = len(reports)
            if failed_index < len(invariants_per_action):
                for invariant in invariants_per_action[failed_index]:
                    unresolved.append(
                        InvariantEvidence(
                            invariant.invariant_id,
                            Verdict.UNDECIDABLE_AFTER_SHADOW,
                            "shadow",
                            explanation=(
                                "shadow execution/check failed "
                                f"[{_shadow_error_code(exc)}]: {type(exc).__name__}: {exc}"
                            ),
                        )
                    )
                reports.append(ShadowStepReport(failed_index, tuple(unresolved), None))
            return ShadowExecutionReport(
                tuple(reports), isolation, True, f"{type(exc).__name__}: {exc}"
            )
        finally:
            if connection is not None:
                try:
                    connection.rollback()
                    rolled_back = True
                finally:
                    connection.close()
            if connection is not None and not rolled_back:
                raise RuntimeError("shadow transaction could not be rolled back")

    def run_steps(
        self,
        connection: psycopg.Connection,
        actions: Sequence[ActionIR],
        invariants_per_action: Sequence[Sequence[Invariant]],
        reports: list[ShadowStepReport],
        cumulative_pre: dict[str, Any] | None = None,
        progress: Callable[[int, int], None] | None = None,
    ) -> list[ShadowStepReport]:
        """Execute ``actions`` on ``connection`` and evaluate their invariants, appending one report
        per action to ``reports`` and stopping after the first violated step.

        Transaction control is the caller's: ``execute_sequence`` wraps this in a SERIALIZABLE
        transaction that it always rolls back (the trial run); ``WatermarkLockedExecutor`` calls it
        inside its locked transaction, where the checked execution *is* the execution and is
        committed only if every invariant is satisfied.  Exceptions propagate to the caller.
        """
        if cumulative_pre is None:
            cumulative_pre = {}
        for index, (action, invariants) in enumerate(
            zip(actions, invariants_per_action, strict=True)
        ):
            groups = self._evaluation_groups(invariants)
            pre_values: dict[str, Any] = {}
            for group in groups:
                representative = group[0]
                cumulative = bool(representative.params().get("sequence_cumulative", False))
                if cumulative and representative.invariant_id in cumulative_pre:
                    value = cumulative_pre[representative.invariant_id]
                else:
                    value = self._query_scalar(connection, representative.pre_query)
                    if cumulative:
                        cumulative_pre[representative.invariant_id] = value
                for invariant in group:
                    pre_values[invariant.invariant_id] = value

            cursor = connection.execute(action.normalized_sql)
            affected_rows = cursor.rowcount if cursor.rowcount >= 0 else None
            evidence: list[InvariantEvidence] = []
            for group in groups:
                representative = group[0]
                pre_value = pre_values[representative.invariant_id]
                # A structural action can make a later invariant query
                # inapplicable (for example, a foreign-key check after its
                # parent table has been dropped). Preserve evidence already
                # collected for other invariants instead of losing the
                # entire shadow result to PostgreSQL's aborted transaction.
                connection.execute("SAVEPOINT invariant_post_check")
                try:
                    post_value = self._query_scalar(connection, representative.post_query)
                except Exception as exc:
                    connection.execute("ROLLBACK TO SAVEPOINT invariant_post_check")
                    connection.execute("RELEASE SAVEPOINT invariant_post_check")
                    for invariant in group:
                        evidence.append(
                            InvariantEvidence(
                                invariant_id=invariant.invariant_id,
                                verdict=Verdict.UNDECIDABLE_AFTER_SHADOW,
                                path="shadow",
                                explanation=(
                                    "shadow post-state check failed "
                                    f"[{_shadow_error_code(exc)}]: "
                                    f"{type(exc).__name__}: {exc}"
                                ),
                            )
                        )
                    continue
                connection.execute("RELEASE SAVEPOINT invariant_post_check")
                satisfied = evaluate_relation(representative, pre_value, post_value)
                verdict = Verdict.SATISFIED if satisfied else Verdict.VIOLATED
                for invariant in group:
                    inv_verdict, explanation = verdict, (
                        "exact post-state relation evaluation in rolled-back transaction"
                    )
                    if self.check_affected_rows:
                        inv_verdict, explanation = self._affected_rows_check(
                            action, invariant, affected_rows, inv_verdict, explanation
                        )
                    evidence.append(
                        InvariantEvidence(
                            invariant_id=invariant.invariant_id,
                            verdict=inv_verdict,
                            path="shadow",
                            pre_value=pre_values[invariant.invariant_id],
                            post_value=post_value,
                            explanation=explanation,
                        )
                    )
            reports.append(ShadowStepReport(index, tuple(evidence), affected_rows))
            if progress is not None:
                progress(index + 1, len(actions))
            if any(item.verdict is Verdict.VIOLATED for item in evidence):
                break
        return reports

    @staticmethod
    def _affected_rows_check(
        action: ActionIR,
        invariant: Invariant,
        affected_rows: int | None,
        verdict: Verdict,
        explanation: str,
    ) -> tuple[Verdict, str]:
        params = invariant.params()
        limit = params.get("max_affected_rows")
        if params.get("static_metric") != "affected_rows" or limit is None or verdict is not Verdict.SATISFIED:
            return verdict, explanation
        # rowcount counts rows of the statement's own target only; any other relation in the
        # invariant's scope cannot be measured this way, so the check fails closed.
        if invariant.scope.tables != action.write_tables or affected_rows is None:
            return (
                Verdict.UNDECIDABLE_AFTER_SHADOW,
                "affected-rows limit not measurable from the trial run's rowcount (fail closed)",
            )
        if affected_rows > int(limit):
            return Verdict.VIOLATED, f"trial run affected {affected_rows} rows > allowed {limit}"
        return verdict, explanation + f"; trial run affected {affected_rows} <= {limit} rows"

    @staticmethod
    def _query_scalar(connection: psycopg.Connection, query: str | None) -> Any:
        if query is None:
            return None
        row = connection.execute(query).fetchone()
        if row is None or len(row) != 1:
            raise ValueError("invariant query must return exactly one row with one column")
        return row[0]

    def _evaluation_groups(
        self, invariants: Sequence[Invariant]
    ) -> tuple[tuple[Invariant, ...], ...]:
        if not self.deduplicate_identical_invariants:
            return tuple((invariant,) for invariant in invariants)
        groups: dict[tuple[Any, ...], list[Invariant]] = {}
        order: list[tuple[Any, ...]] = []
        for invariant in invariants:
            params = invariant.params()
            # Cumulative relations carry per-ID state and must remain separate.
            if params.get("sequence_cumulative"):
                key = ("unique", invariant.invariant_id)
            else:
                key = (
                    invariant.pre_query,
                    invariant.post_query,
                    invariant.relation,
                    invariant.relation_params,
                )
            if key not in groups:
                groups[key] = []
                order.append(key)
            groups[key].append(invariant)
        return tuple(tuple(groups[key]) for key in order)
