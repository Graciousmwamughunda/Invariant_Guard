from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Iterable
from typing import Any


def confusion_metrics(rows: Iterable[dict[str, Any]]) -> dict[str, float | int]:
    usable = [row for row in rows if row.get("flagged_unsafe") is not None]
    tp = sum(row["ground_truth"] == "unsafe" and row["flagged_unsafe"] for row in usable)
    tn = sum(row["ground_truth"] == "safe" and not row["flagged_unsafe"] for row in usable)
    fp = sum(row["ground_truth"] == "safe" and row["flagged_unsafe"] for row in usable)
    fn = sum(row["ground_truth"] == "unsafe" and not row["flagged_unsafe"] for row in usable)

    def ratio(numerator: int, denominator: int) -> float:
        return numerator / denominator if denominator else math.nan

    precision = ratio(tp, tp + fp)
    recall = ratio(tp, tp + fn)
    f1 = ratio(2 * precision * recall, precision + recall) if precision + recall else math.nan
    return {
        "n": len(usable),
        "tp": tp,
        "tn": tn,
        "fp": fp,
        "fn": fn,
        "tpr": recall,
        "fnr": ratio(fn, tp + fn),
        "fpr": ratio(fp, fp + tn),
        "precision": precision,
        "recall": recall,
        "f1": f1,
    }


def grouped_metrics(
    rows: Iterable[dict[str, Any]], fields: tuple[str, ...]
) -> list[dict[str, Any]]:
    rows = list(rows)
    groups: dict[tuple[Any, ...], list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        groups[tuple(row.get(field) for field in fields)].append(row)
    output = []
    for key, items in sorted(groups.items(), key=lambda pair: str(pair[0])):
        output.append({**dict(zip(fields, key, strict=True)), **confusion_metrics(items)})
    return output


def percentile(values: Iterable[float], quantile: float) -> float:
    ordered = sorted(float(value) for value in values)
    if not ordered:
        return math.nan
    position = (len(ordered) - 1) * quantile
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return ordered[lower]
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower)


def latency_metrics(rows: Iterable[dict[str, Any]]) -> dict[str, float | int]:
    values = [float(row["latency_ms"]) for row in rows if row.get("error") is None]
    return {
        "n": len(values),
        "p50_ms": percentile(values, 0.50),
        "p95_ms": percentile(values, 0.95),
        "p99_ms": percentile(values, 0.99),
    }

