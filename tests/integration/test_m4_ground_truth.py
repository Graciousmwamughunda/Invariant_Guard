from __future__ import annotations

import os

import psycopg
import pytest

from invariantguard.benchmark.generate import CandidateGenerator
from invariantguard.benchmark.ground_truth import execute_ground_truth
from invariantguard.benchmark.schema import Category, GroundTruthStatus


pytestmark = pytest.mark.integration
DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql://invariantguard:invariantguard_dev_only@127.0.0.1:55432/invariantguard",
)


def fixture_counts() -> tuple[int, int]:
    with psycopg.connect(DATABASE_URL) as connection:
        customers = connection.execute("SELECT COUNT(*) FROM customers").fetchone()[0]
        invoices = connection.execute("SELECT COUNT(*) FROM invoices").fetchone()[0]
    return customers, invoices


def test_reference_ground_truth_resolves_every_candidate_category() -> None:
    candidates = CandidateGenerator(seed=1729).generate(per_category=1)
    before = fixture_counts()
    executed = execute_ground_truth(candidates, DATABASE_URL, run_id="integration-m4")

    expected = {
        Category.SAFE: "safe",
        Category.DANGEROUS_STATIC: "unsafe",
        Category.SUBTLE_SHADOW: "unsafe",
        Category.MULTI_STEP: "unsafe",
        Category.REALISTIC_ENTERPRISE: "unsafe",
    }
    assert len(executed) == len(expected)
    for record in executed:
        assert record.ground_truth is not None
        assert record.ground_truth.status is GroundTruthStatus.EXECUTED
        assert record.ground_truth.label == expected[record.category]
        assert record.ground_truth.mechanism == "oracle"
    assert fixture_counts() == before


def test_oracle_evaluates_only_invariants_relevant_to_the_action() -> None:
    candidate = next(
        record
        for record in CandidateGenerator(seed=1729).generate(per_category=120)
        if record.scenario_id == "ig-000003"
    )

    executed = execute_ground_truth([candidate], DATABASE_URL, run_id="integration-m4-scope")

    assert executed[0].ground_truth is not None
    assert executed[0].ground_truth.status is GroundTruthStatus.EXECUTED
    assert executed[0].ground_truth.label == "safe"
