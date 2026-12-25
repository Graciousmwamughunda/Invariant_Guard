#!/usr/bin/env python3
"""IG-Bench v3 end-to-end (Experiment 1 runner) for each bound-provider ablation.

Results go to results/extensions/igbench/<ablation>.jsonl (+ .metadata.json);
historical outputs under artifacts/ are never touched.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from invariantguard.experiments.runner import ExperimentRunner  # noqa: E402
from invariantguard.extensions.config import ABLATIONS  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--release", default=str(ROOT / "datasets/ig_bench/releases/ig_bench_v3.jsonl"))
    parser.add_argument("--ablations", nargs="*", default=list(ABLATIONS))
    parser.add_argument("--out-dir", default=str(ROOT / "results/extensions/igbench"))
    args = parser.parse_args()
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    timings_path = out / "timings.json"
    # Merge with earlier runs so running a subset of ablations keeps the other timings.
    timings = json.loads(timings_path.read_text()) if timings_path.exists() else {}
    for ablation in args.ablations:
        started = time.perf_counter()
        ExperimentRunner(args.release, os.environ.get("DATABASE_URL"), bound_provider=ablation).run(
            out / f"{ablation}.jsonl")
        timings[ablation] = round(time.perf_counter() - started, 1)
        print(f"{ablation}: {timings[ablation]}s", flush=True)
    timings_path.write_text(json.dumps(timings, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
