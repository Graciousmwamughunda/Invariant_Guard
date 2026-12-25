from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

import matplotlib.pyplot as plt
import pandas as pd

from invariantguard.experiments.metrics import confusion_metrics, latency_metrics
from invariantguard.experiments.scalability import validate_conference_profile


class AnalysisInputError(ValueError):
    pass


def bootstrap_ci(values: list[float], *, resamples: int = 10_000, seed: int = 1729) -> tuple[float, float]:
    """Percentile bootstrap 95% interval for a scalar metric."""
    if not values:
        return (float("nan"), float("nan"))
    rng = random.Random(seed)
    means = [
        sum(rng.choice(values) for _ in values) / len(values)
        for _ in range(resamples)
    ]
    means.sort()
    return means[int(0.025 * (len(means) - 1))], means[int(0.975 * (len(means) - 1))]


def paired_bootstrap_delta(
    left: list[float], right: list[float], *, resamples: int = 10_000, seed: int = 1729
) -> dict[str, float]:
    if len(left) != len(right) or not left:
        raise ValueError("paired bootstrap inputs must have equal non-zero length")
    deltas = [a - b for a, b in zip(left, right, strict=True)]
    low, high = bootstrap_ci(deltas, resamples=resamples, seed=seed)
    return {"estimate": sum(deltas) / len(deltas), "ci95_low": low, "ci95_high": high}


def read_results(path: str | Path) -> list[dict[str, Any]]:
    target = Path(path)
    if not target.exists() or target.stat().st_size == 0:
        raise AnalysisInputError("executed experiment results are required; placeholders are forbidden")
    rows = [json.loads(line) for line in target.read_text(encoding="utf-8").splitlines() if line]
    if not rows:
        raise AnalysisInputError("result file contains no observations")
    return rows


def build_table_1(rows: list[dict[str, Any]]) -> pd.DataFrame:
    table_rows = []
    for baseline in sorted({row["baseline"] for row in rows if row["baseline"] != "human_approval"}):
        baseline_rows = [row for row in rows if row["baseline"] == baseline]
        overall = confusion_metrics(baseline_rows)
        alarming = [row for row in baseline_rows if row["superficially_alarming_safe"]]
        item = {
            "baseline": baseline,
            **{f"overall_{k}": v for k, v in overall.items()},
            "accuracy_defined": bool(overall["n"]),
            "accuracy_note": (
                "latency_only; no correctness label by design" if not overall["n"] else ""
            ),
        }
        item["alarming_safe_fpr"] = confusion_metrics(alarming)["fpr"] if alarming else float("nan")
        for category in sorted({row["category"] for row in baseline_rows}):
            metric = confusion_metrics([row for row in baseline_rows if row["category"] == category])
            for key in ("precision", "recall", "f1"):
                item[f"{category}_{key}"] = metric[key]
        table_rows.append(item)
    return pd.DataFrame(table_rows)


def build_table_2(rows: list[dict[str, Any]]) -> pd.DataFrame:
    output = []
    for baseline in sorted({row["baseline"] for row in rows}):
        items = [row for row in rows if row["baseline"] == baseline]
        latency = latency_metrics(items)
        static_values = [
            bool(row["metadata"].get("static_only"))
            for row in items
            if row["baseline"] == "invariantguard"
        ]
        output.append(
            {
                "baseline": baseline,
                **latency,
                "static_path_fraction": (
                    sum(static_values) / len(static_values) if static_values else float("nan")
                ),
            }
        )
    return pd.DataFrame(output)


def build_table_3(ablation_rows: list[dict[str, Any]]) -> pd.DataFrame:
    output = []
    for configuration in sorted({row["configuration"] for row in ablation_rows}):
        items = [row for row in ablation_rows if row["configuration"] == configuration]
        overall = confusion_metrics(items)
        subtle = confusion_metrics(
            [row for row in items if row["category"] == "subtle_shadow"]
        )
        latency = latency_metrics(items)
        shadow_values = [
            bool(row.get("metadata", {}).get("shadow_required")) for row in items
        ]
        forced_disruption = sum(
            row["ground_truth"] == "safe" and row.get("decision") == "BLOCK"
            for row in items
        )
        output.append(
            {
                "configuration": configuration,
                "overall_f1": overall["f1"],
                "subtle_shadow_recall": subtle["recall"],
                "p50_ms": latency["p50_ms"],
                "p95_ms": latency["p95_ms"],
                "shadow_frequency": sum(shadow_values) / len(shadow_values),
                "forced_safe_case_blocks": forced_disruption,
            }
        )
    return pd.DataFrame(output)


def build_table_4(scalability_path: str | Path) -> pd.DataFrame:
    target = Path(scalability_path)
    if not target.exists() or target.stat().st_size == 0:
        raise AnalysisInputError("executed scalability results are required for Table 4")
    frame = pd.read_csv(target)
    required = {
        "database_rows",
        "invariant_count",
        "sequence_length",
        "p50_ms",
        "p95_ms",
        "p99_ms",
        "memory_delta_bytes",
        "cpu_seconds",
    }
    if not required.issubset(frame.columns):
        raise AnalysisInputError("scalability results are missing required measured columns")
    try:
        validate_conference_profile(frame)
    except ValueError as exc:
        raise AnalysisInputError(str(exc)) from exc
    return frame


