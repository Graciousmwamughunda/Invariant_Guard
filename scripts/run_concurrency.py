#!/usr/bin/env python3
"""E7 concurrency: stale certificates must not authorise unsafe actions.

    python scripts/run_concurrency.py --trials 30
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from invariantguard.experiments.research.concurrency import run  # noqa: E402
from invariantguard.experiments.research.harness import environment_info  # noqa: E402
from invariantguard.experiments.research.run import admin_url  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--trials", type=int, default=30)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--out", default=str(ROOT / "results/extensions/e7_concurrency.json"))
    args = parser.parse_args()
    result = run(admin_url(), args.trials, args.seed)
    result["environment"] = environment_info(admin_url())
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(result, indent=2, default=str), encoding="utf-8")
    bad = 0
    for key, row in result["summary"].items():
        print(f"{key:35s} {row}")
        if key.startswith("extended-locked"):
            bad += row["unsafe_commits_authorised_by_static_path"]
    # Only the locked executor claims commit-time safety.  "extended" (decide, then
    # execute in a separate transaction, as VerifiedConnectionProxy does) detects
    # staleness at decision time only; its between-schedule failures are the
    # documented time-of-check/time-of-use window, reported, not hidden.
    print("locked static path authorised", bad, "unsafe commits")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
