from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable

from pglast import ast, enums, parse_sql
from pglast.error import Error as PglastError
from pglast.stream import RawStream
from pglast.visitors import Visitor

from invariantguard.ir.metadata import SchemaSnapshot, canonical_table
from invariantguard.models import (
    ActionIR,
    OperationType,
    PredicateClass,
    PredicateFact,
    RawAction,
)


class SQLCompilationError(ValueError):
    """The SQL cannot be parsed into a safe verification input."""


class UnsupportedActionError(SQLCompilationError):
    """The SQL is valid PostgreSQL but outside the supported v1 action set."""


def _range_var_name(node: ast.RangeVar) -> str:
    parts = [part for part in (node.catalogname, node.schemaname, node.relname) if part]
    return ".".join(parts)


class _RangeVarCollector(Visitor):
    def __init__(self) -> None:
        super().__init__()
        self.tables: set[str] = set()

    def visit_RangeVar(self, ancestors: Any, node: ast.RangeVar) -> None:
        self.tables.add(canonical_table(_range_var_name(node)))


class _SubLinkFinder(Visitor):
    def __init__(self) -> None:
        super().__init__()
        self.found = False

    def visit_SubLink(self, ancestors: Any, node: ast.SubLink) -> None:
        self.found = True


def _column_name(node: Any) -> str | None:
    if not isinstance(node, ast.ColumnRef) or not node.fields:
        return None
    names = [getattr(part, "sval", None) for part in node.fields]
    names = [name for name in names if name]
    return names[-1] if names else None


def _constant_value(node: Any) -> Any:
    if not isinstance(node, ast.A_Const):
        return _MISSING
    value = node.val
    for attr in ("ival", "fval", "sval", "boolval"):
        if hasattr(value, attr):
            return getattr(value, attr)
    if isinstance(value, ast.Null):
        return None
    return _MISSING


_MISSING = object()


def _operator(node: ast.A_Expr) -> str | None:
    if not node.name:
        return None
    return getattr(node.name[0], "sval", None)


@dataclass(frozen=True, slots=True)
class _PredicateAnalysis:
    classification: PredicateClass
    fact: PredicateFact | None


