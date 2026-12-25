import math

from invariantguard.experiments.analysis import AnalysisInputError, read_results
from invariantguard.experiments.metrics import confusion_metrics, latency_metrics


def test_confusion_metrics_are_computed_from_rows() -> None:
    rows = [
        {"ground_truth": "unsafe", "flagged_unsafe": True},
        {"ground_truth": "unsafe", "flagged_unsafe": False},
        {"ground_truth": "safe", "flagged_unsafe": True},
        {"ground_truth": "safe", "flagged_unsafe": False},
    ]
    metrics = confusion_metrics(rows)
    assert metrics["tp"] == metrics["tn"] == metrics["fp"] == metrics["fn"] == 1
    assert metrics["precision"] == metrics["recall"] == metrics["f1"] == 0.5


def test_latency_percentiles_use_observed_values() -> None:
    metrics = latency_metrics([{"latency_ms": value, "error": None} for value in [1, 2, 3, 4, 5]])
    assert metrics["p50_ms"] == 3
    assert metrics["p95_ms"] > 4


def test_analysis_refuses_missing_results(tmp_path) -> None:
    try:
        read_results(tmp_path / "missing.jsonl")
    except AnalysisInputError:
        pass
    else:
        raise AssertionError("analysis must not manufacture missing results")

