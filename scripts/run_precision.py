#!/usr/bin/env python3
"""E2 precision / E3 coverage / E4 latency / E8 ablation tables and figures from raw rows.

Reads results/extensions/raw/*.jsonl (produced by run_correctness.py); runs it first if absent.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from invariantguard.experiments.research.analysis import markdown_table  # noqa: E402
from invariantguard.experiments.research.run import RAW, summarize  # noqa: E402


def main() -> int:
    if not any(RAW.glob("*.jsonl")):
        subprocess.run([sys.executable, str(ROOT / "scripts/run_correctness.py")], check=False)
    summary = summarize()
    for name, workload in summary["workloads"].items():
        print(f"\n## {name} ({workload['source']})\n")
        print(markdown_table(workload["E8_ablation"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
