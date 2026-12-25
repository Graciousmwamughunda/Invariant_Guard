from __future__ import annotations

import argparse
import os

from invariantguard.experiments.ablation_runner import AblationRunner


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--release", required=True)
    parser.add_argument("--output", default="artifacts/results/experiment3_ablations.jsonl")
    parser.add_argument("--database-url", default=os.environ.get("DATABASE_URL"))
    args = parser.parse_args()
    AblationRunner(args.release, args.database_url).run(args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

