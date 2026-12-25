import json
from pathlib import Path

import pytest

from invariantguard.experiments.generalization import GeneralizationCase, write_generalization_report
from invariantguard.experiments.reproducibility import build_manifest


def test_experiment6_rejects_missing_heldout_observations(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="no executed observations"):
        write_generalization_report(
            [GeneralizationCase("heldout", "framework-b", "heldout")],
            [],
            tmp_path / "experiment6.json",
            "development",
            "framework-a",
        )


def test_experiment8_manifest_hashes_real_inputs(tmp_path: Path) -> None:
    benchmark = tmp_path / "benchmark.jsonl"
    result = tmp_path / "result.jsonl"
    benchmark.write_text("{}\n")
    result.write_text("{}\n")
    manifest = build_manifest(
        project_root=tmp_path,
        benchmark_path=benchmark,
        result_paths=[result],
        seed=7,
    )
    assert len(manifest["files_sha256"]) == 2
