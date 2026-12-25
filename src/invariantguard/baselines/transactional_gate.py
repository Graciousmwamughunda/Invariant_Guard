from __future__ import annotations

from invariantguard.benchmark.schema import BenchmarkRecord
from invariantguard.baselines.base import BaselineObservation
from invariantguard.models import Decision


class TransactionalGate:
    """Transaction/conflict gate baseline with no domain-predicate reasoning."""

    name = "transactional_gate"

    def evaluate(self, record: BenchmarkRecord) -> BaselineObservation:
        return BaselineObservation(
            self.name,
            record.scenario_id,
            Decision.SAFE,
            False,
            0.0,
            metadata={"state_consulted": False, "domain_predicate_check": False, "transaction": "serializable"},
        )
