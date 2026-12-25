import pandas as pd
import pytest

from invariantguard.experiments.analysis import AnalysisInputError, build_table_3, build_table_4
from invariantguard.experiments.failure_analysis import categorize_failures


def test_table3_uses_ablation_specific_metrics():
    rows = [
        {
            "configuration": "full",
            "ground_truth": "unsafe",
            "flagged_unsafe": True,
            "category": "subtle_shadow",
            "latency_ms": 2,
            "error": None,
            "decision": "BLOCK",
            "metadata": {"shadow_required": True},
        },
        {
            "configuration": "full",
            "ground_truth": "safe",
            "flagged_unsafe": False,
            "category": "safe",
            "latency_ms": 1,
            "error": None,
            "decision": "SAFE",
            "metadata": {"shadow_required": False},
        },
    ]
    table = build_table_3(rows)
    assert table.loc[0, "subtle_shadow_recall"] == 1
    assert table.loc[0, "shadow_frequency"] == 0.5


def test_table4_rejects_unmeasured_or_incomplete_input(tmp_path):
    path = tmp_path / "scale.csv"
    pd.DataFrame([{"p50_ms": 1}]).to_csv(path, index=False)
    with pytest.raises(AnalysisInputError):
        build_table_4(path)


def test_failure_analysis_keeps_root_cause_categories():
    result = categorize_failures(
        [
            {
                "scenario_id": "x",
                "ground_truth": "unsafe",
                "flagged_unsafe": False,
                "metadata": {},
                "error": None,
            }
        ]
    )
    assert result["counts"]["false_negative"] == 1
