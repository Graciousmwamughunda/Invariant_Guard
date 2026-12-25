#!/usr/bin/env python3
"""E1 correctness (+ raw data for E2/E3/E4/E5/E8) on every available workload.

    python scripts/run_correctness.py                    # synthetic 100k + Stack Exchange (if imported)
    python scripts/run_correctness.py --synthetic-rows 20000 --synthetic-statements 100 --se-statements 64

Raw rows: results/extensions/raw/<workload>.jsonl; summary: results/extensions/summary.json.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from invariantguard.experiments.research.run import bound_workloads, summarize  # noqa: E402
from invariantguard.extensions.config import ABLATIONS  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--synthetic-rows", type=int, default=100_000)
    parser.add_argument("--synthetic-statements", type=int, default=400)
    parser.add_argument("--se-statements", type=int, default=320)
    parser.add_argument("--se-database", default="ig_se_dba")
    parser.add_argument("--seed", type=int, default=20261205)
    parser.add_argument("--ablations", nargs="*", default=list(ABLATIONS))
    args = parser.parse_args()
    bound_workloads(synthetic_rows=args.synthetic_rows, synthetic_count=args.synthetic_statements,
                    se_count=args.se_statements, se_database=args.se_database, seed=args.seed,
                    ablations=args.ablations)
    summary = summarize()
    failures = 0
    for name, workload in summary["workloads"].items():
        print(f"\nE1 correctness — {name} ({workload['source']})")
        for ablation, e1 in workload["E1_correctness"].items():
            print(f"  {ablation:15s} certified={e1['certified_bounds']:5d} under={e1['certified_underestimations']:4d} "
                  f"rel-under={e1['per_relation_underestimations']:4d} lower-over={e1['lower_bound_overestimations']:3d} "
                  f"wrong-safe={e1['incorrect_static_safe']:4d} wrong-violation={e1['incorrect_static_violation']:3d}")
            if ablation != "original":
                failures += (e1["certified_underestimations"] + e1["per_relation_underestimations"]
                             + e1["lower_bound_overestimations"] + e1["incorrect_static_safe"]
                             + e1["incorrect_static_violation"])
    print("\nextended configurations: " + ("NO soundness violation observed" if not failures
                                           else f"{failures} SOUNDNESS VIOLATIONS — see summary.json"))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
