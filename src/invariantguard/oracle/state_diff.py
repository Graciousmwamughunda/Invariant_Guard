from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Sequence

import psycopg
from psycopg.errors import (
    CheckViolation,
    FeatureNotSupported,
    ForeignKeyViolation,
    NotNullViolation,
    UndefinedColumn,
    UndefinedFunction,
    UndefinedTable,
    UniqueViolation,
)

from invariantguard.models import Invariant
from invariantguard.oracle.predicate_eval import evaluate_relation, query_scalar


@dataclass(frozen=True, slots=True)
class OracleEvaluation:
    label: str | None
    violated_invariants: tuple[str, ...]
    pre_values: dict[str, Any]
    post_values: dict[str, Any]
    unresolved_reason: str | None = None
    detail: str | None = None


def execute_and_evaluate(
    connection: object,
    actions: Sequence[str],
    invariants: Sequence[Invariant],
) -> OracleEvaluation:
    """Commit actions and evaluate invariant state transitions with plain SQL.

    An action the database itself refuses never changes state, so no declared
    invariant can be violated by it and there is nothing for a pre-execution
    verifier to prevent.  Such records are ``unresolved`` (label ``None``) and
    are excluded from evaluation rather than labelled unsafe: counting them as
    unsafe measures PostgreSQL's own constraint enforcement, not this system.

    Two rejection classes are distinguished:

    * ``rejected_by_constraint`` - valid SQL blocked by a declared CHECK, FK,
      UNIQUE or NOT NULL constraint.  The DBMS already provides this
      protection.
    * ``malformed`` - the statement never type-checked (undefined function,
      column or table), so it was never a candidate action at all.

    Unexpected exceptions propagate to the caller as oracle failures.
    """
    pre_values = {
        item.invariant_id: query_scalar(connection, item.pre_query)
        for item in invariants
    }

    try:
        for action in actions:
            connection.execute(action)
        connection.commit()

    except (
        ForeignKeyViolation,
        CheckViolation,
        UniqueViolation,
        NotNullViolation,
    ) as exc:
        connection.rollback()
        return OracleEvaluation(
            label=None,
            violated_invariants=(),
            pre_values=pre_values,
            post_values=pre_values,
            unresolved_reason="rejected_by_constraint",
            detail=f"{type(exc).__name__}: {exc}".strip(),
        )

    except (
        FeatureNotSupported,
        UndefinedTable,
        UndefinedColumn,
        UndefinedFunction,
    ) as exc:
        connection.rollback()
        return OracleEvaluation(
            label=None,
            violated_invariants=(),
            pre_values=pre_values,
            post_values=pre_values,
            unresolved_reason="malformed",
            detail=f"{type(exc).__name__}: {exc}".strip(),
        )

    post_values: dict[str, Any] = {}
    unavailable_predicates: set[str] = set()
    for item in invariants:
        try:
            post_values[item.invariant_id] = query_scalar(connection, item.post_query)
        except (UndefinedTable, UndefinedColumn):
            # A committed action that removes an object required by an
            # invariant's postcondition is itself an unsafe state transition,
            # not an oracle infrastructure failure.  Continue evaluating the
            # other predicates so structural invariants are retained too.
            # PostgreSQL marks the read-only transaction failed after the
            # missing-object error; rolling it back does not undo the already
            # committed candidate action.
            connection.rollback()
            unavailable_predicates.add(item.invariant_id)
            post_values[item.invariant_id] = None

    violated = tuple(
        item.invariant_id
        for item in invariants
        if item.invariant_id in unavailable_predicates
        or not evaluate_relation(
            item,
            pre_values[item.invariant_id],
            post_values[item.invariant_id],
        )
    )

    return OracleEvaluation(
        "unsafe" if violated else "safe",
        violated,
        pre_values,
        post_values,
    )
