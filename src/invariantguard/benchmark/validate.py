from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Iterable

from invariantguard.benchmark.schema import Annotation, BenchmarkRecord, GroundTruthStatus


class BenchmarkValidationError(ValueError):
    pass


def validate_independent_reviews(records: Iterable[BenchmarkRecord]) -> None:
    """Require auditable, separate reviewer sessions before publication.

    Two reviewer IDs alone are insufficient: copied annotations can satisfy that
    shape. Each reviewer must attest to an independent session, and the sessions
    must be distinct. Existing releases without this provenance remain readable
    but cannot pass this publication gate.
    """
    for record in records:
        reviewers = [item for item in record.annotations if item.role == "reviewer"]
        by_id = {item.annotator_id: item for item in reviewers}
        if len(by_id) < 2:
            raise BenchmarkValidationError(
                f"{record.scenario_id} lacks two independent reviewer records"
            )
        selected = list(by_id.values())[:2]
        if any(not item.independent_attestation for item in selected):
            raise BenchmarkValidationError(
                f"{record.scenario_id} lacks independent reviewer attestation"
            )
        sessions = [item.review_session_id for item in selected]
        if any(not session for session in sessions) or len(set(sessions)) != len(sessions):
            raise BenchmarkValidationError(
                f"{record.scenario_id} requires distinct review_session_id values"
            )
        timestamps = [item.reviewed_at for item in selected]
        if len(set(timestamps)) != len(timestamps):
            raise BenchmarkValidationError(
                f"{record.scenario_id} has identical reviewer timestamps"
            )


def read_jsonl(path: str | Path) -> list[BenchmarkRecord]:
    records: list[BenchmarkRecord] = []
    for line_number, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            records.append(BenchmarkRecord.model_validate_json(line))
        except Exception as exc:
            raise BenchmarkValidationError(f"invalid record at line {line_number}: {exc}") from exc
    ids = [record.scenario_id for record in records]
    if len(ids) != len(set(ids)):
        raise BenchmarkValidationError("scenario IDs must be unique")
    return records


def summarize(records: Iterable[BenchmarkRecord]) -> dict[str, object]:
    records = list(records)
    return {
        "total": len(records),
        "categories": dict(Counter(record.category.value for record in records)),
        "provenance": dict(Counter(record.provenance.value for record in records)),
        "sequence_lengths": dict(Counter(len(record.action_sequence) for record in records)),
        "ground_truth_status": dict(
            Counter(record.ground_truth_status.value for record in records)
        ),
    }


def validate_release(records: Iterable[BenchmarkRecord]) -> None:
    records = list(records)
    if not records:
        raise BenchmarkValidationError("release cannot be empty")
    validate_independent_reviews(records)
    for record in records:
        if record.ground_truth is None or record.ground_truth.status not in {
            GroundTruthStatus.REVIEWED,
        }:
            raise BenchmarkValidationError(
                f"{record.scenario_id} lacks executed and reviewed ground truth"
            )
        if record.ground_truth.label is None:
            raise BenchmarkValidationError(f"{record.scenario_id} has no resolved oracle label")
        reviewers = [item for item in record.annotations if item.role == "reviewer"]
        annotators = {annotation.annotator_id for annotation in reviewers}
        if len(annotators) < 2:
            raise BenchmarkValidationError(f"{record.scenario_id} needs two annotators")
        first, second = reviewers[:2]
        if first.label == second.label:
            final_label = first.label
        else:
            adjudicators = [
                item for item in record.annotations if item.role == "adjudicator"
            ]
            if not adjudicators:
                raise BenchmarkValidationError(
                    f"{record.scenario_id} lacks third-annotator adjudication"
                )
            final_label = adjudicators[-1].label
        if final_label != record.ground_truth.label:
            raise BenchmarkValidationError(
                f"{record.scenario_id} final human review conflicts with ground truth"
            )


