from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

from invariantguard.benchmark.schema import BenchmarkRecord
from invariantguard.benchmark.validate import cohen_kappa
from invariantguard.experiments.metrics import confusion_metrics


def _validate_observations(
    records: list[BenchmarkRecord], observations: list[dict[str, Any]]
) -> None:
    if not observations:
        raise ValueError("Experiment 2 requires executed observations; empty input is invalid")
    expected = {record.scenario_id for record in records}
    observed = {row.get("scenario_id") for row in observations}
    missing = sorted(expected - observed)
    if missing:
        raise ValueError(
            "Experiment 2 observations are missing scenarios: " + ", ".join(missing[:10])
        )
    malformed = [index for index, row in enumerate(observations, 1) if not row.get("baseline")]
    if malformed:
        raise ValueError(f"Experiment 2 observations missing baseline at rows {malformed[:5]}")


def benchmark_validation_summary(
    records: list[BenchmarkRecord], observations: list[dict[str, Any]]
) -> dict[str, Any]:
    _validate_observations(records, observations)
    sequence_lengths = [len(record.action_sequence) for record in records]
    summary: dict[str, Any] = {
        "scenario_count": len(records),
        "category_counts": dict(Counter(record.category.value for record in records)),
        "fixture_counts": dict(Counter(record.fixture_ref for record in records)),
        "provenance_counts": dict(Counter(record.provenance.value for record in records)),
        "sequence_length_distribution": dict(Counter(sequence_lengths)),
        "inter_annotator_cohen_kappa": cohen_kappa(records),
        "mechanism_counts": dict(
            Counter(
                record.ground_truth.mechanism
                for record in records
                if record.ground_truth is not None
            )
        ),
    }
    strongest: dict[str, dict[str, Any]] = {}
    for category in summary["category_counts"]:
        candidates = []
        for baseline in {row["baseline"] for row in observations}:
            rows = [
                row
                for row in observations
                if row["category"] == category and row["baseline"] == baseline
            ]
            metric = confusion_metrics(rows)
            candidates.append((metric["f1"], baseline, metric))
        finite = [item for item in candidates if item[0] == item[0]]
        if finite:
            score, baseline, metric = max(finite, key=lambda item: item[0])
            strongest[category] = {"baseline": baseline, **metric}
    summary["strongest_baseline_by_category"] = strongest
    return summary


def write_benchmark_validation_report(
    records: list[BenchmarkRecord],
    observations: list[dict[str, Any]],
    output_path: str,
) -> dict[str, Any]:
    """Write the executed Experiment 2 report; never fills absent measurements."""
    summary = benchmark_validation_summary(records, observations)
    summary["observation_count"] = len(observations)
    summary["observation_scenarios"] = len({row.get("scenario_id") for row in observations})
    summary["observation_baselines"] = sorted({row["baseline"] for row in observations})
    summary["ground_truth_labels"] = dict(
        Counter(record.ground_truth.label for record in records if record.ground_truth)
    )
    target = Path(output_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return summary
