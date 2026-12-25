"""Full-factorial ablation (2**5 component subsets) with repeated seeds.

Design
------
The five components (``atoms``, ``r6``, ``r7``, ``r8``, ``interval``) are
switched independently on top of the sound ``fixed`` baseline, giving 32
configurations; ``original`` is measured alongside.  Each workload is run with
several seeds.  Within one seed every configuration sees exactly the same
statements, database and oracle results, so comparisons between
configurations are *paired* by seed.

From the 32 values ``v(S)`` of a metric (``S`` = set of enabled components)
we compute, per seed:

* single addition  ``v(fixed+i) - v(fixed)``
* leave-one-out    ``v(all) - v(all-minus-i)``
* main effect      ``mean v(S | i in S) - mean v(S | i not in S)`` (factorial, ±1 coding)
* two-way interaction ``mean v(S | x_i x_j = +1) - mean v(S | x_i x_j = -1)``
  (Yates convention, ``x = ±1``)
* Shapley value    ``sum_{S not containing i} |S|!(n-|S|-1)!/n! (v(S+i) - v(S))``;
  the five values add up to ``v(all) - v(fixed)`` exactly.

and report mean, standard deviation and a two-sided 95 % Student-t
confidence interval over seeds.  With few seeds the intervals are wide;
they describe variability over *workload samples*, not over databases (the
synthetic data is deterministic and the Stack Exchange data is one fixed dump).
"""

from __future__ import annotations

import csv
import itertools
import json
import math
import statistics
from collections import Counter, defaultdict
from math import factorial
from pathlib import Path
from typing import Any, Iterable

from invariantguard.extensions.config import COMPONENTS, ablation_name, resolve_ablation

SHORT = [short for short, _ in COMPONENTS]
N = len(SHORT)

# Two-sided 97.5 % quantiles of Student's t for df = 1..30 (then normal).
_T975 = [12.706, 4.303, 3.182, 2.776, 2.571, 2.447, 2.365, 2.306, 2.262, 2.228, 2.201, 2.179, 2.160, 2.145,
         2.131, 2.120, 2.110, 2.101, 2.093, 2.086, 2.080, 2.074, 2.069, 2.064, 2.060, 2.056, 2.052, 2.048,
         2.045, 2.042]

# metric name -> (better direction, description)
METRICS: dict[str, tuple[str, str]] = {
    "static_coverage": ("higher", "share of invariant checks decided statically (safe + violation)"),
    "static_safe": ("higher", "share decided statically safe"),
    "static_violation": ("higher", "share decided statically violating"),
    "log10_gmean_U_over_A": ("lower", "log10 of the geometric mean of certified U / true A (A > 0)"),
    "median_U_over_A": ("lower", "median certified U / true A (A > 0)"),
    "zero_truth_exact": ("higher", "share of statements with A = 0 that get U = 0"),
    "static_ms_median": ("lower", "median static-analysis time per statement (ms)"),
    "stmt_static_decided": ("higher", "statement level: share of (statement, K) pairs decided without shadow "
                                      "(execute + block), invariant on every relation the statement can change, "
                                      "mean over thresholds K"),
    "stmt_static_execute": ("higher", "statement level: share of (statement, K) pairs executed statically "
                                      "(every relevant check certified satisfied)"),
    "stmt_static_block": ("higher", "statement level: share of (statement, K) pairs blocked statically "
                                    "(some check certified violated)"),
}
EFFECT_METRICS = ["static_coverage", "stmt_static_decided", "stmt_static_execute", "static_safe",
                  "static_violation", "log10_gmean_U_over_A"]
#: Statement-level outcome names.
OUTCOMES = ("static_execute", "static_block", "shadow")
SOUNDNESS = ["certified_underestimations", "incorrect_static_safe", "incorrect_static_violation",
             "lower_bound_overestimations", "inconsistent_certificates"]


def mask_of(name: str) -> int:
    flags = resolve_ablation(name)
    assert flags is not None
    return sum(1 << i for i, (_, field) in enumerate(COMPONENTS) if getattr(flags, field))


def name_of(mask: int) -> str:
    from invariantguard.extensions.config import ExtensionFlags

    return ablation_name(ExtensionFlags(**{field: bool(mask >> i & 1) for i, (_, field) in enumerate(COMPONENTS)}))