def generate_architecture_figure(output_path: str | Path) -> None:
    labels = [
        "Action extraction",
        "IR compiler",
        "Invariant relevance filter",
        "Static bound analyzer",
        "Shadow execution (undecidable only)",
        "Verification aggregator",
        "Risk scorer",
        "Decision controller",
    ]
    figure, axis = plt.subplots(figsize=(8, 10))
    axis.set_xlim(0, 1)
    axis.set_ylim(0, 1)
    axis.axis("off")
    y_values = list(reversed([0.08 + index * 0.12 for index in range(len(labels))]))
    for index, (label, y_value) in enumerate(zip(labels, y_values, strict=True)):
        axis.text(
            0.5,
            y_value,
            label,
            ha="center",
            va="center",
            bbox={"boxstyle": "round,pad=0.35", "fc": "white", "ec": "#333333"},
        )
        if index < len(labels) - 1:
            axis.annotate(
                "",
                xy=(0.5, y_values[index + 1] + 0.025),
                xytext=(0.5, y_value - 0.025),
                arrowprops={"arrowstyle": "->", "color": "#333333"},
            )
    target = Path(output_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    figure.tight_layout()
    figure.savefig(target, dpi=180)
    plt.close(figure)


def generate_main_outputs(results_path: str | Path, output_dir: str | Path) -> None:
    rows = read_results(results_path)
    target = Path(output_dir)
    target.mkdir(parents=True, exist_ok=True)
    table1 = build_table_1(rows)
    table2 = build_table_2(rows)
    table1.to_csv(target / "table1_detection.csv", index=False)
    table2.to_csv(target / "table2_latency.csv", index=False)
    generate_architecture_figure(target / "figure1_architecture.png")

    frame = pd.DataFrame(rows)
    ig = frame[frame["baseline"] == "invariantguard"].copy()
    ig["path"] = ig["metadata"].map(
        lambda value: "shadow" if value.get("shadow_required") else "static"
    )
    figure, axis = plt.subplots(figsize=(7, 4))
    for path, group in ig.groupby("path"):
        axis.hist(group["latency_ms"], bins=20, alpha=0.65, label=path)
    axis.set_xlabel("Verification latency (ms)")
    axis.set_ylabel("Scenario count")
    axis.legend()
    figure.tight_layout()
    figure.savefig(target / "figure2_latency_breakdown.png", dpi=180)
    plt.close(figure)

    metric_rows = []
    for (baseline, category), group in frame.groupby(["baseline", "category"]):
        metric_rows.append(
            {"baseline": baseline, "category": category, "f1": confusion_metrics(group.to_dict("records"))["f1"]}
        )
    metric_frame = pd.DataFrame(metric_rows)
    pivot = metric_frame.pivot(index="category", columns="baseline", values="f1")
    axis = pivot.plot(kind="bar", figsize=(10, 5))
    axis.set_ylabel("F1")
    axis.set_ylim(0, 1)
    axis.figure.tight_layout()
    axis.figure.savefig(target / "figure3_detection_by_category.png", dpi=180)
    plt.close(axis.figure)

    detection = []
    for baseline, group in frame.groupby("baseline"):
        detection.append(
            {
                "baseline": baseline,
                "recall": confusion_metrics(group.to_dict("records"))["recall"],
                "latency": latency_metrics(group.to_dict("records"))["p50_ms"],
            }
        )
    tradeoff = pd.DataFrame(detection)
    ig_rows = frame[frame["baseline"] == "invariantguard"].to_dict("records")
    for escalate, block in ((10, 40), (20, 50), (30, 70), (50, 90)):
        threshold_rows = []
        for row in ig_rows:
            risk = float(row.get("metadata", {}).get("risk_score", 0))
            threshold_rows.append(
                {
                    **row,
                    "flagged_unsafe": row.get("ground_truth") == "unsafe"
                    and risk >= block,
                }
            )
        detection.append(
            {
                "baseline": f"IG tau={escalate}/{block}",
                "recall": confusion_metrics(threshold_rows)["recall"],
                "latency": latency_metrics(threshold_rows)["p50_ms"],
            }
        )
    tradeoff = pd.DataFrame(detection)
    figure, axis = plt.subplots(figsize=(7, 5))
    axis.scatter(tradeoff["latency"], tradeoff["recall"])
    for _, row in tradeoff.iterrows():
        axis.annotate(row["baseline"], (row["latency"], row["recall"]))
    axis.set_xlabel("p50 latency (ms)")
    axis.set_ylabel("Unsafe-action recall")
    figure.tight_layout()
    figure.savefig(target / "figure4_safety_overhead_tradeoff.png", dpi=180)
    plt.close(figure)
