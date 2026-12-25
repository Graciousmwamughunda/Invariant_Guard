from __future__ import annotations

import argparse
import json
from pathlib import Path

from invariantguard.experiments.reproducibility import write_manifest


def main() -> int:
    parser = argparse.ArgumentParser(description="Create the executed Experiment 8 manifest.")
    parser.add_argument("--root", default=".")
    parser.add_argument("--benchmark", required=True)
    parser.add_argument("--results", nargs="+", required=True)
    parser.add_argument("--configs", nargs="*", default=[])
    parser.add_argument("--seed", type=int, default=None)
    parser.add_argument("--thresholds-json", default=None)
    parser.add_argument("--output", default="artifacts/results/experiment8_reproducibility.json")
    args = parser.parse_args()
    thresholds = json.loads(Path(args.thresholds_json).read_text()) if args.thresholds_json else {}
    manifest = write_manifest(
        args.output,
        project_root=args.root,
        benchmark_path=args.benchmark,
        result_paths=args.results,
        config_paths=args.configs,
        seed=args.seed,
        thresholds=thresholds,
    )
    print({"experiment8": args.output, "files": len(manifest["files_sha256"])})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