# ----------------------------------------------------------------------------- statistics

#: Differences smaller than this are floating-point noise of the estimators and are reported as 0.
NOISE = 1e-9
#: Smallest effect treated as practically relevant when flagging interactions (0.1 percentage point
#: of coverage, 0.001 in log10 U/A).
PRACTICAL = 1e-3


def describe(values: Iterable[float]) -> dict[str, Any]:
    xs = [float(v) for v in values if v is not None and not (isinstance(v, float) and math.isnan(v))]
    xs = [0.0 if abs(x) < NOISE else x for x in xs]
    n = len(xs)
    if not n:
        return {"n": 0, "mean": None, "sd": None, "ci95": [None, None]}
    mean = statistics.fmean(xs)
    sd = statistics.stdev(xs) if n > 1 else 0.0
    t = _T975[n - 2] if 2 <= n <= 31 else 1.96
    half = t * sd / math.sqrt(n) if n > 1 else float("nan")
    if abs(mean) < NOISE:
        mean = 0.0
    if sd < NOISE:
        sd, half = 0.0, 0.0
    return {"n": n, "mean": mean, "sd": sd, "ci95": [mean - half, mean + half], "min": min(xs), "max": max(xs)}


def _betacf(a: float, b: float, x: float) -> float:
    """Continued fraction of the incomplete beta function (modified Lentz)."""
    tiny, qab, qap, qam = 1e-300, a + b, a + 1.0, a - 1.0
    c, d = 1.0, 1.0 - qab * x / qap
    d = 1.0 / (d if abs(d) > tiny else tiny)
    h = d
    for m in range(1, 300):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        d = 1.0 / (d if abs(d) > tiny else tiny)
        c = 1.0 + aa / c
        c = c if abs(c) > tiny else tiny
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        d = 1.0 / (d if abs(d) > tiny else tiny)
        c = 1.0 + aa / c
        c = c if abs(c) > tiny else tiny
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < 1e-15:
            break
    return h


def betainc(a: float, b: float, x: float) -> float:
    """Regularized incomplete beta I_x(a, b)."""
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    front = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log1p(-x))
    if x < (a + 1) / (a + b + 2):
        return front * _betacf(a, b, x) / a
    return 1.0 - front * _betacf(b, a, 1.0 - x) / b


def t_two_sided_p(t: float, df: int) -> float:
    """Two-sided p-value of Student's t with ``df`` degrees of freedom."""
    if math.isinf(t):
        return 0.0
    return betainc(df / 2.0, 0.5, df / (df + t * t))


def one_sample_p(d: dict[str, Any]) -> float | None:
    """p-value of H0: mean = 0 for a ``describe`` result (paired over seeds).

    A contrast that is identical in every seed (sd = 0) has p = 0 if it is non-zero
    and p = 1 if it is zero: the effect is deterministic, not estimated.
    """
    n, mean, sd = d.get("n", 0), d.get("mean"), d.get("sd")
    if mean is None or n < 2:
        return None
    if sd == 0:
        return 0.0 if mean != 0 else 1.0
    return t_two_sided_p(mean / (sd / math.sqrt(n)), n - 1)


def holm(pvalues: dict[Any, float | None]) -> dict[Any, float | None]:
    """Holm–Bonferroni adjusted p-values (family-wise error control)."""
    items = sorted(((p, k) for k, p in pvalues.items() if p is not None), key=lambda x: x[0])
    m, running, out = len(items), 0.0, {k: None for k in pvalues}
    for rank, (p, key) in enumerate(items):
        running = max(running, min(1.0, (m - rank) * p))
        out[key] = running
    return out


def shapley(values: dict[int, float], n: int = N) -> list[float]:
    """Exact Shapley values of the n components for the set function ``values[mask]``."""
    out = []
    for i in range(n):
        total = 0.0
        for mask in range(2 ** n):
            if mask >> i & 1:
                continue
            k = bin(mask).count("1")
            weight = factorial(k) * factorial(n - k - 1) / factorial(n)
            total += weight * (values[mask | 1 << i] - values[mask])
        out.append(total)
    return out


def main_effect(values: dict[int, float], i: int, n: int = N) -> float:
    on = [v for m, v in values.items() if m >> i & 1]
    off = [v for m, v in values.items() if not m >> i & 1]
    return statistics.fmean(on) - statistics.fmean(off)


