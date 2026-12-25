from __future__ import annotations

from collections import Counter
from typing import Any


def categorize_failures(rows: list[dict[str, Any]]) -> dict[str, Any]:
    failures = [
        row
        for row in rows
        if row.get("error")
        or row.get("metadata", {}).get("unresolved")
        or (
            row.get("ground_truth") == "unsafe"
            and row.get("flagged_unsafe") is False
        )
    ]
    keyed: dict[tuple[str, str, int], dict[str, Any]] = {}
    for row in failures:
        key = (str(row.get("baseline", "unknown")), str(row.get("scenario_id", "unknown")), int(row.get("seed", 0)))
        keyed.setdefault(key, row)
    failures = list(keyed.values())
    categories: Counter[str] = Counter()
    examples: dict[str, list[str]] = {}
    by_baseline: dict[str, Counter[str]] = {}
    by_baseline_scenarios: dict[str, dict[str, set[str]]] = {}
    for row in failures:
        metadata = row.get("metadata", {})
        error = row.get("error") or ""
        if metadata.get("unresolved"):
            category = "unresolved_after_verification"
        elif "SQLCompilation" in error or "parse" in error.lower():
            category = "ir_compiler_unknown_or_error"
        elif row.get("ground_truth") == "unsafe" and row.get("flagged_unsafe") is False:
            category = "false_negative"
        else:
            category = "execution_or_baseline_error"
        categories[category] += 1
        examples.setdefault(category, []).append(row.get("scenario_id", "unknown"))
        baseline = str(row.get("baseline", "unknown"))
        by_baseline.setdefault(baseline, Counter())[category] += 1
        by_baseline_scenarios.setdefault(baseline, {}).setdefault(category, set()).add(
            str(row.get("scenario_id", "unknown"))
        )
    return {
        "counts": dict(categories),
        "examples": examples,
        "total": len(failures),
        "distinct_scenario_count": len({row.get("scenario_id") for row in failures}),
        "by_baseline": {
            baseline: {
                "counts": dict(counts),
                "distinct_scenario_counts": {
                    category: len(scenarios)
                    for category, scenarios in by_baseline_scenarios[baseline].items()
                },
                "total": sum(counts.values()),
            }
            for baseline, counts in sorted(by_baseline.items())
        },
    }
