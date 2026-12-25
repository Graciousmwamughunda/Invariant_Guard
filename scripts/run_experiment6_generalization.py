from __future__ import annotations

import argparse
import json
from pathlib import Path

from invariantguard.experiments.generalization import (
    GeneralizationCase,
    write_generalization_report,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="Summarize executed held-out Experiment 6 cases.")
    parser.add_argument("--cases", required=True, help="JSON array of held-out case objects")
    parser.add_argument("--observations", required=True, help="JSONL produced by the held-out run")
    parser.add_argument("--development-fixture", required=True)
    parser.add_argument("--development-framework", required=True)
    parser.add_argument("--output", default="artifacts/results/experiment6_generalization.json")
    args = parser.parse_args()
    cases = [GeneralizationCase(**item) for item in json.loads(Path(args.cases).read_text())]
    observations = [
        json.loads(line)
        for line in Path(args.observations).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    report = write_generalization_report(
        cases,
        observations,
        args.output,
        args.development_fixture,
        args.development_framework,
    )
    print({"experiment6": args.output, "case_count": report["case_count"]})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
