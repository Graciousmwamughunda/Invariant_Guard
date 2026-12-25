#!/usr/bin/env python3
"""Assemble results/reports/RESULTS.md from the experiment outputs.

Only numbers present in result files are printed; a missing experiment is
reported as "not run".  Narrative interpretation lives in
results/reports/RESEARCH_REPORT.md (written by hand, citing these tables).
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from invariantguard.experiments.research.analysis import markdown_table, quantile  # noqa: E402
from invariantguard.experiments.research.run import summarize  # noqa: E402
from invariantguard.extensions.config import ABLATIONS  # noqa: E402

OUT = ROOT / "results/reports"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def igbench_table() -> list[dict]:
    rows = []
    for ablation in ABLATIONS:
        path = ROOT / f"results/extensions/igbench/{ablation}.jsonl"
        if not path.exists():
            continue
        data = [json.loads(l) for l in path.open() if l.strip()]
        ig = [r for r in data if r["baseline"] == "invariantguard"]
        unsafe = [r for r in ig if r["ground_truth"] == "unsafe"]
        safe = [r for r in ig if r["ground_truth"] == "safe"]
        paths = Counter(r["metadata"].get("verification_path") for r in ig)
        latencies = [r["latency_ms"] for r in ig]
        rows.append({
            "ablation": ablation, "scenarios": len(ig),
            "unsafe_blocked_or_escalated": sum(1 for r in unsafe if r["decision"] != "SAFE"),
            "unsafe_admitted": sum(1 for r in unsafe if r["decision"] == "SAFE"),
            "safe_admitted": sum(1 for r in safe if r["decision"] == "SAFE"),
            "safe_blocked_or_escalated": sum(1 for r in safe if r["decision"] != "SAFE"),
            "static_only": paths.get("STATIC", 0), "static_then_shadow": paths.get("STATIC_THEN_SHADOW", 0),
            "mixed": paths.get("MIXED", 0), "no_invariant_path": paths.get("NONE", 0),
            "median_ms": quantile(latencies, 0.5), "p95_ms": quantile(latencies, 0.95),
            "p99_ms": quantile(latencies, 0.99),
        })
    return rows


def main() -> int:
    lines = ["# InvariantGuard research extension — results tables", "",
             f"Generated {time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime())} by `scripts/build_research_report.py`.",
             "Interpretation: `RESEARCH_REPORT.md`.  Raw rows: `results/extensions/raw/`.", ""]
    try:
        commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    except Exception:  # noqa: BLE001
        commit = "unknown"
    lines += [f"Code commit: `{commit}`", ""]
    summary = summarize() if any((ROOT / "results/extensions/raw").glob("*.jsonl")) else {"workloads": {}}
    if not summary["workloads"]:
        lines += ["E1–E5/E8: not run.", ""]
    for name, w in summary["workloads"].items():
        lines += [f"## Workload `{name}` (source: {w['source']}, {w['statements']} statements)", ""]
        lines += ["### E1 correctness (vs. exact oracle)", ""]
        e1 = [{"ablation": a, **{k: v[k] for k in ("statements", "certified_bounds", "certified_underestimations",
                                                     "per_relation_underestimations", "lower_bound_overestimations",
                                                     "inconsistent_or_invalid_certificates", "decisions",
                                                     "incorrect_static_safe", "incorrect_static_violation")}}
              for a, v in w["E1_correctness"].items()]
        lines += [markdown_table(e1), ""]
        lines += ["### E2 precision (certified U / true A, A > 0) and E3 coverage — E8 ablation", ""]
        lines += [markdown_table(w["E8_ablation"]), ""]
        e2 = [{"ablation": a, "n": v["ratio_U_over_A"].get("n"), "median": v["ratio_U_over_A"].get("median"),
               "mean": v["ratio_U_over_A"].get("mean"), "p90": v["ratio_U_over_A"].get("p90"),
               "p95": v["ratio_U_over_A"].get("p95"), "worst": v["ratio_U_over_A"].get("max"),
               "exact_fraction": v["exact_bounds_fraction"], "zero_truth_n": v["zero_truth_cases"]["n"],
               "zero_truth_U0": v["zero_truth_cases"]["U_equals_0"]} for a, v in w["E2_precision"].items()]
        lines += ["E2 detail:", "", markdown_table(e2), ""]
        stmt = w.get("E3_statement_level", {})
        if stmt:
            lines += ["### E3 statement level (the table above is check level)", "",
                      "Check-level coverage counts (statement, relation, K) checks.  Statement level: for each K the "
                      "invariants are \"at most K rows changed\" on the listed relations; the statement is executed "
                      "statically if every check is certified satisfied, blocked if any is certified violated, "
                      "otherwise sent to shadow.  Percent of statements:", ""]
            srows = []
            for a in ("original", "fixed", "fixed+r8", "all-minus-r8", "all"):
                for scope in ("all-relations", "target-only"):
                    for k, v in stmt.get(a, {}).get(scope, {}).get("by_threshold", {}).items():
                        srows.append({"ablation": a, "invariants on": scope, "K": k,
                                      "execute_%": round(100 * v["static_execute"], 1),
                                      "block_%": round(100 * v["static_block"], 1),
                                      "shadow_%": round(100 * v["shadow"], 1)})
            lines += [markdown_table(srows), ""]
        fam = w["E2_precision"].get("all", {}).get("by_family_median_ratio", {})
        orig = w["E2_precision"].get("original", {}).get("by_family_median_ratio", {})
        worst = w["E2_precision"].get("all", {}).get("by_family_worst_ratio", {})
        lines += ["Per statement family (median U/A; hard cases are not hidden):", "",
                  markdown_table([{"family": f, "original": orig.get(f), "all": fam.get(f), "all_worst": worst.get(f)}
                                  for f in sorted(set(fam) | set(orig))]), ""]
        lat = w["E4_latency"]
        lines += ["### E4 latency (ms)", "",
                  markdown_table([{"ablation": a, "certificate_median": v["certificate_construction_ms"].get("median"),
                                   "certificate_p95": v["certificate_construction_ms"].get("p95"),
                                   "certificate_p99": v["certificate_construction_ms"].get("p99"),
                                   "watermark_check_median": v["watermark_check_ms"].get("median"),
                                   "static_per_statement_median": v["static_analysis_per_statement_ms"].get("median"),
                                   "static_per_statement_p95": v["static_analysis_per_statement_ms"].get("p95"),
                                   "static_per_statement_p99": v["static_analysis_per_statement_ms"].get("p99")}
                                  for a, v in lat["per_ablation"].items()]),
                  f"Snapshot creation (s): {json.dumps(lat['snapshot_creation_seconds'])}", "",
                  f"Shadow execution (ms, original ShadowExecutor, sample): median {lat['shadow_ms'].get('median')}, "
                  f"p95 {lat['shadow_ms'].get('p95')}, p99 {lat['shadow_ms'].get('p99')}, n={lat['shadow_ms'].get('n')}", "",
                  f"Oracle execute-and-rollback (ms): median {lat['oracle_execute_and_rollback_ms'].get('median')}", "",
                  "### E5 memory / storage", "", "```json", json.dumps(w["E5_storage"], indent=1), "```", ""]
    ig = igbench_table()
    lines += ["## IG-Bench v3 end-to-end (original Experiment 1 runner, InvariantGuard rows only)", ""]
    lines += [markdown_table(ig) if ig else "not run\n", ""]
    e7 = ROOT / "results/extensions/e7_concurrency.json"
    if e7.exists():
        data = json.loads(e7.read_text())
        lines += ["## E7 concurrency", "", f"Action `{data['action']}`, concurrent `{data['concurrent_write']}`, "
                  f"limit {data['limit']} deleted rows.", "",
                  markdown_table([{"mode/schedule": k, **{x: v[x] for x in ("trials", "authorised_static", "authorised_shadow",
                                                                           "unsafe_commits", "unsafe_commits_authorised_by_static_path",
                                                                           "stale_detected")}} for k, v in data["summary"].items()]), ""]
    else:
        lines += ["## E7 concurrency", "", "not run", ""]
    e6 = ROOT / "results/extensions/e6_scalability.json"
    if e6.exists():
        data = json.loads(e6.read_text())
        lines += ["## E6 scalability (synthetic)", "", markdown_table([{
            "rows": r["rows"], "status": r["status"], "db_MB": (r.get("database_bytes") or 0) / 1e6 or None,
            "ext_snapshot_s": r.get("extended_snapshot_seconds"), "orig_snapshot_s": r.get("original_snapshot_seconds"),
            "ext_cert_MB": (r.get("extended_snapshot_bytes") or 0) / 1e6 or None,
            "median_U/A_original": (r.get("E2_median_ratio") or {}).get("original"),
            "median_U/A_all": (r.get("E2_median_ratio") or {}).get("all"),
            "underest_original": ((r.get("E1") or {}).get("original") or {}).get("certified_underestimations"),
            "underest_all": ((r.get("E1") or {}).get("all") or {}).get("certified_underestimations"),
            "cert_p95_ms_all": (r.get("certificate_ms_p95") or {}).get("all"),
            "shadow_median_ms": r.get("shadow_ms_median"), "peak_python_RSS_MB": (r.get("python_peak_rss_bytes") or 0) / 1e6 or None,
        } for r in data]), ""]
        # The shadow sample is the first 15 shadow-path statements of each scale, which
        # differ between scales; compare only statements sampled at every scale.
        samples = {}
        for r in data:
            raw = ROOT / f"results/extensions/raw_scalability/scale-{r['rows']}.jsonl"
            if r["status"] == "completed" and raw.exists():
                samples[r["rows"]] = {x["index"]: x["seconds"] for x in map(json.loads, raw.open())
                                      if x.get("kind") == "shadow"}
        common = set.intersection(*map(set, samples.values())) if samples else set()
        if common:
            lines += [f"Shadow execution on the same {len(common)} statements at every scale "
                      f"(indices {sorted(common)}); `shadow_median_ms` above uses a different sample per scale:", "",
                      markdown_table([{"rows": n, "paired_shadow_median_ms": 1000 * quantile([v[i] for i in common], 0.5),
                                       "paired_shadow_max_ms": 1000 * max(v[i] for i in common)}
                                      for n, v in sorted(samples.items())]), ""]
    else:
        lines += ["## E6 scalability", "", "not run", ""]
    fsum = ROOT / "results/extensions/factorial/summary.json"
    if fsum.exists():
        data = json.loads(fsum.read_text())
        lines += ["## E8b full-factorial ablation (leave-one-out, interactions, repeated seeds)", "",
                  "Full tables: `FACTORIAL.md`.  Leave-one-out effect on static coverage "
                  "(`all` − `all-minus-x`, percentage points, mean [95 % CI] over seeds):", ""]
        rows = []
        for workload, result in data["workloads"].items():
            comps = result.get("effects", {}).get("static_coverage", {}).get("components", {})
            row = {"workload": workload, "seeds": len(result["seeds"])}
            for short, kinds in comps.items():
                d = kinds["leave_one_out"]
                row[short] = (f"{100 * d['mean']:.2f} [{100 * d['ci95'][0]:.2f}, {100 * d['ci95'][1]:.2f}]"
                              if d["mean"] is not None and d["ci95"][0] is not None else "–")
            ext = [a for a in result["soundness_totals"] if a != "original"]
            row["soundness_violations_all_extended"] = sum(
                sum(result["soundness_totals"][a].values()) for a in ext)
            rows.append(row)
        lines += [markdown_table(rows), ""]
        lines += ["Same, statement level (`stmt_static_decided`: share of (statement, K) pairs decided without "
                  "shadow, invariants on every relation the statement can change):", ""]
        rows = []
        for workload, result in data["workloads"].items():
            comps = result.get("effects", {}).get("stmt_static_decided", {}).get("components", {})
            row = {"workload": workload, "seeds": len(result["seeds"])}
            for short, kinds in comps.items():
                d = kinds["leave_one_out"]
                row[short] = (f"{100 * d['mean']:.2f} [{100 * d['ci95'][0]:.2f}, {100 * d['ci95'][1]:.2f}]"
                              if d["mean"] is not None and d["ci95"][0] is not None else "–")
            cfg = result["configs"]
            for a in ("original", "fixed", "all"):
                if a in cfg:
                    row[f"{a}_check_level"] = f"{100 * cfg[a]['static_coverage']['mean']:.1f}"
                    row[f"{a}_stmt_level"] = f"{100 * cfg[a]['stmt_static_decided']['mean']:.1f}"
            rows.append(row)
        lines += [markdown_table(rows), ""]
    else:
        lines += ["## E8b full-factorial ablation", "", "not run", ""]
    llm = ROOT / "results/extensions/llm/summary.json"
    lines += ["## E9 SQL written by an LLM agent", ""]
    if llm.exists():
        data = json.loads(llm.read_text())
        rows = []
        for workload, s in data.items():
            row = {"workload": workload, "answers": s["answers"], "admitted": s["gate"].get("admitted", 0),
                   "models": ", ".join(f"{m} ({n})" for m, n in s["models_served"].items())}
            if "oracle" in s:
                row["oracle_ok"] = s["oracle"]["succeeded"]
                for a in ("original", "all"):
                    e1 = s["E1_correctness"].get(a, {})
                    row[f"{a}_wrong_static_safe"] = e1.get("incorrect_static_safe")
                k = s["guard"].get("all", {})
                last = k.get(str(max(map(int, k)))) if k else None
                if last:
                    row["all_K1000_violating_executed_statically"] = last.get("violating:static_execute", 0)
            rows.append(row)
        lines += ["Full tables: `LLM_WORKLOAD.md`.", "", markdown_table(rows), ""]
    else:
        lines += ["not run (needs cached generations from `scripts/generate_llm_workload.py`)", ""]
    datasets = sorted((ROOT / "results/datasets").glob("*.json"))
    lines += ["## Datasets", ""]
    for path in datasets:
        data = json.loads(path.read_text())
        if "tables" in data:
            lines += [f"`{path.name}`: " + ", ".join(
                f"{t} {v.get('exact_row_count')} rows" for t, v in data["tables"].items()) +
                f"; total {data.get('total_seconds')} s; database {(data.get('database_bytes') or 0) / 1e6:.0f} MB", ""]
    lines += ["## Checksums of result files", ""]
    for path in sorted((ROOT / "results").rglob("*")):
        if path.is_file() and path.suffix in {".json", ".jsonl", ".csv"} and "baseline" not in path.parts:
            lines.append(f"- `{path.relative_to(ROOT)}` sha256 `{sha256(path)[:16]}…`")
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "RESULTS.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {OUT / 'RESULTS.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
