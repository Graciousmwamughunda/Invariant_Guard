from __future__ import annotations

import argparse
import json
import os
import sys

import psycopg

from invariantguard.decision.controller import ThresholdConfig
from invariantguard.extraction.adapters import GenericAdapter
from invariantguard.ir import IRCompiler
from invariantguard.ir.postgres_metadata import PostgresSchemaLoader
from invariantguard.invariants import load_invariants
from invariantguard.models import RawAction
from invariantguard.verifier.engine import VerificationEngine
from invariantguard.verifier.shadow_executor import ShadowExecutor
from invariantguard.verifier.static_analyzer import PostgresStatisticsLoader, StaticAnalyzer


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="invariantguard")
    sub = parser.add_subparsers(dest="command", required=True)
    compile_cmd = sub.add_parser("compile")
    compile_cmd.add_argument("--sql", required=True)
    compile_cmd.add_argument("--trace-id", default="cli")
    compile_cmd.add_argument("--connection-target", default="fixture")
    decide_cmd = sub.add_parser("decide")
    decide_cmd.add_argument("--sql", required=True)
    decide_cmd.add_argument("--invariants", required=True)
    decide_cmd.add_argument("--database-url", default=os.environ.get("DATABASE_URL"))
    decide_cmd.add_argument("--trace-id", default="cli")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.command == "compile":
        from invariantguard.ir.metadata import TEST_SCHEMA

        actions = IRCompiler(TEST_SCHEMA).compile(
            RawAction(args.sql, args.connection_target, args.trace_id)
        )
        print(
            json.dumps(
                [
                    {
                        "op_type": item.op_type.value,
                        "target_table": item.target_table,
                        "write_columns": sorted(item.write_columns),
                        "predicate_class": item.predicate_class.value,
                        "read_tables": sorted(item.read_tables),
                        "normalized_sql": item.normalized_sql,
                    }
                    for item in actions
                ],
                indent=2,
            )
        )
        return 0
    if not args.database_url:
        print("--database-url or DATABASE_URL is required for decide", file=sys.stderr)
        return 2
    with psycopg.connect(args.database_url) as connection:
        schema = PostgresSchemaLoader().load(connection)
        stats = PostgresStatisticsLoader().load(connection)
    raw = RawAction(args.sql, args.database_url, args.trace_id)
    engine = VerificationEngine(
        StaticAnalyzer(stats), ShadowExecutor(args.database_url)
    )
    actions = IRCompiler(schema).compile(raw)
    invariants = load_invariants(args.invariants)
    sequence = engine.verify_sequence(actions, invariants)
    print(json.dumps({"overall": sequence.overall.value, "actions": len(actions)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
