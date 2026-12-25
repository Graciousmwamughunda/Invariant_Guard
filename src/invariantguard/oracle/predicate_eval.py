from __future__ import annotations

import operator
from typing import Any

from invariantguard.invariants.restricted_expr import evaluate_expression
from invariantguard.models import Invariant, RelationKind


def query_scalar(connection: object, query: str | None) -> Any:
    if query is None:
        return None
    row = connection.execute(query).fetchone()
    if row is None or len(row) != 1:
        raise ValueError("oracle invariant query must return exactly one row with one column")
    return row[0]


def evaluate_relation(invariant: Invariant, pre_value: Any, post_value: Any) -> bool:
    """Evaluate relation semantics independently of verifier.relations."""
    params = invariant.params()
    if invariant.relation in {RelationKind.POINT, RelationKind.STRUCTURAL}:
        operations = {
            "eq": operator.eq,
            "ne": operator.ne,
            "lt": operator.lt,
            "le": operator.le,
            "gt": operator.gt,
            "ge": operator.ge,
            "in": lambda value, expected: value in expected,
            "not_in": lambda value, expected: value not in expected,
        }
        operation = params.get("operator", "eq")
        if operation not in operations:
            raise ValueError(f"unsupported oracle point operator: {operation}")
        return bool(operations[operation](post_value, params.get("expected")))
    if invariant.relation is RelationKind.BOUNDED_DELTA:
        if pre_value is None:
            raise ValueError("oracle bounded-delta relation requires pre_query")
        delta = post_value - pre_value
        return bool(
            (params.get("max_decrease") is None or delta >= -params["max_decrease"])
            and (params.get("max_increase") is None or delta <= params["max_increase"])
            and (params.get("max_abs_delta") is None or abs(delta) <= params["max_abs_delta"])
        )
    if invariant.relation is RelationKind.RATE_WINDOW:
        return bool(post_value <= params["limit"])
    if invariant.relation is RelationKind.CUSTOM_EXPR:
        return bool(evaluate_expression(params["expression"], pre=pre_value, post=post_value))
    raise ValueError(f"unsupported oracle relation: {invariant.relation}")
