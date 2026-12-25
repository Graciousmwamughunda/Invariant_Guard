from __future__ import annotations

import argparse

from invariantguard.benchmark.validate import read_jsonl, validate_independent_reviews


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate auditable independent M4 reviews.")
    parser.add_argument("--records", required=True)
    args = parser.parse_args()
    records = read_jsonl(args.records)
    validate_independent_reviews(records)
    print({"independent_reviews": True, "scenario_count": len(records)})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
