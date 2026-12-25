#!/usr/bin/env python3
"""Analyses for the PVLDB evaluation that read finished raw results only (nothing is re-measured).

  E12  verification cost per statement and guard (static decision time), and the resource summary of
       every notebook step (results/pvldb/resources/*.json, written by scripts/pvldb_tools.py)
  E14  false-positive / false-negative analysis: statement-level confusion matrix per workload, guard
       and threshold K, with Wilson 95 % intervals (an observed 0 is reported with its upper bound)
  E16  baseline fairness: the EXPLAIN-estimate guard with a safety margin m swept over 0.1 ... 1000,
       including the oracle-tuned margin (the best setting the baseline could have, chosen with the
       oracle's answers - an optimistic upper bound for the baseline, not a deployable setting)
  E17  statistical robustness: 95 % bootstrap intervals (statements resampled) for the unsafe-execution,
       false-rejection and static-execution shares of every guard

Inputs:  results/realdata/raw/<dataset>.jsonl[.gz] (+ pessimistic-bound and count-probe sidecars) and
         results/extensions/llm/raw/llm-*.jsonl[.gz] (LLM-written SQL).
Outputs: results/pvldb/analysis/*.csv and results/reports/PVLDB_ANALYSIS.md.

Definitions (statement level, invariants on every relation the statement can change, threshold K):
  violating   the oracle says some relation changes by more than K rows
  execute     every check is statically *satisfied* (the statement runs without a trial)
  block       some check is statically *violated*
  defer       otherwise (trial run / shadow execution decides)
  FN          violating and executed               (unsafe admission; must be 0 for a sound guard)
  FP          not violating and blocked             (false rejection)
  deferred statements are neither: the trial run decides them on the real effect.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import random
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from invariantguard.experiments.research import analysis  # noqa: E402
from invariantguard.experiments.research import baselines as B  # noqa: E402
from invariantguard.experiments.research import countprobe as CP  # noqa: E402
from invariantguard.experiments.research import pessbound as P  # noqa: E402

sys.path.insert(0, str(ROOT / "scripts"))
from build_realdata_report import static_latency_ms  # noqa: E402

OUT = ROOT / "results/pvldb/analysis"
REPORT = ROOT / "results/reports/PVLDB_ANALYSIS.md"
GUARDS = ["original", "fixed", "all", B.PROBE, B.PESSBOUND, B.COMBINED, *B.BASELINES]
MARGINS = [0.1, 0.5, 1, 2, 5, 10, 100, 1000]
Z = 1.959963984540054


def wilson(k: int, n: int) -> tuple[float | None, float | None]:
    if n == 0:
        return None, None
    p = k / n
    d = 1 + Z * Z / n
    c = (p + Z * Z / (2 * n)) / d
    h = Z * math.sqrt(p * (1 - p) / n + Z * Z / (4 * n * n)) / d
    return max(0.0, c - h), min(1.0, c + h)


def raw_files() -> list[tuple[str, str, Path]]:
    """(workload, source, path): template workloads first, then LLM runs."""
    out = []
    for base, prefix in ((ROOT / "results/realdata/raw", ""), (ROOT / "results/extensions/llm/raw", "llm-")):
        if not base.exists():
            continue
        for meta in sorted(base.glob(f"{prefix}*.metadata.json")):
            stem = meta.name[: -len(".metadata.json")]
            plain = base / f"{stem}.jsonl"
            path = plain if plain.exists() else plain.with_name(plain.name + ".gz")
            if path.exists():
                source = "template" if not prefix else (stem.split("--", 1)[1] if "--" in stem else "llm")
                workload = stem if not prefix else stem.removeprefix("llm-").split("--", 1)[0]
                out.append((workload, source, path))
    return out


def load(path: Path) -> list[dict[str, Any]]:
    rows = CP.attach(P.attach(analysis.read_rows([path]), path), path)
    return rows + B.decision_rows(rows)


def statement_outcomes(rows: Iterable[dict]) -> dict[tuple[str, int], dict[int, tuple[bool, str]]]:
    """(guard, K) -> {statement index: (violating, action)}."""
    by: dict[tuple[str, int, int], list[dict]] = defaultdict(list)
    for r in rows:
        if r["kind"] == "decision" and r["oracle_success"]:
            by[(r["ablation"], r["threshold"], r["index"])].append(r)
    out: dict[tuple[str, int], dict[int, tuple[bool, str]]] = defaultdict(dict)
    for (guard, k, i), checks in by.items():
        verdicts = [c["verdict"] for c in checks]
        action = ("block" if "violated" in verdicts else
                  "execute" if all(v == "satisfied" for v in verdicts) else "defer")
        out[(guard, k)][i] = (any(c["truth_violated"] for c in checks), action)
    return out


def confusion(outcomes: dict[int, tuple[bool, str]]) -> dict[str, Any]:
    c = Counter((("viol" if v else "safe") + ":" + a) for v, a in outcomes.values())
    n = sum(c.values())
    violating = c["viol:execute"] + c["viol:block"] + c["viol:defer"]
    safe = n - violating
    fn_lo, fn_hi = wilson(c["viol:execute"], violating)
    fp_lo, fp_hi = wilson(c["safe:block"], safe)
    return {
        "statements": n, "violating": violating, "safe": safe,
        "TP_correct_block": c["viol:block"], "FN_unsafe_execute": c["viol:execute"],
        "FP_false_block": c["safe:block"], "TN_correct_execute": c["safe:execute"],
        "deferred_violating": c["viol:defer"], "deferred_safe": c["safe:defer"],
        "FN_rate": c["viol:execute"] / violating if violating else None, "FN_rate_wilson95_hi": fn_hi,
        "FP_rate": c["safe:block"] / safe if safe else None, "FP_rate_wilson95_lo": fp_lo, "FP_rate_wilson95_hi": fp_hi,
        "decided_share": (n - c["viol:defer"] - c["safe:defer"]) / n if n else None,
        "precision_block": c["viol:block"] / (c["viol:block"] + c["safe:block"]) if (c["viol:block"] + c["safe:block"]) else None,
        "recall_block": c["viol:block"] / violating if violating else None,
    }


def shares(outcomes: dict[int, tuple[bool, str]], idx: list[int]) -> tuple[float, float, float]:
    n = len(idx) or 1
    unsafe = sum(1 for i in idx if outcomes[i] == (True, "execute"))
    false_block = sum(1 for i in idx if outcomes[i] == (False, "block"))
    execute = sum(1 for i in idx if outcomes[i][1] == "execute")
    return unsafe / n, false_block / n, execute / n


def bootstrap(per_k: dict[int, dict[int, tuple[bool, str]]], reps: int, seed: int) -> dict[str, Any]:
    """Mean over K of each share, with a 95 % percentile interval from resampling statements."""
    common = sorted(set.intersection(*(set(o) for o in per_k.values()))) if per_k else []
    if not common:
        return {}

    def point(idx):
        vals = [shares(o, idx) for o in per_k.values()]
        return tuple(statistics.fmean(v[j] for v in vals) for j in range(3))

    rng = random.Random(seed)
    est = point(common)
    draws = [point([rng.choice(common) for _ in common]) for _ in range(reps)]
    out = {"statements": len(common), "thresholds": len(per_k)}
    for j, name in enumerate(("unsafe_execute", "false_block", "static_execute")):
        xs = sorted(d[j] for d in draws)
        out[name] = est[j]
        out[f"{name}_ci95_lo"] = xs[int(0.025 * (reps - 1))]
        out[f"{name}_ci95_hi"] = xs[int(0.975 * (reps - 1))]
    return out


def explain_sweep(rows: list[dict]) -> list[dict[str, Any]]:
    """EXPLAIN-estimate guard with margin m: execute if est*m <= K, block if est/m > K, else defer."""
    oracle = {r["index"]: r for r in rows if r["kind"] == "oracle" and r.get("success")}
    grid: dict[tuple[int, int], bool] = defaultdict(bool)
    for r in rows:
        if r["kind"] == "decision" and r["ablation"] == "all" and r["oracle_success"]:
            grid[(r["index"], r["threshold"])] |= bool(r["truth_violated"])
    out = []
    for m in MARGINS:
        c = Counter()
        for (i, k), violating in grid.items():
            est = oracle.get(i, {}).get("explain_rows")
            if est is None:
                action = "defer"
            elif est * m <= k:
                action = "execute"
            elif est / m > k:
                action = "block"
            else:
                action = "defer"
            c[("viol" if violating else "safe") + ":" + action] += 1
        n = sum(c.values()) or 1
        out.append({"margin": m, "checks": n, "unsafe_execute": c["viol:execute"],
                    "unsafe_execute_share": c["viol:execute"] / n, "false_block_share": c["safe:block"] / n,
                    "static_execute_share": (c["viol:execute"] + c["safe:execute"]) / n,
                    "deferred_share": (c["viol:defer"] + c["safe:defer"]) / n})
    return out


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    if not rows:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    keys = list(dict.fromkeys(k for r in rows for k in r))
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)


def pct(x: Any, digits: int = 2) -> str:
    return "—" if x is None else f"{100 * x:.{digits}f}%"


def resources() -> list[dict[str, Any]]:
    rows = []
    for path in sorted((ROOT / "results/pvldb/resources").glob("*.json")):
        for r in json.loads(path.read_text(encoding="utf-8")):
            pg = [c for c in (r.get("containers") or {}).values()]
            rows.append({"step": r["label"], "exit_code": r["exit_code"], "wall_seconds": r["wall_seconds"],
                         "harness_cpu_seconds": r["harness_cpu_seconds"],
                         "harness_peak_rss_mib": round(r["harness_peak_rss_bytes"] / 2**20, 1),
                         "postgres_peak_mem_mib": round(max((c["mem_bytes_max"] or 0) for c in pg) / 2**20, 1) if pg else None,
                         "postgres_mean_cpu_percent": round(max((c["cpu_percent_mean"] or 0) for c in pg), 1) if pg else None,
                         "database_growth_mib": round((r["database_bytes_after"] - r["database_bytes_before"]) / 2**20, 1)
                         if r.get("database_bytes_after") is not None and r.get("database_bytes_before") is not None else None,
                         "started": r["started"]})
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--bootstrap", type=int, default=1000, help="bootstrap repetitions")
    parser.add_argument("--seed", type=int, default=20261217)
    parser.add_argument("--no-llm", action="store_true", help="template workloads only")
    args = parser.parse_args()

    conf_rows, boot_rows, sweep_rows, cost_rows = [], [], [], []
    files = [f for f in raw_files() if not (args.no_llm and f[1] != "template")]
    if not files:
        print("no raw results yet: run the main experiment (and the LLM evaluation) first")
    for workload, source, path in files:
        print(f"[analysis] {workload} / {source}: {path.relative_to(ROOT)}", flush=True)
        rows = load(path)
        outcomes = statement_outcomes(rows)
        guards = [g for g in GUARDS if any(key[0] == g for key in outcomes)]
        for g in guards:
            per_k = {k: o for (gg, k), o in outcomes.items() if gg == g}
            for k, o in sorted(per_k.items()):
                conf_rows.append({"workload": workload, "source": source, "guard": g, "K": k, **confusion(o)})
            b = bootstrap(per_k, args.bootstrap, args.seed)
            if b:
                boot_rows.append({"workload": workload, "source": source, "guard": g, **b})
            if g in ("original", "all", B.PROBE, B.PESSBOUND, "baseline-explain"):
                lat = static_latency_ms(rows, g)
                cost_rows.append({"workload": workload, "source": source, "guard": g,
                                  **{f"static_ms_{k}": v for k, v in (lat or {}).items()}})
        if source == "template":
            for s in explain_sweep(rows):
                sweep_rows.append({"workload": workload, **s})
        del rows

    res_rows = resources()
    OUT.mkdir(parents=True, exist_ok=True)
    write_csv(OUT / "E14_confusion.csv", conf_rows)
    write_csv(OUT / "E17_bootstrap.csv", boot_rows)
    write_csv(OUT / "E16_explain_margin_sweep.csv", sweep_rows)
    write_csv(OUT / "E12_verification_cost.csv", cost_rows)
    write_csv(OUT / "E12_resources.csv", res_rows)

    lines = ["# PVLDB evaluation — false positives/negatives, baseline tuning, bootstrap intervals, cost", "",
             "Built by `scripts/pvldb_analysis.py` from the raw results of this run only.  Statement level, "
             "invariants on every relation the statement can change; *defer* = decided by the trial run.", ""]
    lines += ["## E14 False negatives (unsafe admissions) and false positives (false rejections)", "",
              "Summed over K.  FN = violating statement executed without a trial; FP = safe statement blocked.  "
              "Wilson 95 % upper bound shown for the FN rate (an observed 0 is not a proof of 0).", "",
              "| workload | source | guard | statements×K | violating | FN | FN rate (95 % hi) | FP | FP rate | decided |",
              "|---|---|---|---|---|---|---|---|---|---|"]
    agg: dict[tuple[str, str, str], Counter] = defaultdict(Counter)
    for r in conf_rows:
        a = agg[(r["workload"], r["source"], r["guard"])]
        for key in ("statements", "violating", "safe", "FN_unsafe_execute", "FP_false_block",
                    "deferred_violating", "deferred_safe"):
            a[key] += r[key]
    for (w, s, g), a in agg.items():
        _, hi = wilson(a["FN_unsafe_execute"], a["violating"])
        decided = (a["statements"] - a["deferred_violating"] - a["deferred_safe"]) / a["statements"] if a["statements"] else None
        lines.append(f"| {w} | {s} | {g} | {a['statements']:,} | {a['violating']:,} | {a['FN_unsafe_execute']:,} | "
                     f"{pct(a['FN_unsafe_execute'] / a['violating'] if a['violating'] else None)} ({pct(hi)}) | "
                     f"{a['FP_false_block']:,} | {pct(a['FP_false_block'] / a['safe'] if a['safe'] else None)} | {pct(decided, 1)} |")
    lines += ["", "Per K: `results/pvldb/analysis/E14_confusion.csv`.", ""]
    lines += ["## E16 EXPLAIN-estimate guard with a tuned safety margin", "",
              "execute if estimate × m ≤ K, block if estimate / m > K, else trial.  The *oracle-tuned* margin is the "
              "smallest m with no unsafe execution on that workload — chosen with the oracle's answers, so it is the "
              "best case for this baseline.", "",
              "| workload | margin m | unsafe executions | unsafe share | false blocks | executed statically | deferred |",
              "|---|---|---|---|---|---|---|"]
    for r in sweep_rows:
        lines.append(f"| {r['workload']} | {r['margin']:g} | {r['unsafe_execute']:,} | {pct(r['unsafe_execute_share'])} | "
                     f"{pct(r['false_block_share'])} | {pct(r['static_execute_share'])} | {pct(r['deferred_share'])} |")
    lines.append("")
    for w in sorted({r["workload"] for r in sweep_rows}):
        ok = [r for r in sweep_rows if r["workload"] == w and r["unsafe_execute"] == 0]
        best = min(ok, key=lambda r: r["margin"]) if ok else None
        lines.append(f"* {w}: oracle-tuned margin "
                     + (f"m = {best['margin']:g}: static execution {pct(best['static_execute_share'])}, "
                        f"false blocks {pct(best['false_block_share'])}" if best else "none of the margins is free of unsafe executions"))
    lines += ["", "## E17 Bootstrap 95 % intervals (statements resampled, mean over K)", "",
              f"{args.bootstrap} resamples, seed {args.seed}.", "",
              "| workload | source | guard | n | unsafe execute | false block | static execute |", "|---|---|---|---|---|---|---|"]
    for r in boot_rows:
        lines.append(f"| {r['workload']} | {r['source']} | {r['guard']} | {r['statements']} | "
                     f"{pct(r['unsafe_execute'])} [{pct(r['unsafe_execute_ci95_lo'])}, {pct(r['unsafe_execute_ci95_hi'])}] | "
                     f"{pct(r['false_block'])} [{pct(r['false_block_ci95_lo'])}, {pct(r['false_block_ci95_hi'])}] | "
                     f"{pct(r['static_execute'])} [{pct(r['static_execute_ci95_lo'])}, {pct(r['static_execute_ci95_hi'])}] |")
    lines += ["", "## E12 Verification cost per statement (static decision, ms)", "",
              "| workload | source | guard | median | p95 | p99 | n |", "|---|---|---|---|---|---|---|"]
    for r in cost_rows:
        f = lambda x: "—" if x is None else f"{x:.3g}"  # noqa: E731
        lines.append(f"| {r['workload']} | {r['source']} | {r['guard']} | {f(r.get('static_ms_median'))} | "
                     f"{f(r.get('static_ms_p95'))} | {f(r.get('static_ms_p99'))} | {r.get('static_ms_n', '—')} |")
    lines += ["", "## E12 Resources per notebook step", "",
              "| step | exit | wall s | harness CPU s | harness peak RSS MiB | PostgreSQL peak MiB | PostgreSQL mean CPU % | DB growth MiB |",
              "|---|---|---|---|---|---|---|---|"]
    for r in res_rows:
        lines.append(f"| {r['step']} | {r['exit_code']} | {r['wall_seconds']:.0f} | {r['harness_cpu_seconds']:.0f} | "
                     f"{r['harness_peak_rss_mib']} | {r['postgres_peak_mem_mib']} | {r['postgres_mean_cpu_percent']} | "
                     f"{r['database_growth_mib']} |")
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("wrote", REPORT.relative_to(ROOT), "and", OUT.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
