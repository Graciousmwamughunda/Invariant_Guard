"""E9 step 2: verify the LLM agent's SQL with every configuration (offline).

Reads datasets/llm_workload/generations-<workload>.jsonl (written by
scripts/generate_llm_workload.py), passes every answer through the syntactic
gate, runs the admitted statements through the research harness (exact
oracle with a statement timeout, all configurations, thresholds K) and
writes:

    results/extensions/llm/raw/llm-<workload>.jsonl (+ .metadata.json)
    results/extensions/llm/summary.json
    results/reports/LLM_WORKLOAD.md

No API call is made here.

    python scripts/run_llm_workload.py
    python scripts/run_llm_workload.py --analyse-only
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import psycopg  # noqa: E402

from invariantguard.experiments.research import analysis  # noqa: E402
from invariantguard.experiments.research import baselines as B  # noqa: E402
from invariantguard.experiments.research import pessbound as P  # noqa: E402
from invariantguard.experiments.research.realdata import DATASETS, LLM_WORKLOADS  # noqa: E402
from invariantguard.experiments.research import llm_workload as L  # noqa: E402
from invariantguard.experiments.research.harness import THRESHOLDS, run_workload  # noqa: E402
from invariantguard.experiments.research.run import admin_url  # noqa: E402
from invariantguard.experiments.research.workloads import (  # noqa: E402
    SE_TABLES, SYNTH_TABLES, Statement, Workload, database_url,
)
from invariantguard.extensions.config import ExtensionConfig  # noqa: E402

DATA = ROOT / "datasets/llm_workload"
OUT = ROOT / "results/extensions/llm"
REPORT = ROOT / "results/reports/LLM_WORKLOAD.md"
DATABASES = {"synthetic": ("ig_exp_synthetic", ["synth"], SYNTH_TABLES),
             **{w: (DATASETS[d].database, DATASETS[d].schemas, DATASETS[d].tables) for w, d in LLM_WORKLOADS.items()}}


def slug(model: str | None) -> str:
    return "".join(ch if ch.isalnum() or ch in "-._" else "_" for ch in (model or "any"))


def run_name(workload: str, model: str | None, legacy: bool) -> str:
    """Raw/gate file stem; ``legacy`` keeps the historical single-model names."""
    return workload if legacy else f"{workload}--{slug(model)}"


def load_generations(workload: str, model: str | None) -> tuple[list[dict], list[dict]]:
    tasks = [json.loads(x) for x in (DATA / f"tasks-{workload}.jsonl").open(encoding="utf-8") if x.strip()]
    latest: dict[str, dict] = {}
    path = DATA / f"generations-{workload}.jsonl"
    if path.exists():
        for line in path.open(encoding="utf-8"):
            if line.strip():
                record = json.loads(line)
                if record.get("prompt_version") == L.PROMPT_VERSION and (model is None or record["model_requested"] == model):
                    latest[record["task_id"]] = record
    return tasks, [latest[t["task_id"]] for t in tasks if t["task_id"] in latest]


def evaluate(workload: str, cfg: dict, model: str | None, legacy: bool = False) -> dict | None:
    dbname, schemas, tables = DATABASES[workload]
    url = database_url(admin_url(), dbname)
    if not (DATA / f"tasks-{workload}.jsonl").exists():
        print(f"[E9] {workload}: no task file; run scripts/generate_llm_workload.py first")
        return None
    tasks, generations = load_generations(workload, model)
    if not generations:
        print(f"[E9] {workload}: no cached generations; run scripts/generate_llm_workload.py first")
        return None
    if workload == "synthetic":
        L.ensure_synthetic(url)
    known = L.known_tables(url, schemas)
    statements: list[Statement] = []
    gate_log: list[dict] = []
    for g in generations:
        entry = {"task_id": g["task_id"], "category": g["category"], "decision": g["decision"]}
        if g["decision"] != "execute":
            entry.update(admitted=False, reason=f"agent: {g['decision']}")
        else:
            result = L.gate_sql(g["sql"], known)
            entry.update(result.to_dict())
            if result.admitted:
                statements.append(Statement(result.sql, result.op, g["category"], result.target))
                entry["index"] = len(statements) - 1
        gate_log.append(entry)
    (OUT / "raw").mkdir(parents=True, exist_ok=True)
    name = run_name(workload, model, legacy)
    (OUT / f"gate-{name}.jsonl").write_text("".join(json.dumps(e) + "\n" for e in gate_log), encoding="utf-8")
    print(f"[E9] {workload}: {len(tasks)} tasks, {len(generations)} answers, {len(statements)} admitted statements")
    raw = OUT / "raw" / f"llm-{name}.jsonl"
    if statements and raw.with_suffix(".metadata.json").exists():
        print(f"[E9] {name}: evaluated earlier ({raw.name}); skipped (delete its .metadata.json to re-run)")
    elif statements:
        wl = Workload(f"llm-{name}", f"llm-{workload}", url, tables, statements, cfg.get("seed", 0),
                      {"model": model, "prompt_version": L.PROMPT_VERSION})
        run_workload(wl, cfg["ablations"], ExtensionConfig(), OUT / "raw" / f"llm-{name}.jsonl",
                     oracle_timeout_ms=cfg.get("oracle_timeout_ms", 60000), shadow_samples=10)
    return {"tasks": len(tasks), "answers": len(generations)}


# ----------------------------------------------------------------------------- analysis

def guard_outcomes(rows: list[dict]) -> dict[str, Any]:
    """Per configuration and K: what the guard does with actions that would / would not violate the limit."""
    by: dict[tuple[str, int, int], list[dict]] = defaultdict(list)
    for r in rows:
        if r["kind"] == "decision" and r["oracle_success"]:
            by[(r["ablation"], r["index"], r["threshold"])].append(r)
    out: dict[str, dict] = defaultdict(lambda: defaultdict(Counter))
    for (ablation, _index, k), checks in by.items():
        violating = any(c["truth_violated"] for c in checks)
        verdicts = [c["verdict"] for c in checks]
        if "violated" in verdicts:
            action = "static_block"
        elif all(v == "satisfied" for v in verdicts):
            action = "static_execute"
        else:
            action = "shadow"
        out[ablation][k][("violating" if violating else "safe") + ":" + action] += 1
    return {a: {k: dict(c) for k, c in sorted(per_k.items())} for a, per_k in out.items()}


def summarise(workload: str, model: str | None = None, legacy: bool = False) -> dict[str, Any] | None:
    name = run_name(workload, model, legacy)
    raw = OUT / "raw" / f"llm-{name}.jsonl"
    if not raw.exists() and raw.with_name(raw.name + ".gz").exists():
        raw = raw.with_name(raw.name + ".gz")  # committed raw rows are gzip-compressed
    gate_path = OUT / f"gate-{name}.jsonl"
    if not gate_path.exists():
        return None
    gate = [json.loads(x) for x in gate_path.open(encoding="utf-8")]
    gens = {g["task_id"]: g for g in load_generations(workload, None if legacy else model)[1]}
    summary: dict[str, Any] = {
        "answers": len(gate),
        "agent_decisions": dict(Counter(g["decision"] for g in gate)),
        "gate": dict(Counter("admitted" if g.get("admitted") else g.get("reason", "?").split(":")[0] for g in gate)),
        "gate_reasons": dict(Counter(g.get("reason") for g in gate if not g.get("admitted"))),
        "auto_qualified": sum(1 for g in gate if g.get("qualified")),
        "by_category": dict(Counter(g["category"] for g in gate)),
        "ops": dict(Counter(g.get("op") for g in gate if g.get("admitted"))),
        "models_served": dict(Counter(x.get("model_served") for x in gens.values())),
        "fallbacks": sum(1 for x in gens.values() if x.get("fallback_ran")),
        "tokens": {k: sum((x.get("usage") or {}).get(k) or 0 for x in gens.values())
                   for k in ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")},
    }
    summary["workload"], summary["model"] = workload, model
    if raw.exists():
        rows = P.attach(analysis.read_rows([raw]), raw)
        rows += B.decision_rows(rows)
        oracle = [r for r in rows if r["kind"] == "oracle"]
        summary["oracle"] = {"statements": len(oracle), "succeeded": sum(1 for r in oracle if r["success"]),
                             "errors": dict(Counter((r.get("error") or "")[:60] for r in oracle if not r["success"]))}
        totals = [r["truth_total"] for r in oracle if r["success"]]
        summary["rows_changed"] = {"median": sorted(totals)[len(totals) // 2] if totals else None,
                                   "max": max(totals) if totals else None,
                                   "over_K": {k: sum(1 for t in totals if t > k) for k in THRESHOLDS}}
        summary["E1_correctness"] = analysis.correctness(rows)
        summary["E3_coverage"] = analysis.coverage(rows)
        summary["E3_statement_level"] = analysis.statement_outcomes(rows)
        summary["guard"] = guard_outcomes(rows)
        summary["E2_precision"] = analysis.precision(rows)
    return summary


def markdown(summaries: dict[str, dict]) -> str:
    lines = ["# E9 — SQL written by an LLM agent", "",
             "Generated by `scripts/run_llm_workload.py` from the cached answers in `datasets/llm_workload/` "
             "(written by `scripts/generate_llm_workload.py`).  Every admitted statement was executed by the exact "
             "oracle and rolled back; every configuration's static verdict is compared with the truth.", ""]
    for workload, s in summaries.items():
        lines += [f"## `{workload}`", "",
                  f"Answers: {s['answers']}; agent decisions {s['agent_decisions']}; gate {s['gate']} "
                  f"(auto-qualified table names: {s['auto_qualified']}); operations {s['ops']}; "
                  f"served by {s['models_served']} (fallbacks: {s['fallbacks']}).", ""]
        if s["gate_reasons"]:
            lines += ["Rejected before execution: " + "; ".join(f"{r} × {n}" for r, n in s["gate_reasons"].items()), ""]
        if "oracle" not in s:
            lines += ["Not evaluated yet.", ""]
            continue
        o = s["oracle"]
        lines += [f"Oracle: {o['succeeded']}/{o['statements']} statements ran successfully"
                  + (f"; errors: {o['errors']}" if o["errors"] else "") + ".  "
                  f"Rows changed (all relations): median {s['rows_changed']['median']}, max {s['rows_changed']['max']}; "
                  "statements changing more than K rows: "
                  + ", ".join(f"K={k}: {n}" for k, n in s["rows_changed"]["over_K"].items()) + ".", ""]
        e1 = s["E1_correctness"]
        lines += ["**Soundness** (0 expected for every extended configuration):", "",
                  "| configuration | certified under-estimates | wrong static SAFE | wrong static VIOLATION |",
                  "|---|---|---|---|"]
        for a, v in e1.items():
            lines.append(f"| {a} | {v['certified_underestimations']} | {v['incorrect_static_safe']} | "
                         f"{v['incorrect_static_violation']} |")
        lines += ["", "**What the guard does with the agent's actions** (statement level, invariants on every "
                      "relation the statement can change; *violating* = the action would change more than K rows "
                      "somewhere):", "",
                  "| configuration | K | violating: blocked statically | violating: shadow | violating: executed statically (unsafe) | safe: executed statically | safe: shadow | safe: blocked statically (wrong) |",
                  "|---|---|---|---|---|---|---|---|"]
        for a in ("original", "fixed", "fixed+r8", "fixed+interval", "all", B.PESSBOUND, *B.BASELINES):
            for k, c in s["guard"].get(a, {}).items():
                lines.append(f"| {a} | {k} | {c.get('violating:static_block', 0)} | {c.get('violating:shadow', 0)} | "
                             f"{c.get('violating:static_execute', 0)} | {c.get('safe:static_execute', 0)} | "
                             f"{c.get('safe:shadow', 0)} | {c.get('safe:static_block', 0)} |")
        lines.append("")
    return "\n".join(lines) + "\n"


def aggregate_markdown(summaries: dict[str, dict]) -> str:
    """Pooled table over many workloads (e.g. the 40 BIRD-Interact databases), one block per model."""
    by_model: dict[str, list[dict]] = defaultdict(list)
    for key, s in summaries.items():
        by_model[key.split(" / ")[-1]].append(s)
    lines = ["# Pooled results", "",
             "Statement-level outcomes pooled over every workload in this report and averaged over K "
             "(invariants on every relation the statement can change).", ""]
    for model, ss in by_model.items():
        evaluated = [s for s in ss if "oracle" in s]
        answers = sum(s["answers"] for s in ss)
        admitted = sum(s["gate"].get("admitted", 0) for s in ss)
        ran = sum(s["oracle"]["succeeded"] for s in evaluated)
        lines += [f"## {model}", "",
                  f"Workloads: {len(ss)} ({len(evaluated)} evaluated); answers {answers}; admitted {admitted}; "
                  f"ran successfully under the oracle {ran}.", "",
                  "| configuration | violating: blocked statically | violating: shadow | violating: executed statically (unsafe) | safe: executed statically | safe: shadow | safe: blocked statically (wrong) | static execute share |",
                  "|---|---|---|---|---|---|---|---|"]
        for a in ("original", "fixed", "all", B.PESSBOUND, B.COMBINED, *B.BASELINES):
            tot: Counter = Counter()
            for s in evaluated:
                for c in s["guard"].get(a, {}).values():
                    tot.update(c)
            if not tot:
                continue
            n = sum(tot.values())
            k = len(THRESHOLDS)
            stat = tot.get("safe:static_execute", 0) + tot.get("violating:static_execute", 0)
            lines.append(f"| {a} | {tot.get('violating:static_block', 0) / k:.1f} | {tot.get('violating:shadow', 0) / k:.1f} | "
                         f"{tot.get('violating:static_execute', 0) / k:.1f} | {tot.get('safe:static_execute', 0) / k:.1f} | "
                         f"{tot.get('safe:shadow', 0) / k:.1f} | {tot.get('safe:static_block', 0) / k:.1f} | {stat / n:.1%} |")
        lines.append("")
    return "\n".join(lines) + "\n"


def main() -> int:
    cfg = yaml.safe_load((ROOT / "config/experiments.yaml").read_text())["llm_workload"]
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--workloads", nargs="*", default=list(DATABASES), choices=list(DATABASES))
    parser.add_argument("--models", nargs="*", default=None,
                        help="evaluate each model separately (raw files llm-<workload>--<model>.jsonl); "
                             "default: the configured model with the historical file names")
    parser.add_argument("--ablations", nargs="*", default=cfg["ablations"])
    parser.add_argument("--analyse-only", action="store_true")
    parser.add_argument("--report", default=None,
                        help="report/summary name (default LLM_WORKLOAD.md and summary.json); e.g. BIRD writes "
                             "results/reports/LLM_BIRD.md and results/extensions/llm/summary-bird.json")
    args = parser.parse_args()
    cfg = {**cfg, "ablations": args.ablations}
    OUT.mkdir(parents=True, exist_ok=True)
    legacy = args.models is None
    models = [cfg.get("model")] if legacy else args.models
    if not args.analyse_only:
        for workload in args.workloads:
            for model in models:
                evaluate(workload, cfg, model, legacy)
    summaries = {(w if legacy else f"{w} / {m}"): s for w in args.workloads for m in models
                 if (s := summarise(w, m, legacy)) is not None}
    if not summaries:
        print("[E9] nothing to report (no generations yet)")
        return 0
    summary_path = OUT / (f"summary-{args.report}.json" if args.report else "summary.json")
    report = REPORT.with_name(f"LLM_{args.report.upper()}.md") if args.report else REPORT
    summary_path.write_text(json.dumps(summaries, indent=1, default=str), encoding="utf-8")
    report.write_text((aggregate_markdown(summaries) if args.report else "") + markdown(summaries), encoding="utf-8")
    print(report.read_text(encoding="utf-8")[:6000])
    unsound = sum(v["incorrect_static_safe"] + v["certified_underestimations"] + v["incorrect_static_violation"]
                  for s in summaries.values() for a, v in s.get("E1_correctness", {}).items()
                  if a != "original" and not a.startswith("baseline-"))
    print("[E9] extended configurations: " + ("NO soundness violation observed" if not unsound
                                               else f"{unsound} SOUNDNESS VIOLATIONS"))
    return 1 if unsound else 0


if __name__ == "__main__":
    raise SystemExit(main())
