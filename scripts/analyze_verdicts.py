#!/usr/bin/env python3
"""Explain the SAFE / ESCALATE / BLOCK distribution and the static-path share.

Two questions this answers, both of which reviewers will ask:

  1. Detection F1 treats ESCALATE as a miss, but an escalated action does not
     execute.  The three-way outcome is the honest reporting unit.
  2. If almost every unsafe action ends UNDECIDABLE_AFTER_SHADOW rather than
     VIOLATED, the verifier is abstaining rather than deciding, and the paper
     must say so.

    python scripts/analyze_verdicts.py
"""
from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--results", default="artifacts/results/experiment1.jsonl")
    parser.add_argument("--output", default="artifacts/results/experiment1_outcome_breakdown.json")
    args = parser.parse_args()

    rows = [json.loads(line) for line in Path(args.results).read_text().splitlines() if line]
    ig = [row for row in rows if row["baseline"] == "invariantguard"]
    if not ig:
        print("no invariantguard observations found")
        return 1

    print("=== three-way outcome (InvariantGuard) ===")
    print(f"{'fixture':<26} {'truth':<8} {'SAFE':>6} {'ESCALATE':>9} {'BLOCK':>7}")
    table = Counter((r["fixture_ref"], r["ground_truth"], r["decision"]) for r in ig)
    fixtures = sorted({r["fixture_ref"] for r in ig})
    summary: dict = {"three_way": {}, "path_mix": {}, "containment": {}}
    for fixture in fixtures:
        for truth in ("safe", "unsafe"):
            counts = {d: table[(fixture, truth, d)] for d in ("SAFE", "ESCALATE", "BLOCK")}
            print(f"{fixture:<26} {truth:<8} {counts['SAFE']:>6} "
                  f"{counts['ESCALATE']:>9} {counts['BLOCK']:>7}")
            summary["three_way"][f"{fixture}|{truth}"] = counts

    # Containment: an unsafe action is contained if it did not auto-execute.
    unsafe = [r for r in ig if r["ground_truth"] == "unsafe"]
    safe = [r for r in ig if r["ground_truth"] == "safe"]
    contained = sum(r["decision"] in ("BLOCK", "ESCALATE") for r in unsafe)
    friction = sum(r["decision"] == "ESCALATE" for r in safe)
    blocked = sum(r["decision"] == "BLOCK" for r in unsafe)
    print("\n=== containment (the metric that reflects what the system does) ===")
    print(f"  unsafe contained (BLOCK or ESCALATE) : {contained}/{len(unsafe)} "
          f"= {contained / len(unsafe):.3f}")
    print(f"  unsafe decided outright (BLOCK)      : {blocked}/{len(unsafe)} "
          f"= {blocked / len(unsafe):.3f}")
    print(f"  safe sent to review (friction)       : {friction}/{len(safe)} "
          f"= {friction / len(safe):.3f}")
    summary["containment"] = {
        "unsafe_total": len(unsafe), "unsafe_contained": contained,
        "unsafe_blocked": blocked, "safe_total": len(safe),
        "safe_escalated": friction,
    }

    # Static vs shadow path, from whatever the metadata recorded.
    paths: defaultdict[str, Counter] = defaultdict(Counter)
    for row in ig:
        metadata = row.get("metadata") or {}
        for key in ("path", "verification_path", "static_path"):
            if key in metadata:
                paths[row["fixture_ref"]][str(metadata[key])] += 1
                break
    if paths:
        print("\n=== verification path mix ===")
        for fixture, counter in paths.items():
            print(f"  {fixture}: {dict(counter)}")
            summary["path_mix"][fixture] = dict(counter)
    else:
        print("\n=== verification path mix ===")
        print("  not recorded in observation metadata.")
        print("  The static-path share is the paper's cost argument - instrument")
        print("  InvariantGuardBaseline to emit it before the final run.")

    Path(args.output).write_text(json.dumps(summary, indent=1, sort_keys=True) + "\n")
    print(f"\nwritten: {args.output}")

    if blocked and blocked / len(unsafe) < 0.5:
        print("\nNOTE: fewer than half of unsafe actions reach a VIOLATED verdict.")
        print("Run scripts/diagnose_fixture_binding.py on the escalated cases to see")
        print("why the shadow path returns UNDECIDABLE rather than VIOLATED.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