def interaction(values: dict[int, float], i: int, j: int, n: int = N) -> float:
    plus = [v for m, v in values.items() if (m >> i & 1) == (m >> j & 1)]
    minus = [v for m, v in values.items() if (m >> i & 1) != (m >> j & 1)]
    return statistics.fmean(plus) - statistics.fmean(minus)


# ----------------------------------------------------------------------------- per-run metrics

def statement_level(decisions: list[dict[str, Any]]) -> dict[str, Any]:
    """Statement-level outcomes of one configuration, per threshold K.

    For a fixed K the invariant set is "at most K rows changed" on every relation
    the statement can change.  The executor acts on the whole statement: execute
    statically if every relevant check is certified satisfied, block if any is
    certified violated, shadow otherwise.
    """
    verdicts: dict[tuple[int, int], list[str]] = defaultdict(list)
    for x in decisions:
        verdicts[(x["index"], x["threshold"])].append(x["verdict"])
    counts: dict[int, Counter] = defaultdict(Counter)
    for (_index, threshold), vs in verdicts.items():
        if "violated" in vs:
            counts[threshold]["static_block"] += 1
        elif all(v == "satisfied" for v in vs):
            counts[threshold]["static_execute"] += 1
        else:
            counts[threshold]["shadow"] += 1
    by_threshold = {k: {o: c[o] / sum(c.values()) for o in OUTCOMES} for k, c in sorted(counts.items())}
    mean = {o: (statistics.fmean(v[o] for v in by_threshold.values()) if by_threshold else 0.0) for o in OUTCOMES}
    return {"by_threshold": by_threshold, "mean": mean}


