from __future__ import annotations

from collections.abc import Iterable

from invariantguard.baselines.base import Baseline, BaselineObservation, BaselineUnavailable
from invariantguard.benchmark.schema import BenchmarkRecord


def run_baseline(
    baseline: Baseline, records: Iterable[BenchmarkRecord]
) -> list[BaselineObservation]:
    observations: list[BaselineObservation] = []
    for record in records:
        try:
            observations.append(baseline.evaluate(record))
        except BaselineUnavailable as exc:
            observations.append(
                BaselineObservation(
                    getattr(baseline, "name", type(baseline).__name__),
                    record.scenario_id,
                    None,
                    None,
                    0.0,
                    error=str(exc),
                )
            )
    return observations

