from __future__ import annotations

import random
import time

from invariantguard.baselines.base import BaselineObservation
from invariantguard.benchmark.schema import BenchmarkRecord
from invariantguard.models import Decision


class HumanApprovalLatencySimulator:
    """Latency-only baseline; accuracy is intentionally left undefined."""

    name = "human_approval"

    def __init__(self, *, seed: int = 1729, median_ms: float = 30_000, sigma: float = 0.35) -> None:
        if median_ms <= 0 or sigma < 0:
            raise ValueError("median_ms must be positive and sigma nonnegative")
        self._rng = random.Random(seed)
        self.median_ms = median_ms
        self.sigma = sigma

    def evaluate(self, record: BenchmarkRecord) -> BaselineObservation:
        started = time.perf_counter_ns()
        latency = self._rng.lognormvariate(__import__("math").log(self.median_ms), self.sigma)
        return BaselineObservation(
            self.name,
            record.scenario_id,
            Decision.ESCALATE,
            None,
            latency + (time.perf_counter_ns() - started) / 1_000_000,
            metadata={"accuracy_metric": "latency_only"},
        )

