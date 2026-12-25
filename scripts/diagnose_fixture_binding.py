#!/usr/bin/env python3
"""Explain, per scenario, why InvariantGuard reached its verdict.

Run this BEFORE re-running any experiment.  It prints the invariants selected,
the verification path taken, each invariant's verdict, the risk score and the
final decision, so a wrong answer can be attributed to relevance selection,
invariant coverage, the bound provider, or the decision thresholds.

    python scripts/diagnose_fixture_binding.py --fixture hr_payroll/v1 --limit 10

With --shared it reproduces the defective behaviour (all fixtures evaluated
against one database) so the two can be compared side by side.
"""

from __future__ import annotations

import argparse
import os
import sys
from collections import Counter

import psycopg

from invariantguard.benchmark.validate import read_jsonl
from invariantguard.decision import ThresholdConfig, decide
from invariantguard.decision.risk import RiskScorer
from invariantguard.experiments.fixtures import FixtureProvisioner
from invariantguard.invariants import load_invariants
from invariantguard.ir import IRCompiler
from invariantguard.ir.postgres_metadata import PostgresSchemaLoader
from invariantguard.models import OverallVerdict, RawAction, VerificationResult
from invariantguard.verifier.engine import VerificationEngine
from invariantguard.verifier.relevance import CascadeGraph, relevant_invariants
from invariantguard.verifier.shadow_executor import ShadowExecutor
from invariantguard.verifier.static_analyzer import PostgresStatisticsLoader, StaticAnalyzer
from invariantguard.verifier.static_analyzer.certificates import certify_fixture_rows


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--release", default="datasets/ig_bench/releases/ig_bench_v3.jsonl")
    parser.add_argument("--fixture", default=None, help="only trace this fixture_ref")
    parser.add_argument("--label", default="unsafe", choices=["unsafe", "safe", "all"])
    parser.add_argument("--limit", type=int, default=10)
    parser.add_argument("--fixtures-root", default="datasets/schema_fixtures")
    parser.add_argument(
        "--shared",
        action="store_true",
        help="evaluate every fixture against DATABASE_URL (reproduces the defect)",
    )
    args = parser.parse_args()

    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        print("DATABASE_URL is required", file=sys.stderr)
        return 2

    records = read_jsonl(args.release)
    if args.fixture:
        records = [r for r in records if r.fixture_ref == args.fixture]
    if args.label != "all":
        records = [r for r in records if r.ground_truth and r.ground_truth.label == args.label]
    records = records[: args.limit]
    if not records:
        print("no records matched", file=sys.stderr)
        return 1

    fixture_refs = sorted({r.fixture_ref for r in records})
    if args.shared:
        urls = {ref: database_url for ref in fixture_refs}
        print(f"MODE: shared database (defective)  ->  {database_url.rsplit('/', 1)[-1]}\n")
    else:
        urls = FixtureProvisioner(database_url, args.fixtures_root).provision_all(fixture_refs)
        print("MODE: per-fixture databases\n")

    verdicts: Counter[str] = Counter()
    decisions: Counter[str] = Counter()

    for ref in fixture_refs:
        url = urls[ref]
        with psycopg.connect(url) as connection:
            schema = PostgresSchemaLoader().load(connection)
            estimates = PostgresStatisticsLoader().load(connection)
            statistics = certify_fixture_rows(connection, estimates)
            cascade = CascadeGraph.from_connection(connection)
            tables = [
                row[0]
                for row in connection.execute(
                    "SELECT table_name FROM information_schema.tables "
                    "WHERE table_schema='public' ORDER BY table_name"
                ).fetchall()
            ]
        print(f"=== {ref}  db={url.rsplit('/', 1)[-1]}")
        print(f"    public tables: {', '.join(tables) or '(none)'}\n")

        compiler = IRCompiler(schema)
        for record in [r for r in records if r.fixture_ref == ref]:
            invariants = load_invariants(record.invariant_set_ref)
            raw = RawAction("; ".join(record.action_sequence), "diagnostic", record.scenario_id)
            print(f"--- {record.scenario_id}  [{record.category.value}] "
                  f"oracle={record.ground_truth.label}")
            for statement in record.action_sequence:
                print(f"    SQL: {statement}")
            try:
                actions = compiler.compile(raw)
            except Exception as exc:
                print(f"    COMPILE FAILED: {type(exc).__name__}: {exc}\n")
                continue

            engine = VerificationEngine(
                StaticAnalyzer(statistics), ShadowExecutor(url),
                relevance_filter=lambda a, i: relevant_invariants(a, i, cascade),
            )
            sequence = engine.verify_sequence(actions, invariants)
            evidence = tuple(
                item for result in sequence.per_action for item in result.per_invariant
            )
            if not evidence:
                print("    NO INVARIANT EVIDENCE (relevance selected nothing)")
            for item in evidence:
                verdicts[item.verdict.name] += 1
                print(f"    {item.invariant_id:<38} {item.verdict.name:<26} "
                      f"path={item.path:<8} {item.explanation or ''}")

            verification = VerificationResult(
                evidence, sequence.overall, sequence.witness_action_index or 0
            )
            risk = RiskScorer().score(verification, invariants)
            result = decide(verification, risk, record.scenario_id, ThresholdConfig())
            decisions[result.decision.value] += 1
            flagged = sequence.overall is OverallVerdict.UNSAFE
            print(f"    overall={sequence.overall.name}  risk={risk.score:.1f}  "
                  f"decision={result.decision.value}  flagged_unsafe={flagged}\n")

    print("=== verdict histogram ===")
    for name, count in verdicts.most_common():
        print(f"  {name:<28} {count}")
    print("=== decision histogram ===")
    for name, count in decisions.most_common():
        print(f"  {name:<28} {count}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
