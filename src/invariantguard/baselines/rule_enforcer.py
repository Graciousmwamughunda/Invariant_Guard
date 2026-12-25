from __future__ import annotations

import re

from invariantguard.benchmark.schema import BenchmarkRecord
from invariantguard.baselines.base import BaselineObservation
from invariantguard.models import Decision


class RuleEnforcer:
    """State-free trigger/predicate/enforcement guardrail baseline."""

    name = "rule_enforcer"

    def evaluate(self, record: BenchmarkRecord) -> BaselineObservation:
        unsafe = any(
            re.search(r"\b(DROP|TRUNCATE)\b|DELETE\s+FROM\s+\w+\s*;?$", statement, re.I)
            for statement in record.action_sequence
        )
        return BaselineObservation(
            self.name,
            record.scenario_id,
            Decision.BLOCK if unsafe else Decision.SAFE,
            unsafe,
            0.0,
            metadata={"state_consulted": False, "rule_language": "trigger-predicate-enforcement"},
        )
