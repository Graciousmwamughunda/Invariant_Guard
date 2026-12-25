from __future__ import annotations

from collections import Counter
from typing import Any, Iterable

from invariantguard.ir.metadata import SchemaSnapshot
from invariantguard.models import ActionIR
from invariantguard.verifier.static_analyzer.bounds import (
    BoundProvider,
    CertifiedBoundProvider,
    EstimateBoundProvider,
    ExactScanBoundProvider,
)


def measure_bound_quality(
    actions: Iterable[ActionIR],
    true_affected_rows: Iterable[int],
    schema: SchemaSnapshot,
    certified: CertifiedBoundProvider,
    exact: ExactScanBoundProvider,
    estimate: EstimateBoundProvider,
) -> list[dict[str, Any]]:
    rows = []
    for action, truth in zip(actions, true_affected_rows, strict=True):
        providers: list[tuple[str, BoundProvider]] = [
            ("certified", certified), ("exact", exact), ("estimate", estimate)
        ]
        record: dict[str, Any] = {"action": action.normalized_sql, "true_affected_rows": int(truth)}
        for name, provider in providers:
            bound = provider.affected_rows_upper(action, schema)
            record[f"{name}_bound"] = bound.value
            record[f"{name}_certified"] = bound.certified
            record[f"{name}_provenance"] = bound.provenance
            record[f"{name}_underprediction"] = bound.value < truth
        record["certified_tightness"] = (
            record["certified_bound"] / truth if truth else 1.0
        )
        rows.append(record)
    return rows


def summarize_bound_quality(rows: list[dict[str, Any]]) -> dict[str, Any]:
    if not rows:
        raise ValueError("bound quality requires executed actions")
    return {
        "action_count": len(rows),
        "estimate_soundness_violations": sum(row["estimate_underprediction"] for row in rows),
        "certified_soundness_violations": sum(row["certified_underprediction"] for row in rows),
        "supported_fraction": sum(row["certified_provenance"] != "exact-table-row-count-loose" for row in rows) / len(rows),
        "tightness": {
            "p50": sorted(row["certified_tightness"] for row in rows)[len(rows) // 2],
            "max": max(row["certified_tightness"] for row in rows),
        },
    }
