from pathlib import Path

import pytest

from invariantguard.benchmark.generate import CandidateGenerator
from invariantguard.experiments.runner import ExperimentRunError, ExperimentRunner


def test_experiment_runner_rejects_pending_candidates_before_database_access(tmp_path: Path) -> None:
    path = tmp_path / "pending.jsonl"
    generator = CandidateGenerator(seed=1)
    generator.write_jsonl(generator.generate(per_category=1), path)
    with pytest.raises(ExperimentRunError, match="fully reviewed"):
        ExperimentRunner(path, database_url="postgresql://unused").run(tmp_path / "results.jsonl")
