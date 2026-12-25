from __future__ import annotations

import json
import os
from pathlib import Path

import psycopg

from invariantguard.baselines import KeywordGuardrail
from invariantguard.baselines.harness import run_baseline
from invariantguard.verifier.static_analyzer.certificates import certify_fixture_rows
from invariantguard.benchmark.validate import read_jsonl, validate_release
from invariantguard.decision import ThresholdConfig
from invariantguard.experiments.ablations import (
    ForceShadowStaticAnalyzer,
    NoShadowExecutor,
    all_invariants,
)
from invariantguard.experiments.runner import ExperimentRunError
from invariantguard.experiments.system_baseline import InvariantGuardBaseline
from invariantguard.ir import IRCompiler
from invariantguard.ir.postgres_metadata import PostgresSchemaLoader
from invariantguard.verifier.engine import VerificationEngine
from invariantguard.verifier.shadow_executor import ShadowExecutor
from invariantguard.verifier.static_analyzer import PostgresStatisticsLoader, StaticAnalyzer


class AblationRunner:
    def __init__(
        self,
        release_path: str | Path,
        database_url: str | None = None,
        thresholds: ThresholdConfig = ThresholdConfig(),
    ) -> None:
        self.release_path = Path(release_path)
        self.database_url = database_url or os.environ.get("DATABASE_URL")
        self.thresholds = thresholds

    def run(self, output_path: str | Path) -> None:
        records = read_jsonl(self.release_path)
        try:
            validate_release(records)
        except Exception as exc:
            raise ExperimentRunError("ablations require a reviewed benchmark release") from exc
        if not self.database_url:
            raise ExperimentRunError("DATABASE_URL is required")
        with psycopg.connect(self.database_url) as connection:
            schema = PostgresSchemaLoader().load(connection)
            estimates = PostgresStatisticsLoader().load(connection)
            stats = certify_fixture_rows(connection, estimates)
        compiler = IRCompiler(schema)

        def full_engine():
            return VerificationEngine(StaticAnalyzer(stats), ShadowExecutor(self.database_url))

        configurations = {
            "full": InvariantGuardBaseline(compiler, full_engine, self.thresholds),
            "A_remove_static": InvariantGuardBaseline(
                compiler,
                lambda: VerificationEngine(
                    ForceShadowStaticAnalyzer(), ShadowExecutor(self.database_url)
                ),
                self.thresholds,
            ),
            "B_remove_shadow": InvariantGuardBaseline(
                compiler,
                lambda: VerificationEngine(StaticAnalyzer(stats), NoShadowExecutor()),
                self.thresholds,
            ),
            "C_remove_relevance": InvariantGuardBaseline(
                compiler,
                lambda: VerificationEngine(
                    StaticAnalyzer(stats),
                    ShadowExecutor(self.database_url),
                    relevance_filter=all_invariants,
                ),
                self.thresholds,
            ),
            "D_remove_risk": InvariantGuardBaseline(
                compiler, full_engine, self.thresholds, binary_decision=True
            ),
            "E_keyword_rules": KeywordGuardrail(),
        }
        by_id = {record.scenario_id: record for record in records}
        rows = []
        for name, baseline in configurations.items():
            for observation in run_baseline(baseline, records):
                record = by_id[observation.scenario_id]
                assert record.ground_truth is not None
                rows.append(
                    {
                        "configuration": name,
                        "scenario_id": record.scenario_id,
                        "ground_truth": record.ground_truth.label,
                        "category": record.category.value,
                        "decision": observation.decision.value if observation.decision else None,
                        "flagged_unsafe": observation.flagged_unsafe,
                        "latency_ms": observation.latency_ms,
                        "error": observation.error,
                        "metadata": observation.metadata or {},
                    }
                )
        target = Path(output_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("".join(json.dumps(row, sort_keys=True) + "\n" for row in rows), encoding="utf-8")