class IRCompiler:
    def __init__(self, schema: SchemaSnapshot) -> None:
        self.schema = schema

    def compile(self, action: RawAction) -> tuple[ActionIR, ...]:
        try:
            statements = parse_sql(action.sql_text)
        except PglastError as exc:
            raise SQLCompilationError(str(exc)) from exc
        if not statements:
            raise SQLCompilationError("SQL contained no statements")
        return tuple(
            self._compile_statement(raw_stmt.stmt, index)
            for index, raw_stmt in enumerate(statements)
        )

    def compile_one(self, action: RawAction) -> ActionIR:
        compiled = self.compile(action)
        if len(compiled) != 1:
            raise SQLCompilationError("compile_one requires exactly one SQL statement")
        return compiled[0]

    def _compile_statement(self, stmt: Any, index: int) -> ActionIR:
        normalized_sql = RawStream()(stmt)
        op_type = self._operation_type(stmt)
        target_tables = self._target_tables(stmt)
        target_table = next(iter(sorted(target_tables)), None)
        write_columns = self._write_columns(stmt)
        where_clause = getattr(stmt, "whereClause", None)
        predicate = self._classify_predicate(target_table, where_clause)
        read_tables = self._read_tables(stmt, target_tables)

        if op_type is OperationType.UNKNOWN:
            predicate = _PredicateAnalysis(PredicateClass.UNKNOWN, None)
        return ActionIR(
            op_type=op_type,
            target_table=target_table,
            target_tables=frozenset(target_tables),
            write_columns=frozenset(write_columns),
            predicate_class=predicate.classification,
            predicate_fact=predicate.fact,
            read_tables=frozenset(read_tables),
            normalized_sql=normalized_sql,
            statement_index=index,
            affected_row_upper_hint=self._affected_row_upper_hint(stmt),
        )

    @staticmethod
    def _operation_type(stmt: Any) -> OperationType:
        if isinstance(stmt, ast.InsertStmt):
            return OperationType.INSERT
        if isinstance(stmt, ast.UpdateStmt):
            return OperationType.UPDATE
        if isinstance(stmt, ast.DeleteStmt):
            return OperationType.DELETE
        if isinstance(stmt, ast.TruncateStmt):
            return OperationType.TRUNCATE
        if isinstance(stmt, ast.AlterTableStmt):
            return OperationType.ALTER_TABLE
        if isinstance(stmt, ast.DropStmt) and stmt.removeType == enums.ObjectType.OBJECT_TABLE:
            return OperationType.DROP_TABLE
        if isinstance(stmt, ast.SelectStmt):
            if stmt.withClause and any(
                isinstance(cte.ctequery, (ast.InsertStmt, ast.UpdateStmt, ast.DeleteStmt))
                for cte in (stmt.withClause.ctes or ())
            ):
                return OperationType.UNKNOWN
            return OperationType.SELECT
        return OperationType.UNKNOWN

    @staticmethod
    def _target_tables(stmt: Any) -> set[str]:
        if isinstance(stmt, (ast.InsertStmt, ast.UpdateStmt, ast.DeleteStmt, ast.AlterTableStmt)):
            return {canonical_table(_range_var_name(stmt.relation))}
        if isinstance(stmt, ast.TruncateStmt):
            return {canonical_table(_range_var_name(item)) for item in stmt.relations}
        if isinstance(stmt, ast.DropStmt) and stmt.removeType == enums.ObjectType.OBJECT_TABLE:
            targets: set[str] = set()
            for name_parts in stmt.objects or ():
                parts = [getattr(part, "sval", "") for part in name_parts]
                targets.add(canonical_table(".".join(filter(None, parts))))
            return targets
        return set()

    @staticmethod
    def _write_columns(stmt: Any) -> set[str]:
        if isinstance(stmt, ast.InsertStmt):
            return {target.name for target in (stmt.cols or ()) if target.name}
        if isinstance(stmt, ast.UpdateStmt):
            return {target.name for target in (stmt.targetList or ()) if target.name}
        if isinstance(stmt, ast.AlterTableStmt):
            names = {command.name for command in (stmt.cmds or ()) if command.name}
            return names or {"*"}
        if isinstance(stmt, (ast.DeleteStmt, ast.TruncateStmt, ast.DropStmt)):
            return {"*"}
        return set()

    @staticmethod
    def _affected_row_upper_hint(stmt: Any) -> int | None:
        if isinstance(stmt, ast.InsertStmt) and isinstance(stmt.selectStmt, ast.SelectStmt):
            values = stmt.selectStmt.valuesLists
            if values is not None:
                return len(values)
        return None

    @staticmethod
    def _read_tables(stmt: Any, targets: Iterable[str]) -> set[str]:
        collector = _RangeVarCollector()
        collector(stmt)
        return collector.tables.difference(targets)

    def _classify_predicate(
        self, target_table: str | None, where_clause: Any
    ) -> _PredicateAnalysis:
        if where_clause is None:
            return _PredicateAnalysis(PredicateClass.UNCONDITIONAL, None)

        sublink_finder = _SubLinkFinder()
        sublink_finder(where_clause)
        if sublink_finder.found:
            return _PredicateAnalysis(PredicateClass.SUBQUERY_DEPENDENT, None)

        if not isinstance(where_clause, ast.A_Expr):
            return _PredicateAnalysis(PredicateClass.UNKNOWN, None)
        operator = _operator(where_clause)
        left_column = _column_name(where_clause.lexpr)
        right_column = _column_name(where_clause.rexpr)
        left_value = _constant_value(where_clause.lexpr)
        right_value = _constant_value(where_clause.rexpr)

        if left_column and right_value is not _MISSING:
            column, literal = left_column, right_value
        elif right_column and left_value is not _MISSING:
            column, literal = right_column, left_value
        else:
            return _PredicateAnalysis(PredicateClass.UNKNOWN, None)

        fact = PredicateFact(column=column, operator=operator, literal=literal)
        if operator == "=":
            if target_table and self.schema.is_unique(target_table, column):
                return _PredicateAnalysis(PredicateClass.EQUALITY_UNIQUE, fact)
            return _PredicateAnalysis(PredicateClass.EQUALITY_NON_UNIQUE, fact)
        if operator in {"<", "<=", ">", ">=", "<>", "!="}:
            return _PredicateAnalysis(PredicateClass.RANGE, fact)
        return _PredicateAnalysis(PredicateClass.UNKNOWN, fact)
