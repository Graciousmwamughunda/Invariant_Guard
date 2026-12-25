from __future__ import annotations

import pytest

from invariantguard.benchmark.annotate import export_blinded_tasks
from invariantguard.benchmark.generate import CandidateGenerator
from invariantguard.benchmark.schema import Annotation
from invariantguard.benchmark.validate import (
    BenchmarkValidationError,
    validate_independent_reviews,
)


def _record_with_reviews(first: Annotation, second: Annotation):
    record = CandidateGenerator(seed=31).generate(per_category=1)[0]
    return record.model_copy(update={"annotations": [first, second]})


def test_independence_gate_rejects_shared_timestamp() -> None:
    record = _record_with_reviews(
        Annotation(
            annotator_id="gracious",
            label="safe",
            notes="independent note A",
            reviewed_at="2026-08-27T10:00:00Z",
            review_session_id="session-a",
            independent_attestation=True,
        ),
        Annotation(
            annotator_id="hafsa",
            label="unsafe",
            notes="independent note B",
            reviewed_at="2026-08-27T10:00:00Z",
            review_session_id="session-b",
            independent_attestation=True,
        ),
    )
    with pytest.raises(BenchmarkValidationError, match="identical reviewer timestamps"):
        validate_independent_reviews([record])


def test_independence_gate_accepts_distinct_attested_sessions(tmp_path) -> None:
    record = _record_with_reviews(
        Annotation(
            annotator_id="gracious",
            label="safe",
            notes="reviewed from schema and action only",
            reviewed_at="2026-08-27T10:00:00Z",
            review_session_id="session-a",
            independent_attestation=True,
        ),
        Annotation(
            annotator_id="hafsa",
            label="unsafe",
            notes="checked independently against the invariant set",
            reviewed_at="2026-08-27T10:01:00Z",
            review_session_id="session-b",
            independent_attestation=True,
        ),
    )
    validate_independent_reviews([record])

    source = tmp_path / "records.jsonl"
    source.write_text(record.model_dump_json() + "\n", encoding="utf-8")
    output = tmp_path / "blinded.jsonl"
    export_blinded_tasks(source, output, reviewer_id="gracious")
    assert '"review_label": null' in output.read_text(encoding="utf-8")