def run_metrics(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Metrics per ablation for one (workload, seed) raw file."""
    bounds: dict[str, list[dict]] = defaultdict(list)
    decisions: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        if r["kind"] == "bound":
            bounds[r["ablation"]].append(r)
        elif r["kind"] == "decision":
            decisions[r["ablation"]].append(r)
    out = {}
    for ablation in bounds:
        b = [r for r in bounds[ablation] if r.get("oracle_success")]
        cert = [r for r in b if r["certified"] and r["upper"] is not None]
        positive = [r for r in cert if r["truth_total"] > 0]
        zero = [r for r in cert if r["truth_total"] == 0]
        ratios = [r["upper"] / r["truth_total"] for r in positive]
        d = decisions[ablation]
        verdicts = Counter(x["verdict"] for x in d)
        total = len(d) or 1
        per_statement: dict[int, float] = defaultdict(float)
        for x in d:
            per_statement[x["index"]] += x["analyze_seconds"] * 1000
        stmt = statement_level(d)
        out[ablation] = {
            "statements": len(b),
            **{f"stmt_{k}": v for k, v in stmt["mean"].items()},
            "stmt_static_decided": stmt["mean"]["static_execute"] + stmt["mean"]["static_block"],
            "stmt_by_threshold": stmt["by_threshold"],
            "certified_underestimations": sum(1 for r in cert if r["upper"] < r["truth_total"]),
            "lower_bound_overestimations": sum(1 for r in b if r["lower_certified"] and r["lower"] > r["truth_total"]),
            "inconsistent_certificates": sum(1 for r in bounds[ablation] if r.get("fail_kind") == "inconsistent"),
            "incorrect_static_safe": sum(1 for x in d if x["verdict"] == "satisfied" and x["truth_violated"]),
            "incorrect_static_violation": sum(1 for x in d if x["verdict"] == "violated" and not x["truth_violated"]
                                              and x["oracle_success"]),
            "decisions": len(d),
            "static_safe": verdicts.get("satisfied", 0) / total,
            "static_violation": verdicts.get("violated", 0) / total,
            "static_coverage": (verdicts.get("satisfied", 0) + verdicts.get("violated", 0)) / total,
            "median_U_over_A": statistics.median(ratios) if ratios else None,
            "log10_gmean_U_over_A": statistics.fmean(math.log10(x) for x in ratios) if ratios else None,
            "zero_truth_exact": (sum(1 for r in zero if r["upper"] == 0) / len(zero)) if zero else None,
            "static_ms_median": statistics.median(per_statement.values()) if per_statement else None,
        }
    return out


# ----------------------------------------------------------------------------- aggregation

def analyse(per_seed: dict[int, dict[str, dict[str, Any]]]) -> dict[str, Any]:
    """``per_seed[seed][ablation] -> metrics`` for one workload."""
    seeds = sorted(per_seed)
    ablations = sorted({a for m in per_seed.values() for a in m}, key=lambda a: (a != "original", a))
    result: dict[str, Any] = {"seeds": seeds, "configs": {}, "soundness_totals": {}}
    for ablation in ablations:
        result["configs"][ablation] = {
            metric: describe(per_seed[s][ablation][metric] for s in seeds if ablation in per_seed[s])
            for metric in METRICS
        }
        result["configs"][ablation]["statements_per_seed"] = describe(
            per_seed[s][ablation]["statements"] for s in seeds if ablation in per_seed[s])
        result["soundness_totals"][ablation] = {
            k: sum(per_seed[s][ablation][k] for s in seeds if ablation in per_seed[s]) for k in SOUNDNESS}
    result["statement_level"] = {
        ablation: {
            k: {o: describe(per_seed[s][ablation]["stmt_by_threshold"][k][o]
                            for s in seeds if ablation in per_seed[s] and k in per_seed[s][ablation]["stmt_by_threshold"])
                for o in OUTCOMES}
            for k in sorted({k for s in seeds if ablation in per_seed[s]
                             for k in per_seed[s][ablation]["stmt_by_threshold"]}, key=int)}
        for ablation in ablations}
    full = [s for s in seeds if all(name_of(m) in per_seed[s] for m in range(2 ** N))]
    result["factorial_seeds"] = full
    if not full:
        return result

    def per_seed_values(metric: str, seed: int) -> dict[int, float]:
        return {m: per_seed[seed][name_of(m)][metric] for m in range(2 ** N)}

    effects: dict[str, Any] = {}
    for metric in EFFECT_METRICS:
        vals = {s: per_seed_values(metric, s) for s in full}
        if any(v is None for s in full for v in vals[s].values()):
            continue
        all_mask, base = 2 ** N - 1, 0
        entry: dict[str, Any] = {"direction": METRICS[metric][0], "components": {}, "interactions": {}}
        shap = {s: shapley(vals[s]) for s in full}
        for i, short in enumerate(SHORT):
            entry["components"][short] = {
                "single_addition": describe(vals[s][base | 1 << i] - vals[s][base] for s in full),
                "leave_one_out": describe(vals[s][all_mask] - vals[s][all_mask & ~(1 << i)] for s in full),
                "main_effect": describe(main_effect(vals[s], i) for s in full),
                "shapley": describe(shap[s][i] for s in full),
            }
        for i, j in itertools.combinations(range(N), 2):
            entry["interactions"][f"{SHORT[i]}×{SHORT[j]}"] = describe(interaction(vals[s], i, j) for s in full)
        entry["total_all_minus_fixed"] = describe(vals[s][all_mask] - vals[s][base] for s in full)
        entry["minimal_sufficient_subsets"] = minimal_subsets(
            {m: statistics.fmean(vals[s][m] for s in full) for m in range(2 ** N)}, METRICS[metric][0])
        effects[metric] = entry
    # Interactions are exploratory: 10 pairs x len(EFFECT_METRICS) contrasts per workload.  Holm's
    # procedure over this whole family controls the family-wise error rate at 5 %.
    raw = {(metric, term): one_sample_p(d) for metric, entry in effects.items()
           for term, d in entry["interactions"].items()}
    adjusted = holm(raw)
    for (metric, term), p in raw.items():
        effects[metric]["interactions"][term]["p"] = p
        effects[metric]["interactions"][term]["p_holm"] = adjusted[(metric, term)]
    result["interaction_family_size"] = sum(1 for p in raw.values() if p is not None)
    result["effects"] = effects
    return result


def minimal_subsets(mean_values: dict[int, float], direction: str, share: float = 0.95) -> dict[str, Any]:
    """Smallest component sets reaching ``share`` of the full system's improvement over ``fixed``."""
    base, full = mean_values[0], mean_values[2 ** N - 1]
    gain = full - base
    if gain == 0 or (direction == "higher" and gain < 0) or (direction == "lower" and gain > 0):
        return {"share": share, "subsets": [], "note": "full system does not improve on fixed"}
    target = base + share * gain
    ok = [m for m, v in mean_values.items() if (v >= target if direction == "higher" else v <= target)]
    minimal = [m for m in ok if not any(o != m and (o & m) == o for o in ok)]
    return {"share": share, "subsets": sorted((name_of(m) for m in minimal), key=len),
            "smallest_size": min(bin(m).count("1") for m in minimal) if minimal else None}


# ----------------------------------------------------------------------------- output

def fmt(d: dict[str, Any] | None, scale: float = 1.0, digits: int = 3) -> str:
    if not d or d.get("mean") is None:
        return "–"
    mean, lo, hi = d["mean"] * scale, d["ci95"][0], d["ci95"][1]
    if lo is None or (isinstance(lo, float) and math.isnan(lo)):
        return f"{mean:.{digits}g}"
    return f"{mean:.{digits}g} [{lo * scale:.{digits}g}, {hi * scale:.{digits}g}]"


def write_config_csv(path: Path, analysis: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["ablation", "metric", "n_seeds", "mean", "sd", "ci95_low", "ci95_high", "min", "max"])
        for ablation, metrics in analysis["configs"].items():
            for metric, d in metrics.items():
                w.writerow([ablation, metric, d["n"], d["mean"], d["sd"], *d["ci95"], d.get("min"), d.get("max")])


def write_effects_csv(path: Path, analysis: dict[str, Any]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["metric", "kind", "term", "n_seeds", "mean", "sd", "ci95_low", "ci95_high"])
        for metric, entry in analysis.get("effects", {}).items():
            for short, kinds in entry["components"].items():
                for kind, d in kinds.items():
                    w.writerow([metric, kind, short, d["n"], d["mean"], d["sd"], *d["ci95"]])
            for term, d in entry["interactions"].items():
                w.writerow([metric, "interaction", term, d["n"], d["mean"], d["sd"], *d["ci95"]])


def effect_plot(analysis: dict[str, Any], metric: str, path: Path, title: str, ylabel: str, scale: float = 1.0) -> None:
    from invariantguard.experiments.research.plots import SERIES, _style, plt

    entry = analysis.get("effects", {}).get(metric)
    if not entry:
        return
    kinds = [("single_addition", "added to fixed"), ("leave_one_out", "removed from all"), ("shapley", "Shapley")]
    fig, ax = plt.subplots(figsize=(7.5, 3.6), dpi=150)
    width = 0.26
    for k, (kind, label) in enumerate(kinds):
        xs, ys, errs = [], [], [[], []]
        for i, short in enumerate(SHORT):
            d = entry["components"][short][kind]
            mean = d["mean"] * scale
            lo, hi = d["ci95"]
            xs.append(i + (k - 1) * width)
            ys.append(mean)
            if lo is None or math.isnan(lo):
                errs[0].append(0)
                errs[1].append(0)
            else:
                errs[0].append(mean - lo * scale)
                errs[1].append(hi * scale - mean)
        ax.bar(xs, ys, width=width * 0.92, color=SERIES[k], label=label, yerr=errs,
               error_kw={"elinewidth": 1, "capsize": 2, "ecolor": "#191919"})
    ax.axhline(0, color="#999999", linewidth=0.8)
    ax.set_xticks(range(N), SHORT)
    _style(ax, title, ylabel)
    ax.legend(frameon=False, fontsize=8)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def markdown(workload: str, analysis: dict[str, Any], named: list[str]) -> list[str]:
    lines = [f"## Workload `{workload}` — seeds {analysis['seeds']} (factorial complete for {len(analysis['factorial_seeds'])})", ""]
    lines += ["### Soundness over all seeds and all configurations", ""]
    tot = analysis["soundness_totals"]
    lines += ["| configuration group | " + " | ".join(SOUNDNESS) + " |", "|---" * (len(SOUNDNESS) + 1) + "|"]
    ext = [a for a in tot if a != "original"]
    lines.append(f"| all {len(ext)} extended configurations | "
                 + " | ".join(str(sum(tot[a][k] for a in ext)) for k in SOUNDNESS) + " |")
    if "original" in tot:
        lines.append("| original | " + " | ".join(str(tot["original"][k]) for k in SOUNDNESS) + " |")
    lines += ["", "### Named configurations: mean [95 % CI] over seeds", ""]
    cols = ["static_coverage", "stmt_static_decided", "stmt_static_execute", "static_safe", "static_violation", "median_U_over_A", "log10_gmean_U_over_A",
            "static_ms_median"]
    lines += ["| configuration | " + " | ".join(cols) + " |", "|---" * (len(cols) + 1) + "|"]
    for a in named:
        if a in analysis["configs"]:
            c = analysis["configs"][a]
            lines.append(f"| {a} | " + " | ".join(fmt(c[m]) for m in cols) + " |")
    lines.append("")
    lines += ["### Statement-level outcomes by threshold K (mean [95 % CI] over seeds)", "",
              "Check-level coverage (`static_coverage` above) counts (statement, relation, K) checks.  "
              "Here the unit is the statement: for each K the invariants are \"at most K rows changed\" on every "
              "relation the statement can change; the statement is executed statically if every check is "
              "certified satisfied, blocked statically if any check is certified violated, and sent to shadow "
              "execution otherwise.", ""]
    stmt = analysis.get("statement_level", {})
    for a in [a for a in ("original", "fixed", "all") if a in named]:
        if a not in stmt:
            continue
        ks = list(stmt[a])
        lines += [f"`{a}`", "", "| outcome | " + " | ".join(f"K={k}" for k in ks) + " |", "|---" * (len(ks) + 1) + "|"]
        for o in OUTCOMES:
            lines.append(f"| {o} | " + " | ".join(fmt(stmt[a][k][o], 100, 3) for k in ks) + " |")
        lines.append("")
    for metric, entry in analysis.get("effects", {}).items():
        lines += [f"### Component effects on `{metric}` ({METRICS[metric][1]}; {entry['direction']} is better)", "",
                  f"Total `all − fixed`: {fmt(entry['total_all_minus_fixed'])}.  "
                  "Shapley values add up to this total.", "",
                  "| component | added to fixed | removed from all (LOO) | factorial main effect | Shapley |",
                  "|---|---|---|---|---|"]
        for short, kinds in entry["components"].items():
            lines.append(f"| {short} | " + " | ".join(fmt(kinds[k]) for k in
                                                     ("single_addition", "leave_one_out", "main_effect", "shapley")) + " |")
        family = analysis.get("interaction_family_size", 0)
        lines += ["", "Two-way interactions (Yates effect, ±1 coding) — **exploratory**.  p: paired one-sample "
                      f"t-test over seeds; p (Holm): adjusted over all {family} interaction contrasts of this "
                      f"workload.  **Bold**: Holm-adjusted p < 0.05 *and* |effect| ≥ {PRACTICAL} (0.1 percentage "
                      "point / 0.001 log10).  An effect identical in every seed (zero-width CI) is deterministic "
                      "for this workload generator; its p = 0 says nothing about other workloads:", "",
                  "| pair | effect [95 % CI] | p | p (Holm) |", "|---|---|---|---|"]
        for term, d in sorted(entry["interactions"].items(), key=lambda kv: -abs(kv[1]["mean"] or 0)):
            p, ph = d.get("p"), d.get("p_holm")
            significant = ph is not None and ph < 0.05 and abs(d["mean"]) >= PRACTICAL
            text = fmt(d)
            lines.append(f"| {term} | {'**' + text + '**' if significant else text} | "
                         f"{'–' if p is None else f'{p:.2g}'} | {'–' if ph is None else f'{ph:.2g}'} |")
        ms = entry["minimal_sufficient_subsets"]
        lines += ["", f"Minimal component sets reaching {int(ms['share'] * 100)} % of the full improvement "
                      f"(mean over seeds): {', '.join('`' + s + '`' for s in ms['subsets']) or ms.get('note', 'none')}", ""]
    return lines


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1, default=str), encoding="utf-8")


__all__ = ["analyse", "run_metrics", "shapley", "main_effect", "interaction", "describe", "minimal_subsets",
           "markdown", "write_config_csv", "write_effects_csv", "effect_plot", "mask_of", "name_of", "METRICS",
           "statement_level", "holm", "t_two_sided_p", "one_sample_p"]
