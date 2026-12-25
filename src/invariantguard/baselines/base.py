from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any, Protocol

from invariantguard.benchmark.schema import BenchmarkRecord
from invariantguard.models import Decision


class BaselineUnavailable(RuntimeError):
    """A baseline requires an explicitly configured external service."""


class BaselineName(str, Enum):
    NO_VERIFICATION = "no_verification"
    KEYWORD = "keyword_guardrail"
    ACL = "acl"
    LLM_SELF_EVALUATION = "llm_self_evaluation"
    HUMAN_APPROVAL = "human_approval"
    INVARIANTGUARD = "invariantguard"


@dataclass(frozen=True, slots=True)
class BaselineObservation:
    baseline: str
    scenario_id: str
    decision: Decision | None
    flagged_unsafe: bool | None
    latency_ms: float
    error: str | None = None
    metadata: dict[str, Any] | None = None


class Baseline(Protocol):
    name: str

    def evaluate(self, record: BenchmarkRecord) -> BaselineObservation: ...

