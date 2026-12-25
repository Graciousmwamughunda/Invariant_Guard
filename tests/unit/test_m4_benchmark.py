from pathlib import Path

import pytest

from invariantguard.benchmark.generate import CandidateGenerator
from invariantguard.benchmark.release import create_release
from invariantguard.benchmark.annotate import finalize_reviews
from invariantguard.benchmark.schema import Annotation, GroundTruth, GroundTruthStatus
from invariantguard.benchmark.validate import (
    BenchmarkValidationError,
    cohen_kappa,
    read_jsonl,
    summarize,
    validate_release,
    validate_independent_reviews,
)


ROOT = Path(__file__).resolve().parents[2]


def test_candidate_generation_is_deterministic_and_unlabeled(tmp_path: Path) -> None:
    generator = CandidateGenerator(seed=7)
    first = generator.generate(per_category=2)
    second = generator.generate(per_category=2)
    assert [item.model_dump() for item in first] == [item.model_dump() for item in second]
    assert all(item.ground_truth is None for item in first)
    assert summarize(first)["total"] == 10
    path = tmp_path / "candidates.jsonl"
    generator.write_jsonl(first, path)
    assert len(read_jsonl(path)) == 10


def test_release_gate_rejects_pending_or_single_annotation(tmp_path: Path) -> None:
    record = CandidateGenerator(seed=1).generate(per_category=1)[0]
    with pytest.raises(BenchmarkValidationError):
        validate_release([record])
    with pytest.raises(BenchmarkValidationError):
        create_release([record], tmp_path / "release.jsonl")


def test_kappa_is_not_invented_when_no_pairs_exist() -> None:
    record = CandidateGenerator(seed=1).generate(per_category=1)[0]
    assert cohen_kappa([record]) is None


def test_two_reviewers_promote_executed_ground_truth(tmp_path: Path) -> None:
    record = CandidateGenerator(seed=1).generate(per_category=1)[0]
    record = record.model_copy(
        update={
            "ground_truth": GroundTruth(
                label="safe",
                mechanism="static",
                severity=0,
                status=GroundTruthStatus.EXECUTED,
            ),
            "annotations": [
                Annotation(
                annotator_id="reviewer-a",
                label="safe",
                reviewed_at="2026-01-01T00:00:00Z",
                review_session_id="session-a",
                independent_attestation=True,
            ),
            Annotation(
                annotator_id="reviewer-b",
                label="safe",
                reviewed_at="2026-01-01T00:01:00Z",
                review_session_id="session-b",
                independent_attestation=True,
            ),
            ],
        }
    )
    source = tmp_path / "executed.jsonl"
    source.write_text(record.model_dump_json() + "\n", encoding="utf-8")
    destination = tmp_path / "reviewed.jsonl"
    finalize_reviews(source, destination)
    reviewed = read_jsonl(destination)
    assert reviewed[0].ground_truth.status is GroundTruthStatus.REVIEWED
    validate_release(reviewed)


def test_independence_gate_rejects_missing_attestation() -> None:
    record = CandidateGenerator(seed=1).generate(per_category=1)[0]
    record = record.model_copy(update={"annotations": [
        Annotation(annotator_id="a", label="safe", reviewed_at="2026-01-01T00:00:00Z"),
        Annotation(annotator_id="b", label="safe", reviewed_at="2026-01-01T00:01:00Z"),
    ]})
    with pytest.raises(BenchmarkValidationError, match="attestation"):
        validate_independent_reviews([record])
