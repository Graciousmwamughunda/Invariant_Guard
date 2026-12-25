#!/usr/bin/env python3
"""Run every research experiment in order and write the report.

Steps (each can be skipped): environment check -> E1-E5/E8 bound workloads ->
IG-Bench v3 ablations -> E7 concurrency -> E6 scalability (disk-checked) ->
E8b full-factorial ablation over seeds (leave-one-out, interactions; ~75 min) -> report.  Settings come from config/experiments.yaml.

    python scripts/run_all_experiments.py
    python scripts/run_all_experiments.py --quick          # small sizes, for a smoke run
    python scripts/run_all_experiments.py --skip scalability igbench
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def run(step: str, command: list[str], log: dict) -> int:
    print(f"\n=== {step}: {' '.join(command)}", flush=True)
    started = time.perf_counter()
    code = subprocess.run([sys.executable, *command], cwd=ROOT).returncode
    log[step] = {"exit_code": code, "seconds": round(time.perf_counter() - started, 1)}
    print(f"=== {step}: exit {code} in {log[step]['seconds']}s", flush=True)
    return code


def main() -> int:
    cfg = yaml.safe_load((ROOT / "config/experiments.yaml").read_text())
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--quick", action="store_true")
    parser.add_argument("--skip", nargs="*", default=[],
                        choices=["environment", "correctness", "igbench", "concurrency", "scalability", "factorial", "llm", "report"])
    args = parser.parse_args()
    c, s = cfg["correctness"], cfg["scalability"]
    log: dict = {"started_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "quick": args.quick}
    if "environment" not in args.skip:
        run("environment", ["scripts/check_environment.py"], log)
    if "correctness" not in args.skip:
        sizes = (["--synthetic-rows", "20000", "--synthetic-statements", "80", "--se-statements", "48"]
                 if args.quick else
                 ["--synthetic-rows", str(c["synthetic_rows"]), "--synthetic-statements", str(c["synthetic_statements"]),
                  "--se-statements", str(c["stackexchange_statements"])])
        run("correctness", ["scripts/run_correctness.py", "--se-database", c["stackexchange_database"],
                            "--seed", str(cfg["seed"]), *sizes], log)
    if "igbench" not in args.skip:
        run("igbench", ["scripts/run_igbench_ablations.py", "--ablations",
                        *(["original", "all"] if args.quick else cfg["igbench"]["ablations"])], log)
    if "concurrency" not in args.skip:
        run("concurrency", ["scripts/run_concurrency.py", "--trials", "5" if args.quick else str(cfg["concurrency"]["trials"])], log)
    if "scalability" not in args.skip:
        rows = ["100000"] if args.quick else [str(r) for r in s["rows"]]
        run("scalability", ["scripts/run_scalability.py", "--rows", *rows, "--statements",
                            "40" if args.quick else str(s["statements"])], log)
    if "factorial" not in args.skip:
        run("factorial", ["scripts/run_factorial.py"] + (
            ["--seeds", "1", "2", "--synthetic-statements", "30", "--se-statements", "12",
             "--output-dir", "results/extensions/factorial_quick"] if args.quick else []), log)
    if "llm" not in args.skip:
        # E9 evaluates cached LLM answers only; it never calls the API (that is generate_llm_workload.py).
        run("llm", ["scripts/run_llm_workload.py"] + (["--ablations", "original", "all"] if args.quick else []), log)
    if "report" not in args.skip:
        run("report", ["scripts/build_research_report.py"], log)
    log["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    out = ROOT / "results/reports/run_all_log.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(log, indent=2))
    failed = {k: v for k, v in log.items() if isinstance(v, dict) and v["exit_code"] != 0}
    print("\nsummary:", json.dumps(log, indent=1))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
