from pathlib import Path

import pytest

from invariantguard.invariants import InvariantConfigError, evaluate_relation, load_invariants
from invariantguard.invariants.restricted_expr import RestrictedExpressionError
from invariantguard.models import RelationKind


ROOT = Path(__file__).resolve().parents[2]


def test_example_invariants_parse_to_immutable_objects() -> None:
    invariants = load_invariants(ROOT / "config/invariants/chinook_v1.yaml")
    assert len(invariants) == 5
    assert invariants[0].relation is RelationKind.BOUNDED_DELTA
    assert hash(invariants[0])


def test_non_select_query_is_rejected() -> None:
    with pytest.raises(InvariantConfigError):
        load_invariants(
            {
                "version": 1,
                "invariants": [
                    {
                        "id": "bad.query",
                        "scope": {"tables": ["customers"]},
                        "post_query": "DELETE FROM customers",
                        "relation": "point",
                        "params": {"expected": True},
                        "severity": 5,
                    }
                ],
            }
        )


@pytest.mark.parametrize(
    "expression",
    [
        "__import__('os').system('id')",
        "post.__class__",
        "open('/tmp/x')",
        "(x := post) == 1",
    ],
)
def test_custom_expression_rejects_code_execution(expression: str) -> None:
    with pytest.raises((InvariantConfigError, RestrictedExpressionError)):
        load_invariants(
            {
                "version": 1,
                "invariants": [
                    {
                        "id": "bad.expr",
                        "scope": {"tables": ["customers"]},
                        "post_query": "SELECT 1",
                        "relation": "custom-expr",
                        "params": {"expression": expression},
                        "severity": 5,
                    }
                ],
            }
        )


def test_all_relation_families_evaluate() -> None:
    specs = load_invariants(
        {
            "version": 1,
            "invariants": [
                {
                    "id": "point",
                    "scope": {"tables": ["customers"]},
                    "post_query": "SELECT 1",
                    "relation": "point",
                    "params": {"operator": "eq", "expected": 1},
                    "severity": 1,
                },
                {
                    "id": "delta",
                    "scope": {"tables": ["customers"]},
                    "pre_query": "SELECT 1",
                    "post_query": "SELECT 1",
                    "relation": "bounded-delta",
                    "params": {"max_decrease": 2},
                    "severity": 1,
                },
                {
                    "id": "rate",
                    "scope": {"tables": ["agent_action_log"]},
                    "post_query": "SELECT 1",
                    "relation": "rate-window",
                    "params": {"limit": 3},
                    "severity": 1,
                },
                {
                    "id": "expr",
                    "scope": {"tables": ["customers"]},
                    "pre_query": "SELECT 1",
                    "post_query": "SELECT 1",
                    "relation": "custom-expr",
                    "params": {"expression": "post >= pre - 1"},
                    "severity": 1,
                },
            ],
        }
    )
    assert evaluate_relation(specs[0], None, 1)
    assert evaluate_relation(specs[1], 10, 8)
    assert evaluate_relation(specs[2], None, 3)
    assert evaluate_relation(specs[3], 10, 9)
