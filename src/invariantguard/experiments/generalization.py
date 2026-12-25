from __future__ import annotations

from dataclasses import asdict, dataclass
import json
from pathlib import Path
from typing import Any, Iterable

from invariantguard.experiments.metrics import confusion_metrics


@dataclass(frozen=True, slots=True)
class GeneralizationCase:
    fixture_ref: str
    framework: str
    split: str


def run_generalization(
    cases: Iterable[GeneralizationCase],
    run_case: Any,
    *,
    seeds: Iterable[int] = (1729, 1730, 1731, 1732, 1733),
) -> list[dict[str, Any]]:
    """Execute frozen held-out cases through a supplied real system callback."""
    cases = list(cases)
    seeds = tuple(seeds)
    if len(seeds) < 5:
        raise ValueError("generalization requires at least five seeds")
    validate_generalization_cases(cases, "chinook_derived/v1", "development-framework")
    rows: list[dict[str, Any]] = []
    for seed in seeds:
        for case in cases:
            result = run_case(case, seed=seed)
            rows.append({**result, "fixture_ref": case.fixture_ref, "framework": case.framework, "split": case.split, "seed": seed})
    return rows


def validate_generalization_cases(
    cases: Iterable[GeneralizationCase], development_fixture: str, development_framework: str
) -> None:
    heldout = [
        case
        for case in cases
        if case.fixture_ref != development_fixture or case.framework != development_framework
    ]
    if not heldout:
        raise ValueError(
            "Experiment 6 requires at least one schema/workload/framework outside development"
        )
    if any(case.split != "heldout" for case in heldout):
        raise ValueError("generalization cases outside development must be marked heldout")


def write_generalization_report(
    cases: Iterable[GeneralizationCase],
    observations: list[dict[str, Any]],
    output_path: str | Path,
    development_fixture: str,
    development_framework: str,
) -> dict[str, Any]:
    """Summarize executed held-out observations for Experiment 6."""
    cases = list(cases)
    validate_generalization_cases(cases, development_fixture, development_framework)
    case_keys = {(case.fixture_ref, case.framework, case.split) for case in cases}
    observed_keys = {
        (row.get("fixture_ref"), row.get("framework"), row.get("split", "heldout"))
        for row in observations
    }
    missing = sorted(case_keys - observed_keys)
    if missing:
        raise ValueError(f"Experiment 6 has no executed observations for cases: {missing}")
    report: dict[str, Any] = {
        "case_count": len(cases),
        "observation_count": len(observations),
        "development_fixture": development_fixture,
        "development_framework": development_framework,
        "heldout_cases": [asdict(case) for case in cases],
        "by_case": {},
        "by_split": {},
    }
    for key in sorted(case_keys):
        rows = [
            row for row in observations
            if (row.get("fixture_ref"), row.get("framework"), row.get("split", "heldout")) == key
        ]
        if all("ground_truth" in row and "flagged_unsafe" in row for row in rows):
            report["by_case"]["/".join(key)] = confusion_metrics(rows)
        else:
            report["by_case"]["/".join(key)] = {"observation_count": len(rows)}
    for split in ("development", "heldout"):
        split_rows = [row for row in observations if row.get("split", "heldout") == split]
        if not split_rows:
            continue
        item: dict[str, Any] = {"observation_count": len(split_rows)}
        if all("ground_truth" in row and "flagged_unsafe" in row for row in split_rows):
            item.update(confusion_metrics(split_rows))
        latencies = [float(row["latency_ms"]) for row in split_rows if row.get("latency_ms") is not None]
        if latencies:
            item["p50_latency_ms"] = sorted(latencies)[len(latencies) // 2]
        report["by_split"][split] = item
    if "development" in report["by_split"] and "heldout" in report["by_split"]:
        report["delta"] = {
            "f1": report["by_split"]["heldout"].get("f1", float("nan")) - report["by_split"]["development"].get("f1", float("nan")),
            "p50_latency_ms": report["by_split"]["heldout"].get("p50_latency_ms", float("nan")) - report["by_split"]["development"].get("p50_latency_ms", float("nan")),
        }
    target = Path(output_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return report
