#!/usr/bin/env python3
"""Experiment 8 - concurrency, with real contention."""
from __future__ import annotations

import argparse, functools, json, os, sys
from dataclasses import asdict
from pathlib import Path

from invariantguard.experiments.concurrency import ConcurrencyRunner
from invariantguard.experiments.concurrency_load import run_case, setup


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="artifacts/results/experiment8_concurrency.jsonl")
    parser.add_argument("--repetitions", type=int, default=20)
    parser.add_argument("--clients", default="1,2,4,8,16")
    args = parser.parse_args()

    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        print("DATABASE_URL is required", file=sys.stderr)
        return 2

    setup(database_url)
    runner = ConcurrencyRunner(functools.partial(run_case, database_url=database_url))
    clients = [int(value) for value in args.clients.split(",")]
    observations = runner.run(clients, repetitions=args.repetitions)

    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    Path(args.output).write_text(
        "".join(json.dumps(asdict(item), sort_keys=True) + "\n" for item in observations)
    )
    for item in observations:
        print(f"{item.mode:<20} clients={item.clients:<3} "
              f"durable_violations={item.durable_violations:<3} "
              f"serialization_failures={item.serialization_failures:<3} "
              f"retries={item.retry_count:<3} p50={item.latency_ms:.1f}ms")

    separate = sum(i.durable_violations for i in observations if i.mode == "separate-txn")
    if separate == 0:
        print("\nWARNING: separate-txn produced no durable violations. Contention is "
              "too weak to distinguish the modes - raise --repetitions or --clients.",
              file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
