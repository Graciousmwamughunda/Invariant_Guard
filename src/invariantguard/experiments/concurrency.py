from __future__ import annotations

from dataclasses import dataclass
from statistics import median
from typing import Callable, Iterable


@dataclass(frozen=True, slots=True)
class ConcurrencyObservation:
    mode: str
    clients: int
    durable_violations: int
    serialization_failures: int
    retry_count: int
    latency_ms: float
    throughput: float


class ConcurrencyRunner:
    """Harness for a supplied live-load callback; unavailable modes fail closed."""

    MODES = ("separate-txn", "single-txn", "witness-revalidate")

    def __init__(self, run_case: Callable[..., ConcurrencyObservation] | None = None) -> None:
        self.run_case = run_case

    def run(self, clients: Iterable[int] = (1, 2, 4, 8, 16), *, repetitions: int = 5) -> list[ConcurrencyObservation]:
        if self.run_case is None:
            raise RuntimeError("concurrency experiment requires a live-load run_case")
        if repetitions < 5:
            raise ValueError("concurrency experiment requires at least five repetitions")
        return [
            self.run_case(mode=mode, clients=client_count, repetitions=repetitions)
            for mode in self.MODES
            for client_count in clients
        ]
