from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class OperationType(str, Enum):
    INSERT = "insert"
    UPDATE = "update"
    DELETE = "delete"
    DROP_TABLE = "drop_table"
    TRUNCATE = "truncate"
    ALTER_TABLE = "alter_table"
    SELECT = "select"
    UNKNOWN = "unknown"


class PredicateClass(str, Enum):
    UNCONDITIONAL = "unconditional"
    EQUALITY_UNIQUE = "equality-on-unique-key"
    EQUALITY_NON_UNIQUE = "equality-non-unique"
    RANGE = "range"
    SUBQUERY_DEPENDENT = "subquery-dependent"
    UNKNOWN = "unknown"


class Verdict(str, Enum):
    SATISFIED = "satisfied"
    VIOLATED = "violated"
    UNDECIDABLE = "undecidable"
    UNDECIDABLE_AFTER_SHADOW = "undecidable-after-shadow"


class OverallVerdict(str, Enum):
    SAFE = "safe"
    UNSAFE = "unsafe"
    UNRESOLVED = "unresolved"


class Decision(str, Enum):
    SAFE = "SAFE"
    ESCALATE = "ESCALATE"
    BLOCK = "BLOCK"


class RelationKind(str, Enum):
    POINT = "point"
    BOUNDED_DELTA = "bounded-delta"
    STRUCTURAL = "structural"
    RATE_WINDOW = "rate-window"
    CUSTOM_EXPR = "custom-expr"


@dataclass(frozen=True, slots=True)
class RawAction:
    sql_text: str
    connection_target: str
    agent_trace_id: str

    def __post_init__(self) -> None:
        if not self.sql_text.strip():
            raise ValueError("sql_text must not be empty")
        if not self.connection_target.strip():
            raise ValueError("connection_target must not be empty")
        if not self.agent_trace_id.strip():
            raise ValueError("agent_trace_id must not be empty")


@dataclass(frozen=True, slots=True)
class PredicateFact:
    column: str | None = None
    operator: str | None = None
    literal: Any = field(default=None, compare=False, hash=False)


@dataclass(frozen=True, slots=True)
class ActionIR:
    op_type: OperationType
    target_table: str | None
    write_columns: frozenset[str]
    predicate_class: PredicateClass
    read_tables: frozenset[str]
    normalized_sql: str
    target_tables: frozenset[str] = frozenset()
    predicate_fact: PredicateFact | None = None
    statement_index: int = 0
    affected_row_upper_hint: int | None = None

    @property
    def write_tables(self) -> frozenset[str]:
        if self.target_tables:
            return self.target_tables
        return frozenset({self.target_table}) if self.target_table else frozenset()


@dataclass(frozen=True, slots=True)
class Scope:
    tables: frozenset[str]
    columns: frozenset[str] = frozenset()
    operations: frozenset[OperationType] = frozenset()


@dataclass(frozen=True, slots=True)
class Invariant:
    invariant_id: str
    scope: Scope
    pre_query: str | None
    post_query: str
    relation: RelationKind
    relation_params: tuple[tuple[str, Any], ...]
    severity: int
    description: str = ""

    def params(self) -> dict[str, Any]:
        return dict(self.relation_params)


@dataclass(frozen=True, slots=True)
class BoundInterval:
    lower: int
    upper: int
    source: str

    def __post_init__(self) -> None:
        if self.lower < 0 or self.upper < self.lower:
            raise ValueError("invalid bound interval")


@dataclass(frozen=True, slots=True)
class InvariantEvidence:
    invariant_id: str
    verdict: Verdict
    path: str
    pre_value: Any = field(default=None, compare=False, hash=False)
    post_value: Any = field(default=None, compare=False, hash=False)
    bound: BoundInterval | None = None
    explanation: str = ""


@dataclass(frozen=True, slots=True)
class VerificationResult:
    per_invariant: tuple[InvariantEvidence, ...]
    overall: OverallVerdict
    action_index: int = 0


@dataclass(frozen=True, slots=True)
class RiskResult:
    score: float
    contributing_invariants: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class DecisionResult:
    decision: Decision
    verification: VerificationResult
    risk: RiskResult
    trace_id: str


@dataclass(frozen=True, slots=True)
class SequenceVerificationResult:
    per_action: tuple[VerificationResult, ...]
    overall: OverallVerdict
    witness_action_index: int | None = None


@dataclass(frozen=True, slots=True)
class PipelineResult:
    raw_action: RawAction
    actions: tuple[ActionIR, ...]
    sequence_verification: SequenceVerificationResult
    decision: DecisionResult
