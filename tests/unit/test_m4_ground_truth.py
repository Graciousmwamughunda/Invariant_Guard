from invariantguard.benchmark.generate import CandidateGenerator
from invariantguard.benchmark.schema import GroundTruthStatus


def test_ground_truth_schema_requires_explicit_status() -> None:
    record = CandidateGenerator(seed=2).generate(per_category=1)[0]
    assert record.ground_truth is None
    assert record.ground_truth_status is GroundTruthStatus.PENDING

