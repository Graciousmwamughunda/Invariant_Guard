"""Estimators of the factorial ablation (no database needed)."""

from __future__ import annotations

import itertools
import math

import pytest

from invariantguard.experiments.research import factorial as fx
from invariantguard.extensions.config import ABLATIONS, ablation_name, factorial_ablations, resolve_ablation

N = fx.N


def bits(mask: int) -> list[int]:
    return [mask >> i & 1 for i in range(N)]


def test_registry_covers_all_subsets_and_round_trips():
    names = factorial_ablations()
    assert len(names) == 32 and len(set(names)) == 32
    assert names[0] == "fixed" and names[-1] == "all"
    for name in names:
        assert ablation_name(resolve_ablation(name)) == name
        assert fx.name_of(fx.mask_of(name)) == name
    for short in ("atoms", "r6", "r7", "r8", "interval"):
        assert f"all-minus-{short}" in ABLATIONS and f"all-minus-{short}" in names
    assert resolve_ablation("original") is None
    with pytest.raises(ValueError):
        resolve_ablation("fixed+r9")
    with pytest.raises(ValueError):
        resolve_ablation("fixed+r6+r6")


def test_additive_function_main_effect_shapley_and_loo_agree():
    coef = [0.10, 0.02, 0.0, 0.25, 0.07]
    values = {m: 1.0 + sum(c * b for c, b in zip(coef, bits(m))) for m in range(2 ** N)}
    shap = fx.shapley(values)
    for i, c in enumerate(coef):
        assert math.isclose(shap[i], c, abs_tol=1e-12)
        assert math.isclose(fx.main_effect(values, i), c, abs_tol=1e-12)
        assert math.isclose(values[2 ** N - 1] - values[(2 ** N - 1) & ~(1 << i)], c, abs_tol=1e-12)
    for i, j in itertools.combinations(range(N), 2):
        assert math.isclose(fx.interaction(values, i, j), 0.0, abs_tol=1e-12)


def test_shapley_efficiency_and_pure_interaction():
    # Gain only when components 0 and 3 are both on (complementarity).
    values = {m: 0.3 * (m & 1 and m >> 3 & 1) for m in range(2 ** N)}
    shap = fx.shapley(values)
    assert math.isclose(sum(shap), values[2 ** N - 1] - values[0], abs_tol=1e-12)
    assert math.isclose(shap[0], 0.15) and math.isclose(shap[3], 0.15)
    assert all(abs(shap[i]) < 1e-12 for i in (1, 2, 4))
    # Single additions see nothing, leave-one-out sees the whole gain: the interaction.
    assert values[1] - values[0] == 0 and values[31] - values[31 & ~1] == 0.3
    assert fx.interaction(values, 0, 3) > 0
    assert abs(fx.interaction(values, 1, 2)) < 1e-12


def test_minimal_subsets_and_describe():
    values = {m: 0.3 * (m & 1 and m >> 3 & 1) + 0.01 * (m >> 1 & 1) for m in range(2 ** N)}
    result = fx.minimal_subsets(values, "higher", share=0.95)
    assert result["subsets"] == ["fixed+atoms+r8"]
    lower = fx.minimal_subsets({m: -v for m, v in values.items()}, "lower", share=0.95)
    assert lower["subsets"] == ["fixed+atoms+r8"]
    d = fx.describe([1.0, 2.0, 3.0])
    assert d["mean"] == 2.0 and math.isclose(d["sd"], 1.0)
    assert math.isclose(d["ci95"][1] - 2.0, 4.303 / math.sqrt(3), rel_tol=1e-9)
    assert fx.describe([])["mean"] is None


def test_run_metrics_counts_soundness_and_coverage():
    rows = [
        {"kind": "bound", "ablation": "all", "oracle_success": True, "certified": True, "upper": 10,
         "truth_total": 5, "lower_certified": True, "lower": 5},
        {"kind": "bound", "ablation": "all", "oracle_success": True, "certified": True, "upper": 3,
         "truth_total": 4, "lower_certified": False, "lower": 0},
        {"kind": "bound", "ablation": "all", "oracle_success": True, "certified": True, "upper": 0,
         "truth_total": 0, "lower_certified": True, "lower": 0},
        {"kind": "decision", "ablation": "all", "index": 0, "threshold": 0, "verdict": "satisfied", "truth_violated": True,
         "oracle_success": True, "analyze_seconds": 0.001},
        {"kind": "decision", "ablation": "all", "index": 0, "threshold": 0, "verdict": "violated", "truth_violated": True,
         "oracle_success": True, "analyze_seconds": 0.001},
        {"kind": "decision", "ablation": "all", "index": 1, "threshold": 0, "verdict": "undecidable", "truth_violated": False,
         "oracle_success": True, "analyze_seconds": 0.002},
    ]
    m = fx.run_metrics(rows)["all"]
    assert m["certified_underestimations"] == 1 and m["incorrect_static_safe"] == 1
    assert m["static_coverage"] == pytest.approx(2 / 3) and m["zero_truth_exact"] == 1.0
    assert m["median_U_over_A"] == pytest.approx((2 + 0.75) / 2)
    # statement 0: one check violated -> blocked; statement 1: undecided -> shadow
    assert m["stmt_static_block"] == 0.5 and m["stmt_shadow"] == 0.5 and m["stmt_static_decided"] == 0.5


def test_t_distribution_p_values_match_tables():
    from invariantguard.experiments.research.factorial import t_two_sided_p

    # Two-sided 5 % critical values of Student's t (standard tables).
    for df, crit in ((1, 12.706), (4, 2.776), (9, 2.262), (30, 2.042)):
        assert abs(t_two_sided_p(crit, df) - 0.05) < 2e-4
    assert abs(t_two_sided_p(0.0, 5) - 1.0) < 1e-12
    assert t_two_sided_p(float("inf"), 5) == 0.0


def test_holm_adjustment():
    from invariantguard.experiments.research.factorial import holm

    adjusted = holm({"a": 0.01, "b": 0.04, "c": 0.03, "d": None})
    assert adjusted == {"a": 0.03, "b": 0.06, "c": 0.06, "d": None}
    assert holm({"x": 0.9, "y": 0.8}) == {"x": 1.0, "y": 1.0}


def test_statement_level_outcomes():
    from invariantguard.experiments.research.factorial import statement_level

    def d(index, threshold, verdict):
        return {"index": index, "threshold": threshold, "verdict": verdict}

    rows = [d(0, 0, "satisfied"), d(0, 0, "satisfied"),      # execute
            d(1, 0, "satisfied"), d(1, 0, "violated"),       # block (any violation)
            d(2, 0, "satisfied"), d(2, 0, "undecidable"),    # shadow
            d(0, 10, "satisfied"), d(1, 10, "undecidable"), d(2, 10, "violated")]
    out = statement_level(rows)
    assert out["by_threshold"][0] == {"static_execute": 1 / 3, "static_block": 1 / 3, "shadow": 1 / 3}
    assert out["by_threshold"][10] == {"static_execute": 1 / 3, "static_block": 1 / 3, "shadow": 1 / 3}
    assert abs(sum(out["mean"].values()) - 1) < 1e-12
