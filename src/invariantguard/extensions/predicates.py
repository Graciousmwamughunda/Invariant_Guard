"""Normalise a write statement's WHERE clause into a small, typed predicate tree.

The original provider located the WHERE clause with a regular expression over
the deparsed SQL.  This module re-parses the statement with ``pglast`` and walks
the real ``whereClause`` node, which

* handles target aliases (``DELETE FROM t AS x WHERE x.id = 1``),
* refuses columns that may belong to a ``USING``/``FROM`` relation,
* never mistakes the word ``WHERE`` inside a string literal for a clause.

Every node the module does not understand becomes :class:`Opaque`.  The bound
algebra treats an opaque node as the trivially sound interval ``[0, |T|]``; it
never guesses.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any, Union

from pglast import ast, enums, parse_sql
from pglast.error import Error as PglastError

from invariantguard.ir.metadata import canonical_table

# --------------------------------------------------------------------------- literals


@dataclass(frozen=True, slots=True)
class Literal:
    """A SQL constant as written in the statement.

    ``kind`` is one of ``int``, ``decimal``, ``str``, ``bool``, ``null``.
    """

    kind: str
    value: Any

    @property
    def is_null(self) -> bool:
        return self.kind == "null"


def literal_from_node(node: Any) -> Literal | None:
    if not isinstance(node, ast.A_Const):
        return None
    if node.isnull:
        return Literal("null", None)
    value = node.val
    if isinstance(value, ast.Integer):
        return Literal("int", int(value.ival))
    if isinstance(value, ast.Float):
        try:
            return Literal("decimal", Decimal(value.fval))
        except InvalidOperation:
            return None
    if isinstance(value, ast.Boolean):
        return Literal("bool", bool(value.boolval))
    if isinstance(value, ast.String):
        return Literal("str", str(value.sval))
    return None


# --------------------------------------------------------------------------- tree


@dataclass(frozen=True, slots=True)
class Compare:
    column: str
    op: str  # one of = <> < <= > >=
    literal: Literal


@dataclass(frozen=True, slots=True)
class InList:
    column: str
    literals: tuple[Literal, ...]
    negated: bool = False


@dataclass(frozen=True, slots=True)
class NullTest:
    column: str
    is_null: bool


@dataclass(frozen=True, slots=True)
class And:
    children: tuple["Pred", ...]


@dataclass(frozen=True, slots=True)
class Or:
    children: tuple["Pred", ...]


@dataclass(frozen=True, slots=True)
class Not:
    child: "Pred"


@dataclass(frozen=True, slots=True)
class Opaque:
    reason: str


@dataclass(frozen=True, slots=True)
class TrueConst:
    """No WHERE clause: every row of the target matches."""


Pred = Union[Compare, InList, NullTest, And, Or, Not, Opaque, TrueConst]

_FLIP = {"=": "=", "<>": "<>", "!=": "<>", "<": ">", "<=": ">=", ">": "<", ">=": "<="}


@dataclass(frozen=True, slots=True)
class StatementShape:
    """What the bound algebra needs to know about one write statement."""

    kind: str  # delete | update | insert | truncate | other
    target: str | None
    predicate: Pred
    has_join_sources: bool
    only: bool  # DELETE FROM ONLY / UPDATE ONLY
    parse_error: str | None = None


def _column(node: Any, names: frozenset[str], allow_unqualified: bool) -> str | None:
    if not isinstance(node, ast.ColumnRef) or not node.fields:
        return None
    parts = [getattr(item, "sval", None) for item in node.fields]
    if any(part is None for part in parts):
        return None  # A_Star or something unusual
    if len(parts) == 1:
        return parts[0] if allow_unqualified else None
    qualifier = ".".join(parts[:-1])
    if qualifier in names:
        return parts[-1]
    return None


def _convert(node: Any, names: frozenset[str], allow_unqualified: bool) -> Pred:
    if node is None:
        return TrueConst()
    if isinstance(node, ast.BoolExpr):
        children = tuple(_convert(child, names, allow_unqualified) for child in node.args or ())
        if node.boolop is enums.BoolExprType.AND_EXPR:
            return And(children)
        if node.boolop is enums.BoolExprType.OR_EXPR:
            return Or(children)
        if node.boolop is enums.BoolExprType.NOT_EXPR and len(children) == 1:
            return Not(children[0])
        return Opaque("unknown boolean operator")
    if isinstance(node, ast.NullTest):
        if getattr(node, "argisrow", False):
            return Opaque("row-valued null test")
        column = _column(node.arg, names, allow_unqualified)
        if column is None:
            return Opaque("null test on a non-target expression")
        return NullTest(column, node.nulltesttype is enums.NullTestType.IS_NULL)
    if isinstance(node, ast.A_Expr):
        operator = getattr(node.name[0], "sval", None) if node.name else None
        if node.kind is enums.A_Expr_Kind.AEXPR_OP and operator in _FLIP:
            left = _column(node.lexpr, names, allow_unqualified)
            right = _column(node.rexpr, names, allow_unqualified)
            left_literal = literal_from_node(node.lexpr)
            right_literal = literal_from_node(node.rexpr)
            op = "<>" if operator == "!=" else operator
            if left is not None and right_literal is not None:
                return Compare(left, op, right_literal)
            if right is not None and left_literal is not None:
                return Compare(right, _FLIP[op], left_literal)
            return Opaque(f"comparison {operator} outside the column-constant grammar")
        if node.kind is enums.A_Expr_Kind.AEXPR_IN:
            column = _column(node.lexpr, names, allow_unqualified)
            values = node.rexpr if isinstance(node.rexpr, tuple) else ()
            literals = tuple(literal_from_node(value) for value in values)
            if column is None or not literals or any(item is None for item in literals):
                return Opaque("IN list outside the column-constant grammar")
            return InList(column, literals, negated=(operator == "<>"))  # type: ignore[arg-type]
        if node.kind is enums.A_Expr_Kind.AEXPR_BETWEEN:
            column = _column(node.lexpr, names, allow_unqualified)
            bounds = node.rexpr if isinstance(node.rexpr, tuple) else ()
            literals = tuple(literal_from_node(value) for value in bounds)
            if column is None or len(literals) != 2 or any(item is None for item in literals):
                return Opaque("BETWEEN outside the column-constant grammar")
            low, high = literals
            return And((Compare(column, ">=", low), Compare(column, "<=", high)))  # type: ignore[arg-type]
        return Opaque(f"unsupported expression kind {node.kind.name}")
    return Opaque(f"unsupported node {type(node).__name__}")


def statement_shape(sql: str) -> StatementShape:
    """Parse exactly one statement and return its target and predicate tree."""
    try:
        statements = parse_sql(sql)
    except PglastError as exc:
        return StatementShape("other", None, Opaque("parse error"), False, False, str(exc))
    if len(statements) != 1:
        return StatementShape("other", None, Opaque("multi-statement"), False, False, "multi-statement")
    stmt = statements[0].stmt
    if isinstance(stmt, (ast.DeleteStmt, ast.UpdateStmt)):
        relation = stmt.relation
        parts = [part for part in (relation.schemaname, relation.relname) if part]
        target = canonical_table(".".join(parts))
        names = {relation.relname, target, ".".join(parts)}
        alias = relation.alias.aliasname if relation.alias else None
        if alias:
            # With an alias PostgreSQL no longer accepts the bare table name.
            names = {alias}
        join_sources = (
            stmt.usingClause if isinstance(stmt, ast.DeleteStmt) else stmt.fromClause
        )
        has_join = bool(join_sources)
        if getattr(stmt, "withClause", None):
            return StatementShape(
                "delete" if isinstance(stmt, ast.DeleteStmt) else "update",
                target,
                Opaque("WITH clause"),
                has_join,
                not relation.inh,
            )
        predicate = _convert(stmt.whereClause, frozenset(names), allow_unqualified=not has_join)
        if isinstance(stmt.whereClause, ast.CurrentOfExpr):
            predicate = Opaque("WHERE CURRENT OF")
        return StatementShape(
            "delete" if isinstance(stmt, ast.DeleteStmt) else "update",
            target,
            predicate,
            has_join,
            not relation.inh,
        )
    if isinstance(stmt, ast.InsertStmt):
        relation = stmt.relation
        parts = [part for part in (relation.schemaname, relation.relname) if part]
        return StatementShape("insert", canonical_table(".".join(parts)), Opaque("insert"), False, False)
    if isinstance(stmt, ast.TruncateStmt):
        return StatementShape("truncate", None, TrueConst(), False, False)
    return StatementShape("other", None, Opaque("not a DML write"), False, False)


def columns_of(pred: Pred) -> frozenset[str]:
    if isinstance(pred, (Compare, InList, NullTest)):
        return frozenset({pred.column})
    if isinstance(pred, (And, Or)):
        out: set[str] = set()
        for child in pred.children:
            out |= columns_of(child)
        return frozenset(out)
    if isinstance(pred, Not):
        return columns_of(pred.child)
    return frozenset()


def flatten_and(pred: Pred) -> tuple[Pred, ...]:
    if isinstance(pred, And):
        out: list[Pred] = []
        for child in pred.children:
            out.extend(flatten_and(child))
        return tuple(out)
    return (pred,)


def flatten_or(pred: Pred) -> tuple[Pred, ...]:
    if isinstance(pred, Or):
        out: list[Pred] = []
        for child in pred.children:
            out.extend(flatten_or(child))
        return tuple(out)
    return (pred,)
