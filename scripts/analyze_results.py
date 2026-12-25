from __future__ import annotations

import argparse
from pathlib import Path

from invariantguard.experiments.analysis import (
    build_table_3,
    build_table_4,
    generate_main_outputs,
    read_results,
)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--experiment1", required=True)
    parser.add_argument("--ablations", required=True)
    parser.add_argument("--scalability", required=True)
    parser.add_argument("--output-dir", default="artifacts/results/paper")
    args = parser.parse_args()
    output = Path(args.output_dir)
    generate_main_outputs(args.experiment1, output)
    build_table_3(read_results(args.ablations)).to_csv(output / "table3_ablation.csv", index=False)
    build_table_4(args.scalability).to_csv(output / "table4_scalability.csv", index=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