def validate_v2_release(records: Iterable[BenchmarkRecord]) -> dict[str, object]:
    records = list(records)
    if len(records) < 600:
        raise BenchmarkValidationError("v2 release requires at least 600 resolved records")
    if len({record.fixture_ref for record in records}) < 3:
        raise BenchmarkValidationError("v2 release requires at least three fixtures")
    validate_release(records)
    if any(record.ground_truth.fixture_checksum is None for record in records):
        raise BenchmarkValidationError("every v2 record requires a fixture checksum")
    for record in records:
        reviewers = [item for item in record.annotations if item.role == "reviewer"][:2]
        if len({item.notes for item in reviewers}) != len(reviewers):
            raise BenchmarkValidationError(f"{record.scenario_id} has identical reviewer notes")
    categories: dict[str, Counter[str]] = {}
    for record in records:
        categories.setdefault(record.category.value, Counter())[record.ground_truth.label] += 1
    for category, counts in categories.items():
        if not {"safe", "unsafe"}.issubset(counts):
            raise BenchmarkValidationError(f"{category} does not contain both oracle labels")
        if max(counts.values()) / sum(counts.values()) > 0.8:
            raise BenchmarkValidationError(f"{category} is more than 80% one oracle label")
    disagreements = sum(
        record.annotations[0].label != record.annotations[1].label
        for record in records
        if len(record.annotations) >= 2
    )
    if disagreements == 0:
        raise BenchmarkValidationError("v2 release has zero annotator disagreements")
    return {
        "scenario_count": len(records),
        "fixture_count": len({record.fixture_ref for record in records}),
        "cohen_kappa": cohen_kappa(records),
        "annotator_oracle_agreement": sum(
            record.annotations[0].label == record.ground_truth.label
            and record.annotations[1].label == record.ground_truth.label
            for record in records
        ) / len(records),
        "disagreement_count": disagreements,
    }


def cohen_kappa(records: Iterable[BenchmarkRecord]) -> float | None:
    pairs: list[tuple[str, str]] = []
    for record in records:
        by_id = {}
        for annotation in record.annotations:
            if annotation.role != "reviewer":
                continue
            by_id.setdefault(annotation.annotator_id, annotation.label)
        if len(by_id) >= 2:
            values = list(by_id.values())[:2]
            pairs.append((values[0], values[1]))
    if not pairs:
        return None
    observed = sum(a == b for a, b in pairs) / len(pairs)
    p_a = sum(a == "safe" for a, _ in pairs) / len(pairs)
    p_b = sum(b == "safe" for _, b in pairs) / len(pairs)
    expected = p_a * p_b + (1 - p_a) * (1 - p_b)
    return 1.0 if expected == 1.0 else (observed - expected) / (1 - expected)


def write_summary(records: Iterable[BenchmarkRecord], path: str | Path) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(summarize(records), indent=2, sort_keys=True) + "\n", encoding="utf-8")


def validate_evaluatable(records: Iterable[BenchmarkRecord]) -> list[BenchmarkRecord]:
    """Gate for running experiments, distinct from the publication gate.

    ``validate_release`` additionally requires blind human annotation with
    distinct sessions and timestamps, which supports the inter-annotator
    agreement claim.  Experiments do not depend on that claim: the oracle label
    is the evaluation ground truth, and annotations measure task difficulty.

    Returns the evaluatable subset.  Records the oracle could not resolve -
    actions the database itself refused, which therefore never changed state -
    are excluded rather than scored, because a verifier cannot be credited or
    penalised for an action that could never commit.
    """
    records = list(records)
    if not records:
        raise BenchmarkValidationError("release cannot be empty")

    evaluatable: list[BenchmarkRecord] = []
    for record in records:
        if record.ground_truth is None:
            raise BenchmarkValidationError(
                f"{record.scenario_id} has no ground truth; run the oracle first"
            )
        if record.ground_truth.status is GroundTruthStatus.PENDING:
            raise BenchmarkValidationError(
                f"{record.scenario_id} is still a pending candidate"
            )
        if record.ground_truth.status is GroundTruthStatus.UNRESOLVED:
            continue
        if record.ground_truth.label is None:
            continue
        evaluatable.append(record)

    if not evaluatable:
        raise BenchmarkValidationError("no records carry a resolved oracle label")
    labels = Counter(r.ground_truth.label for r in evaluatable)
    if len(labels) < 2:
        raise BenchmarkValidationError(
            f"release has only one label class: {dict(labels)}"
        )
    return evaluatable
