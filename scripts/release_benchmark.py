from __future__ import annotations

import argparse

from invariantguard.benchmark.release import create_release
from invariantguard.benchmark.validate import read_jsonl


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--reviewed-records", required=True)
    parser.add_argument("--output", default="datasets/ig_bench/releases/ig_bench_v1.jsonl")
    args = parser.parse_args()
    digest = create_release(read_jsonl(args.reviewed_records), args.output)
    print(f"released {args.output}; sha256={digest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

