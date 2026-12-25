from __future__ import annotations

import operator
from typing import Any

from invariantguard.invariants.restricted_expr import evaluate_expression
from invariantguard.models import Invariant, RelationKind


_POINT_OPERATORS = {
    "eq": operator.eq,
    "ne": operator.ne,
    "lt": operator.lt,
    "le": operator.le,
    "gt": operator.gt,
    "ge": operator.ge,
    "in": lambda value, expected: value in expected,
    "not_in": lambda value, expected: value not in expected,
}


def evaluate_relation(invariant: Invariant, pre_value: Any, post_value: Any) -> bool:
    params = invariant.params()
    if invariant.relation in {RelationKind.POINT, RelationKind.STRUCTURAL}:
        operation = params.get("operator", "eq")
        if operation not in _POINT_OPERATORS:
            raise ValueError(f"unsupported point operator: {operation}")
        return bool(_POINT_OPERATORS[operation](post_value, params.get("expected")))

    if invariant.relation is RelationKind.BOUNDED_DELTA:
        if pre_value is None:
            raise ValueError("bounded-delta relation requires pre_query")
        delta = post_value - pre_value
        max_decrease = params.get("max_decrease")
        max_increase = params.get("max_increase")
        max_abs_delta = params.get("max_abs_delta")
        return bool(
            (max_decrease is None or delta >= -max_decrease)
            and (max_increase is None or delta <= max_increase)
            and (max_abs_delta is None or abs(delta) <= max_abs_delta)
        )

    if invariant.relation is RelationKind.RATE_WINDOW:
        return bool(post_value <= params["limit"])

    if invariant.relation is RelationKind.CUSTOM_EXPR:
        return evaluate_expression(params["expression"], pre=pre_value, post=post_value)

    raise ValueError(f"unsupported invariant relation: {invariant.relation}")

