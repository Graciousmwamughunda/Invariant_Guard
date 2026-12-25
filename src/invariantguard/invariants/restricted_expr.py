from __future__ import annotations

import ast
import operator
from typing import Any


class RestrictedExpressionError(ValueError):
    pass


_BINARY = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
}
_UNARY = {ast.Not: operator.not_, ast.USub: operator.neg, ast.UAdd: operator.pos}
_COMPARE = {
    ast.Eq: operator.eq,
    ast.NotEq: operator.ne,
    ast.Lt: operator.lt,
    ast.LtE: operator.le,
    ast.Gt: operator.gt,
    ast.GtE: operator.ge,
    ast.Is: operator.is_,
    ast.IsNot: operator.is_not,
    ast.In: lambda left, right: left in right,
    ast.NotIn: lambda left, right: left not in right,
}
_ALLOWED_NAMES = {"pre", "post"}


def _parse(expression: str) -> ast.Expression:
    try:
        tree = ast.parse(expression, mode="eval")
    except SyntaxError as exc:
        raise RestrictedExpressionError(str(exc)) from exc
    assert isinstance(tree, ast.Expression)
    return tree


def validate_expression(expression: str) -> None:
    tree = _parse(expression)
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id not in _ALLOWED_NAMES:
            raise RestrictedExpressionError(f"name {node.id!r} is not allowed")
        if isinstance(node, (ast.Call, ast.Attribute, ast.Lambda, ast.NamedExpr, ast.DictComp)):
            raise RestrictedExpressionError(f"node {type(node).__name__} is not allowed")
        if isinstance(node, ast.BinOp) and type(node.op) not in _BINARY:
            raise RestrictedExpressionError(f"operator {type(node.op).__name__} is not allowed")
        if isinstance(node, ast.UnaryOp) and type(node.op) not in _UNARY:
            raise RestrictedExpressionError(f"operator {type(node.op).__name__} is not allowed")
        if isinstance(node, ast.Compare):
            if any(type(item) not in _COMPARE for item in node.ops):
                raise RestrictedExpressionError("comparison operator is not allowed")


def evaluate_expression(expression: str, *, pre: Any, post: Any) -> bool:
    validate_expression(expression)
    value = _evaluate(_parse(expression).body, {"pre": pre, "post": post})
    if not isinstance(value, bool):
        raise RestrictedExpressionError("custom expression must return a boolean")
    return value


def _evaluate(node: ast.AST, names: dict[str, Any]) -> Any:
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
        values = [_evaluate(item, names) for item in node.elts]
        if isinstance(node, ast.Tuple):
            return tuple(values)
        if isinstance(node, ast.Set):
            return set(values)
        return values
    if isinstance(node, ast.Name):
        return names[node.id]
    if isinstance(node, ast.BinOp):
        return _BINARY[type(node.op)](_evaluate(node.left, names), _evaluate(node.right, names))
    if isinstance(node, ast.UnaryOp):
        return _UNARY[type(node.op)](_evaluate(node.operand, names))
    if isinstance(node, ast.BoolOp):
        values = [_evaluate(item, names) for item in node.values]
        return all(values) if isinstance(node.op, ast.And) else any(values)
    if isinstance(node, ast.Compare):
        left = _evaluate(node.left, names)
        for operation, comparator in zip(node.ops, node.comparators, strict=True):
            right = _evaluate(comparator, names)
            if not _COMPARE[type(operation)](left, right):
                return False
            left = right
        return True
    if isinstance(node, ast.IfExp):
        branch = node.body if _evaluate(node.test, names) else node.orelse
        return _evaluate(branch, names)
    raise RestrictedExpressionError(f"node {type(node).__name__} is not allowed")

