from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from pglast import ast, parse_sql
from pglast.error import Error as PglastError
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from invariantguard.ir.metadata import canonical_table
from invariantguard.invariants.restricted_expr import validate_expression
from invariantguard.models import Invariant, OperationType, RelationKind, Scope


class InvariantConfigError(ValueError):
    pass


class ScopeSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tables: list[str] = Field(min_length=1)
    columns: list[str] = Field(default_factory=list)
    operations: list[OperationType] = Field(default_factory=list)


class InvariantSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, pattern=r"^[A-Za-z][A-Za-z0-9_.-]*$")
    description: str = ""
    scope: ScopeSpec
    pre_query: str | None = None
    post_query: str = Field(min_length=1)
    relation: RelationKind
    params: dict[str, Any] = Field(default_factory=dict)
    severity: int = Field(ge=1, le=10)

    @field_validator("pre_query", "post_query")
    @classmethod
    def queries_must_be_single_selects(cls, query: str | None) -> str | None:
        if query is None:
            return query
        try:
            parsed = parse_sql(query)
        except PglastError as exc:
            raise ValueError(f"invalid invariant query: {exc}") from exc
        if len(parsed) != 1 or not isinstance(parsed[0].stmt, ast.SelectStmt):
            raise ValueError("invariant queries must contain exactly one SELECT statement")
        return query


class InvariantDocument(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=1)
    invariants: list[InvariantSpec] = Field(min_length=1)


def _freeze(value: Any) -> Any:
    if isinstance(value, dict):
        return tuple(sorted((str(key), _freeze(item)) for key, item in value.items()))
    if isinstance(value, list):
        return tuple(_freeze(item) for item in value)
    if isinstance(value, set):
        return tuple(sorted(_freeze(item) for item in value))
    return value


def load_invariants(source: str | Path | dict[str, Any]) -> tuple[Invariant, ...]:
    try:
        if isinstance(source, Path):
            raw = yaml.safe_load(source.read_text(encoding="utf-8"))
        elif isinstance(source, str):
            candidate = Path(source)
            if "\n" not in source and candidate.exists():
                raw = yaml.safe_load(candidate.read_text(encoding="utf-8"))
            else:
                raw = yaml.safe_load(source)
        else:
            raw = source
        document = InvariantDocument.model_validate(raw)
    except (OSError, yaml.YAMLError, ValidationError, TypeError) as exc:
        raise InvariantConfigError(str(exc)) from exc

    seen: set[str] = set()
    result: list[Invariant] = []
    for spec in document.invariants:
        if spec.id in seen:
            raise InvariantConfigError(f"duplicate invariant id: {spec.id}")
        seen.add(spec.id)
        if spec.relation is RelationKind.CUSTOM_EXPR:
            expression = spec.params.get("expression")
            if not isinstance(expression, str):
                raise InvariantConfigError(
                    f"custom-expr invariant {spec.id!r} requires params.expression"
                )
            validate_expression(expression)
        result.append(
            Invariant(
                invariant_id=spec.id,
                description=spec.description,
                scope=Scope(
                    tables=frozenset(canonical_table(table) for table in spec.scope.tables),
                    columns=frozenset(spec.scope.columns),
                    operations=frozenset(spec.scope.operations),
                ),
                pre_query=spec.pre_query,
                post_query=spec.post_query,
                relation=spec.relation,
                relation_params=tuple(
                    sorted((key, _freeze(value)) for key, value in spec.params.items())
                ),
                severity=spec.severity,
            )
        )
    return tuple(result)

