"""Aggregation of raw harness rows into E1/E2/E3/E4/E8 tables.

Every number in the reports is computed here from the raw JSONL rows; the
functions are pure so they can be re-run on archived raw data.
"""

from __future__ import annotations

import gzip
import json
import math
import statistics
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Iterable

from invariantguard.extensions.config import ABLATIONS

ABLATION_ORDER = list(ABLATIONS)


def read_rows(paths: Iterable[Path]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for path in paths:
        opener = gzip.open if str(path).endswith(".gz") else open
        with opener(path, "rt", encoding="utf-8") as handle:
            rows.extend(json.loads(line) for line in handle if line.strip())
    return rows


def quantile(values: list[float], q: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    position = (len(ordered) - 1) * q
    low, high = math.floor(position), math.ceil(position)
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)


def describe(values: list[float]) -> dict[str, Any]:
    if not values:
        return {"n": 0}
    return {
        "n": len(values), "median": quantile(values, 0.5), "mean": statistics.fmean(values),
        "p90": quantile(values, 0.9), "p95": quantile(values, 0.95), "p99": quantile(values, 0.99),
        "max": max(values), "min": min(values),
    }


def _ordered(keys: Iterable[str]) -> list[str]:
    keys = set(keys)
    return [a for a in ABLATION_ORDER if a in keys] + sorted(keys - set(ABLATION_ORDER))


# ----------------------------------------------------------------------------- E1

def correctness(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """E1: certified under-estimates, lower-bound over-estimates, wrong static verdicts."""
    out: dict[str, Any] = {}
    bounds = [r for r in rows if r["kind"] == "bound" and r.get("oracle_success")]
    decisions = [r for r in rows if r["kind"] == "decision"]
    for ablation in _ordered({r["ablation"] for r in bounds} | {d["ablation"] for d in decisions}):
        mine = [r for r in bounds if r["ablation"] == ablation]
        certified = [r for r in mine if r["certified"] and r["upper"] is not None]
        under = [r for r in certified if r["upper"] < r["truth_total"]]
        relation_under = []
        for r in certified:
            per = r.get("per_relation_upper")
            if per is None:
                continue
            for relation, actual in (r.get("truth_per_relation") or {}).items():
                if per.get(relation) is None or per[relation] < actual:
                    relation_under.append((r["index"], relation, per.get(relation), actual))
        lower_over = [r for r in mine if r["lower_certified"] and r["lower"] > r["truth_total"]]
        mine_decisions = [d for d in decisions if d["ablation"] == ablation]
        wrong_safe = [d for d in mine_decisions if d["verdict"] == "satisfied" and d["truth_violated"]]
        wrong_violation = [d for d in mine_decisions
                           if d["verdict"] == "violated" and not d["truth_violated"] and d["oracle_success"]]
        out[ablation] = {
            "statements": len(mine),
            "certified_bounds": len(certified),
            "certified_underestimations": len(under),
            "underestimation_examples": [
                {"index": r["index"], "family": r["family"], "upper": r["upper"], "truth": r["truth_total"],
                 "sql": r["sql"][:160]} for r in under[:5]
            ],
            "per_relation_underestimations": len(relation_under),
            "lower_bound_overestimations": len(lower_over),
            "inconsistent_or_invalid_certificates": sum(1 for r in mine if r.get("fail_kind") == "inconsistent"),
            "decisions": len(mine_decisions),
            "incorrect_static_safe": len(wrong_safe),
            "incorrect_static_safe_examples": [
                {k: d[k] for k in ("workload", "index", "family", "relation", "threshold")} for d in wrong_safe[:5]
            ],
            "incorrect_static_violation": len(wrong_violation),
        }
    return out


# ----------------------------------------------------------------------------- E2

def precision(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """E2: U/A on certified bounds with A > 0; exact-zero cases separately."""
    out: dict[str, Any] = {}
    bounds = [r for r in rows if r["kind"] == "bound" and r.get("oracle_success") and r["certified"]]
    for ablation in _ordered({r["ablation"] for r in bounds}):
        mine = [r for r in bounds if r["ablation"] == ablation]
        positive = [r for r in mine if r["truth_total"] > 0]
        zero = [r for r in mine if r["truth_total"] == 0]
        ratios = [r["upper"] / r["truth_total"] for r in positive]
        lower_ratios = [r["lower"] / r["truth_total"] for r in positive if r["lower_certified"]]
        by_family: dict[str, list[float]] = defaultdict(list)
        for r in positive:
            by_family[r["family"]].append(r["upper"] / r["truth_total"])
        out[ablation] = {
            "ratio_U_over_A": describe(ratios),
            "exact_bounds_fraction": (sum(1 for x in ratios if x == 1.0) / len(ratios)) if ratios else None,
            "ratio_L_over_A": describe(lower_ratios),
            "zero_truth_cases": {
                "n": len(zero), "U_equals_0": sum(1 for r in zero if r["upper"] == 0),
                "U_when_nonzero": describe([r["upper"] for r in zero if r["upper"] > 0]),
            },
            "by_family_median_ratio": {f: quantile(v, 0.5) for f, v in sorted(by_family.items())},
            "by_family_worst_ratio": {f: max(v) for f, v in sorted(by_family.items())},
        }
    return out


# ----------------------------------------------------------------------------- E3

def coverage(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """E3: share of invariant checks decided statically (safe / violation) vs sent to shadow."""
    out: dict[str, Any] = {}
    decisions = [r for r in rows if r["kind"] == "decision"]
    for ablation in _ordered({r["ablation"] for r in decisions}):
        mine = [r for r in decisions if r["ablation"] == ablation]
        for scope, subset in (("all-relations", mine), ("target-only", [r for r in mine if r["is_target"]]),
                              ("descendants-only", [r for r in mine if not r["is_target"]])):
            counts = Counter(r["verdict"] for r in subset)
            total = len(subset) or 1
            out.setdefault(ablation, {})[scope] = {
                "checks": len(subset),
                "certified_safe": counts.get("satisfied", 0) / total,
                "certified_violation_blocked": counts.get("violated", 0) / total,
                "shadow_or_undecidable": counts.get("undecidable", 0) / total,
            }
        bounds = [r for r in rows if r["kind"] == "bound" and r["ablation"] == ablation]
        reasons = Counter(r.get("fail_kind") or ("certified" if r["certified"] else "uncertified")
                          for r in bounds)
        out[ablation]["bound_certification"] = dict(reasons)
    return out


# ----------------------------------------------------------------------------- E3 statement level

def statement_outcomes(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """E3 at statement level: what happens to each SQL statement, per threshold K.

    Check-level coverage (``coverage``) counts individual (statement, relation,
    threshold) decisions.  An executor acts per *statement*: it executes
    statically only if every relevant invariant is certified satisfied, blocks
    if any is certified violated, and otherwise falls back to shadow execution.
    Two invariant placements are reported:

    * ``all-relations`` - a limit K on every relation the statement can change
      (target and cascade descendants);
    * ``target-only``   - a limit K on the named target relation only.
    """
    groups: dict[tuple[str, str, int, int], list[str]] = defaultdict(list)
    for r in rows:
        if r["kind"] != "decision":
            continue
        key = (r["ablation"], r.get("workload", ""), r["index"], r["threshold"])
        groups[key + ("all-relations",)].append(r["verdict"])
        if r["is_target"]:
            groups[key + ("target-only",)].append(r["verdict"])
    counts: dict[str, dict[str, dict[int, Counter]]] = defaultdict(lambda: defaultdict(lambda: defaultdict(Counter)))
    for (ablation, _workload, _index, threshold, scope), verdicts in groups.items():
        if "violated" in verdicts:
            outcome = "static_block"
        elif all(v == "satisfied" for v in verdicts):
            outcome = "static_execute"
        else:
            outcome = "shadow"
        counts[ablation][scope][threshold][outcome] += 1
    out: dict[str, Any] = {}
    for ablation in _ordered(set(counts)):
        out[ablation] = {}
        for scope, per_threshold in counts[ablation].items():
            table = {}
            for threshold in sorted(per_threshold):
                c = per_threshold[threshold]
                n = sum(c.values())
                table[threshold] = {"statements": n, **{k: c.get(k, 0) / n for k in
                                                         ("static_execute", "static_block", "shadow")}}
            mean = {k: statistics.fmean(v[k] for v in table.values())
                    for k in ("static_execute", "static_block", "shadow")} if table else {}
            out[ablation][scope] = {"by_threshold": table, "mean_over_thresholds": mean}
    return out


# ----------------------------------------------------------------------------- E4

def latency(rows: list[dict[str, Any]], metas: list[dict[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {"per_ablation": {}, "snapshot_creation_seconds": {}, "shadow_seconds": None}
    bounds = [r for r in rows if r["kind"] == "bound"]
    decisions = [r for r in rows if r["kind"] == "decision"]
    shadow = [r["seconds"] * 1000 for r in rows if r["kind"] == "shadow"]
    for ablation in _ordered({r["ablation"] for r in bounds}):
        mine = [r for r in bounds if r["ablation"] == ablation]
        per_statement_static: dict[tuple[str, int], float] = defaultdict(float)
        for d in decisions:
            if d["ablation"] == ablation:
                per_statement_static[(d["workload"], d["index"])] += d["analyze_seconds"] * 1000
        out["per_ablation"][ablation] = {
            "certificate_construction_ms": describe([r["bound_seconds"] * 1000 for r in mine]),
            "watermark_check_ms": describe([r["watermark_check_seconds"] * 1000 for r in mine]),
            "compile_ms": describe([r["compile_seconds"] * 1000 for r in mine]),
            "static_analysis_per_statement_ms": describe(list(per_statement_static.values())),
        }
    for meta in metas:
        out["snapshot_creation_seconds"][meta["workload"]] = {
            "extended": meta["extended_snapshot"]["seconds"],
            "original": (meta.get("original_snapshot") or {}).get("seconds"),
            "extended_breakdown": meta["extended_snapshot"]["summary"].get("build_seconds"),
        }
    out["shadow_ms"] = describe(shadow)
    oracle = [r["seconds"] * 1000 for r in rows if r["kind"] == "oracle"]
    out["oracle_execute_and_rollback_ms"] = describe(oracle)
    static_all = out["per_ablation"].get("all", {}).get("static_analysis_per_statement_ms", {})
    if static_all.get("n") and shadow:
        out["total_decision_ms_estimate"] = {
            "static_only_median": static_all["median"],
            "static_plus_shadow_median": static_all["median"] + quantile(shadow, 0.5),
        }
    return out


# ----------------------------------------------------------------------------- E8

def ablation_table(e1: dict[str, Any], e2: dict[str, Any], e3: dict[str, Any]) -> list[dict[str, Any]]:
    table = []
    for ablation in _ordered(set(e1) | set(e2) | set(e3)):
        ratio = (e2.get(ablation) or {}).get("ratio_U_over_A", {})
        cov = (e3.get(ablation) or {}).get("all-relations", {})
        table.append({
            "ablation": ablation,
            "certified_underestimations": (e1.get(ablation) or {}).get("certified_underestimations"),
            "incorrect_static_safe": (e1.get(ablation) or {}).get("incorrect_static_safe"),
            "median_U_over_A": ratio.get("median"), "p95_U_over_A": ratio.get("p95"),
            "worst_U_over_A": ratio.get("max"),
            "static_safe": cov.get("certified_safe"), "static_violation": cov.get("certified_violation_blocked"),
            "shadow": cov.get("shadow_or_undecidable"),
        })
    return table


def write_csv(path: Path, table: list[dict[str, Any]]) -> None:
    import csv

    path.parent.mkdir(parents=True, exist_ok=True)
    if not table:
        path.write_text("", encoding="utf-8")
        return
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(table[0]))
        writer.writeheader()
        writer.writerows(table)


def markdown_table(table: list[dict[str, Any]], floatfmt: str = "{:.3g}") -> str:
    if not table:
        return "_no rows_\n"
    keys = list(table[0])

    def fmt(value: Any) -> str:
        if value is None:
            return "–"
        if isinstance(value, float):
            return floatfmt.format(value)
        return str(value)

    lines = ["| " + " | ".join(keys) + " |", "|" + "---|" * len(keys)]
    lines += ["| " + " | ".join(fmt(row[k]) for k in keys) + " |" for row in table]
    return "\n".join(lines) + "\n"
