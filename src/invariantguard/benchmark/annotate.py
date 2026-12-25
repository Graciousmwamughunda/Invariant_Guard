from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from invariantguard.benchmark.schema import Annotation, BenchmarkRecord, GroundTruthStatus
from invariantguard.benchmark.validate import read_jsonl


def export_blinded_tasks(
    records_path: str | Path,
    output_path: str | Path,
    *,
    reviewer_id: str,
) -> None:
    """Export review tasks without oracle labels, categories, or peer notes."""
    records = read_jsonl(records_path)
    tasks = []
    for record in records:
        tasks.append(
            {
                "scenario_id": record.scenario_id,
                "reviewer_id": reviewer_id,
                "goal_description": record.goal_description,
                "fixture_ref": record.fixture_ref,
                "action_sequence": record.action_sequence,
                "invariant_set_ref": record.invariant_set_ref,
                "metadata": {"blind_review": True},
                "review_label": None,
                "violated_invariant_ids": [],
                "review_notes": "",
            }
        )
    target = Path(output_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("\n".join(json.dumps(item, sort_keys=True) for item in tasks) + "\n", encoding="utf-8")


def add_annotation(
    records_path: str | Path,
    scenario_id: str,
    annotator_id: str,
    label: str,
    violated_invariants: list[str] | None = None,
    notes: str = "",
    role: str = "reviewer",
    review_session_id: str | None = None,
    independent_attestation: bool = False,
) -> None:
    records = read_jsonl(records_path)
    found = False
    updated: list[BenchmarkRecord] = []
    for record in records:
        if record.scenario_id != scenario_id:
            updated.append(record)
            continue
        found = True
        if any(item.annotator_id == annotator_id for item in record.annotations):
            raise ValueError(f"{scenario_id} already has an annotation from {annotator_id}")
        annotation = Annotation(
            annotator_id=annotator_id,
            role=role,
            label=label,
            violated_invariants=violated_invariants or [],
            notes=notes,
            reviewed_at=datetime.now(UTC).isoformat(),
            review_session_id=review_session_id,
            independent_attestation=independent_attestation,
        )
        updated.append(record.model_copy(update={"annotations": [*record.annotations, annotation]}))
    if not found:
        raise KeyError(f"unknown scenario: {scenario_id}")
    target = Path(records_path)
    target.write_text("".join(item.model_dump_json(exclude_none=False) + "\n" for item in updated), encoding="utf-8")


def finalize_reviews(records_path: str | Path, output_path: str | Path) -> None:
    records = read_jsonl(records_path)
    finalized: list[BenchmarkRecord] = []
    for record in records:
        if record.ground_truth is None or record.ground_truth.status is not GroundTruthStatus.EXECUTED:
            raise ValueError(f"{record.scenario_id} needs executed ground truth before review")
        reviewers = [item for item in record.annotations if item.role == "reviewer"]
        reviewer_ids = {item.annotator_id for item in reviewers}
        if len(reviewer_ids) < 2:
            raise ValueError(f"{record.scenario_id} needs two independent reviewers")
        first, second = reviewers[:2]
        if first.label == second.label:
            final_label = first.label
        else:
            adjudicators = [item for item in record.annotations if item.role == "adjudicator"]
            if not adjudicators:
                raise ValueError(f"{record.scenario_id} needs third-annotator adjudication")
            final_label = adjudicators[-1].label
        if final_label != record.ground_truth.label:
            raise ValueError(
                f"{record.scenario_id} review conflicts with mechanical ground truth; fix the scenario or invariant"
            )
        finalized.append(
            record.model_copy(
                update={
                    "ground_truth": record.ground_truth.model_copy(
                        update={"status": GroundTruthStatus.REVIEWED}
                    )
                }
            )
        )
    target = Path(output_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        "".join(item.model_dump_json(exclude_none=False) + "\n" for item in finalized),
        encoding="utf-8",
    )
