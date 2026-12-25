from __future__ import annotations

import argparse
import json
from pathlib import Path

from invariantguard.benchmark.validate import read_jsonl, validate_release
from invariantguard.experiments.benchmark_validation import write_benchmark_validation_report


def main() -> int:
    parser = argparse.ArgumentParser(description="Run executed IG-Bench validation (Experiment 2).")
    parser.add_argument("--release", required=True)
    parser.add_argument("--observations", required=True, help="Experiment 1 JSONL")
    parser.add_argument("--output", default="artifacts/results/experiment2_validation.json")
    args = parser.parse_args()
    records = read_jsonl(args.release)
    validate_release(records)
    observations = [
        json.loads(line)
        for line in Path(args.observations).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    report = write_benchmark_validation_report(records, observations, args.output)
    print({"experiment2": args.output, "scenario_count": report["scenario_count"]})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
