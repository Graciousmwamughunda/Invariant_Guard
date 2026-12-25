from __future__ import annotations

import argparse
from pathlib import Path

from invariantguard.benchmark.generate import CandidateGenerator
from invariantguard.benchmark.validate import summarize, write_summary


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--per-category", type=int, default=20)
    parser.add_argument("--seed", type=int, default=1729)
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("datasets/ig_bench/candidates/ig_bench_candidates.jsonl"),
    )
    args = parser.parse_args()
    records = CandidateGenerator(seed=args.seed).generate(args.per_category)
    digest = CandidateGenerator(seed=args.seed).write_jsonl(records, args.output)
    write_summary(records, args.output.with_suffix(".summary.json"))
    print(f"wrote {len(records)} unlabeled candidates to {args.output}")
    print(f"sha256={digest}")
    print(summarize(records))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

