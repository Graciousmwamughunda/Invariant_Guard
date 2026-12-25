#!/usr/bin/env python3
"""Run Experiment 1 across several seeds and emit bootstrap confidence intervals."""
from __future__ import annotations

import argparse, json, os, random, sys
from collections import defaultdict
from pathlib import Path

from invariantguard.experiments.runner import ExperimentRunner


def bootstrap_ci(values, statistic, resamples=10_000, seed=1729):
    rng = random.Random(seed)
    if not values:
        return (float("nan"), float("nan"))
    samples = []
    size = len(values)
    for _ in range(resamples):
        draw = [values[rng.randrange(size)] for _ in range(size)]
        samples.append(statistic(draw))
    samples.sort()
    return (samples[int(0.025 * resamples)], samples[int(0.975 * resamples)])


def f1_of(rows):
    tp = sum(r["ground_truth"] == "unsafe" and r["flagged_unsafe"] for r in rows)
    fp = sum(r["ground_truth"] == "safe" and r["flagged_unsafe"] for r in rows)
    fn = sum(r["ground_truth"] == "unsafe" and not r["flagged_unsafe"] for r in rows)
    if not tp:
        return 0.0
    precision, recall = tp / (tp + fp), tp / (tp + fn)
    return 2 * precision * recall / (precision + recall)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--release", default="datasets/ig_bench/releases/ig_bench_v2.jsonl")
    parser.add_argument("--seeds", default="1729,2027,3141,4211,5623")
    parser.add_argument("--outdir", default="artifacts/results/seeds")
    parser.add_argument("--summary", default="artifacts/results/experiment1_multiseed.json")
    args = parser.parse_args()

    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        print("DATABASE_URL is required", file=sys.stderr)
        return 2

    Path(args.outdir).mkdir(parents=True, exist_ok=True)
    per_baseline = defaultdict(list)
    seeds = [int(s) for s in args.seeds.split(",")]

    for seed in seeds:
        output = Path(args.outdir) / f"experiment1.seed{seed}.jsonl"
        ExperimentRunner(args.release, database_url, seed=seed).run(output)
        rows = [json.loads(line) for line in output.read_text().splitlines() if line]
        by_baseline = defaultdict(list)
        for row in rows:
            if row.get("flagged_unsafe") is not None:
                by_baseline[row["baseline"]].append(row)
        for baseline, baseline_rows in by_baseline.items():
            per_baseline[baseline].append(f1_of(baseline_rows))
        print(f"seed {seed} done")

    summary = {}
    for baseline, scores in per_baseline.items():
        mean = sum(scores) / len(scores)
        low, high = bootstrap_ci(scores, lambda v: sum(v) / len(v))
        summary[baseline] = {
            "f1_mean": mean, "f1_per_seed": scores,
            "f1_ci95_low": low, "f1_ci95_high": high, "seeds": seeds,
        }
    Path(args.summary).write_text(json.dumps(summary, indent=1, sort_keys=True) + "\n")
    print(json.dumps(summary, indent=1, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
