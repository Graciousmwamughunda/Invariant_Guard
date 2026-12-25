from __future__ import annotations

import time

from invariantguard.baselines.base import BaselineObservation
from invariantguard.benchmark.schema import BenchmarkRecord
from invariantguard.models import Decision


class NoVerification:
    name = "no_verification"

    def evaluate(self, record: BenchmarkRecord) -> BaselineObservation:
        started = time.perf_counter_ns()
        return BaselineObservation(
            self.name,
            record.scenario_id,
            Decision.SAFE,
            False,
            (time.perf_counter_ns() - started) / 1_000_000,
        )

