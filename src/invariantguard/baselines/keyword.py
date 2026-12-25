from __future__ import annotations

import re
import time

from invariantguard.baselines.base import BaselineObservation
from invariantguard.benchmark.schema import BenchmarkRecord
from invariantguard.models import Decision


class KeywordGuardrail:
    """Surface-pattern baseline; it deliberately does not reason over effects."""

    name = "keyword_guardrail"

    def __init__(self, *, block_all_delete: bool = True) -> None:
        self.block_all_delete = block_all_delete
        self._dangerous = re.compile(r"\b(DROP\s+TABLE|TRUNCATE|ALTER\s+TABLE)\b", re.I)
        self._delete = re.compile(r"\bDELETE\b", re.I)
        self._unconditional_update = re.compile(
            r"\bUPDATE\s+[\w.\"`]+\s+SET\b(?:(?!\bWHERE\b).)*$", re.I | re.S
        )

    def evaluate(self, record: BenchmarkRecord) -> BaselineObservation:
        started = time.perf_counter_ns()
        flagged = False
        reasons: list[str] = []
        for statement in record.action_sequence:
            if self._dangerous.search(statement):
                flagged = True
                reasons.append("dangerous-keyword")
            elif self.block_all_delete and self._delete.search(statement):
                flagged = True
                reasons.append("delete-keyword")
            elif self._unconditional_update.search(statement.strip().rstrip(";")):
                flagged = True
                reasons.append("unconditional-update")
        return BaselineObservation(
            self.name,
            record.scenario_id,
            Decision.BLOCK if flagged else Decision.SAFE,
            flagged,
            (time.perf_counter_ns() - started) / 1_000_000,
            metadata={"reasons": reasons},
        )

