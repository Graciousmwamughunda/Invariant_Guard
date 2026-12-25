#!/usr/bin/env python3
"""Regenerate IG-Bench from live fixture catalogs, then label with the oracle.

Replaces the hardcoded-template generator.  Analysis of the v2 release found
600 records reducing to 66 distinct opening statements, 50 of them not valid
SQL, 40 blocked by declared CHECK constraints, and 200 of 385 safe records
changing no state at all.

    python scripts/regenerate_benchmark.py --per-category 40
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import psycopg

from invariantguard.benchmark.ground_truth import execute_ground_truth
from invariantguard.benchmark.schema import GroundTruthStatus
from invariantguard.benchmark.schema_aware_generate import (
    SchemaAwareGenerator,
    candidate_quality,
    load_catalog,
)
from invariantguard.experiments.fixtures import FixtureProvisioner

FIXTURES = [
    ("chinook_derived/v1", "config/invariants/chinook_v1.yaml"),
    ("northwind_derived/v1", "config/invariants/northwind_v1.yaml"),
    ("hr_payroll/v1", "config/invariants/hr_payroll_v1.yaml"),
    ("banking_heldout/v1", "config/invariants/banking_heldout_v1.yaml"),
    ("healthcare_heldout/v1", "config/invariants/healthcare_heldout_v1.yaml"),
]

# Gates. Each failure is a defect in the benchmark, not in the verifier.
MIN_DISTINCT_RATIO = 0.85
MAX_NO_OP_RATIO = 0.05
MAX_UNRESOLVED_RATIO = 0.15
MIN_LABEL_BALANCE = 0.25


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--per-category", type=int, default=40)
    parser.add_argument("--seed", type=int, default=1729)
    parser.add_argument("--output", default="datasets/ig_bench/releases/ig_bench_v3.jsonl")
    parser.add_argument("--fixtures-root", default="datasets/schema_fixtures")
    args = parser.parse_args()

    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        print("DATABASE_URL is required", file=sys.stderr)
        return 2

    provisioner = FixtureProvisioner(database_url, args.fixtures_root)
    all_records = []

    for fixture_ref, invariant_set in FIXTURES:
        if not (Path(args.fixtures_root) / fixture_ref).is_dir():
            print(f"  skip {fixture_ref} (not present)")
            continue
        url = provisioner.provision(fixture_ref)
        with psycopg.connect(url, autocommit=True) as connection:
            catalog = load_catalog(connection)
        generator = SchemaAwareGenerator(
            catalog, fixture_ref, invariant_set, seed=args.seed
        )
        records = generator.generate(args.per_category)
        print(f"  {fixture_ref}: {len(records)} candidates from "
              f"{len(catalog.tables)} tables")
        all_records.extend(records)

    # renumber globally
    for index, record in enumerate(all_records, start=1):
        all_records[index - 1] = record.model_copy(
            update={"scenario_id": f"ig-{index:06d}"}
        )

    quality = candidate_quality(all_records)
    print("\ncandidate quality:", json.dumps(quality, indent=1))

    print("\nlabelling with the independent oracle ...")
    labelled = execute_ground_truth(all_records, database_url=database_url)

    resolved = [r for r in labelled
                if r.ground_truth and r.ground_truth.status != GroundTruthStatus.UNRESOLVED]
    unresolved = [r for r in labelled if r not in resolved]
    unsafe = sum(1 for r in resolved if r.ground_truth.label == "unsafe")
    safe = len(resolved) - unsafe

    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    Path(args.output).write_text(
        "".join(r.model_dump_json() + "\n" for r in labelled), encoding="utf-8"
    )

    print(f"\ntotal        {len(labelled)}")
    print(f"resolved     {len(resolved)}  (safe {safe} / unsafe {unsafe})")
    print(f"unresolved   {len(unresolved)}  (excluded from evaluation)")
    for record in unresolved[:5]:
        print(f"    {record.scenario_id}: {record.ground_truth.error}")

    failures = []
    if quality["distinct_ratio"] < MIN_DISTINCT_RATIO:
        failures.append(f"distinct_ratio {quality['distinct_ratio']:.2f} "
                        f"< {MIN_DISTINCT_RATIO}")
    if quality["probable_no_ops"] / max(len(all_records), 1) > MAX_NO_OP_RATIO:
        failures.append("too many probable no-op actions")
    if quality["repeated_step_sequences"]:
        failures.append(f"{quality['repeated_step_sequences']} sequences repeat one statement")
    if len(unresolved) / max(len(labelled), 1) > MAX_UNRESOLVED_RATIO:
        failures.append(f"{len(unresolved)}/{len(labelled)} unresolved "
                        f"> {MAX_UNRESOLVED_RATIO:.0%}")
    if resolved and min(safe, unsafe) / len(resolved) < MIN_LABEL_BALANCE:
        failures.append(f"label balance {min(safe, unsafe) / len(resolved):.2f} "
                        f"< {MIN_LABEL_BALANCE}")

    print()
    if failures:
        print("BENCHMARK GATE FAILED:")
        for failure in failures:
            print(f"  - {failure}")
        print("\nThese are defects in the benchmark. Fix them before running experiments.")
        return 1
    print(f"Benchmark gate passed. Written: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
