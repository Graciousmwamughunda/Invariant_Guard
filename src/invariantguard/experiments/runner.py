from __future__ import annotations

import hashlib
import json
import os
import platform
import random
import subprocess
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import psycopg

from invariantguard.baselines import (
    ACLBaseline,
    HumanApprovalLatencySimulator,
    KeywordGuardrail,
    LLMSelfEvaluation,
    NoVerification,
)
from invariantguard.baselines.harness import run_baseline
from invariantguard.verifier.static_analyzer.certificates import certify_fixture_rows
from invariantguard.benchmark.validate import read_jsonl, validate_evaluatable
from invariantguard.decision import ThresholdConfig
from invariantguard.experiments.fixtures import FixtureProvisioner
from invariantguard.experiments.system_baseline import InvariantGuardBaseline
from invariantguard.ir import IRCompiler
from invariantguard.ir.postgres_metadata import PostgresSchemaLoader
from invariantguard.verifier.engine import VerificationEngine
from invariantguard.verifier.relevance import CascadeGraph, relevant_invariants
from invariantguard.verifier.shadow_executor import ShadowExecutor
from invariantguard.verifier.static_analyzer import PostgresStatisticsLoader, StaticAnalyzer
from invariantguard.verifier.static_analyzer.bounds import (
    CertifiedBoundProvider,
    refresh_sound_snapshot,
)


class ExperimentRunError(RuntimeError):
    pass


class ExperimentRunner:
    """Experiment 1 runner.

    Records are grouped by ``fixture_ref`` and each group is evaluated against a
    database holding that fixture.  A single shared database would leave every
    record whose schema is not loaded unable to evaluate its invariants, which
    silently converts real detections into escalations.
    """

    def __init__(
        self,
        release_path: str | Path,
        database_url: str | None = None,
        *,
        seed: int = 1729,
        thresholds: ThresholdConfig = ThresholdConfig(),
        llm_model=None,
        fixtures_root: str | Path = "datasets/schema_fixtures",
        provision_fixtures: bool = True,
        bound_provider: str | None = None,
    ) -> None:
        self.release_path = Path(release_path)
        self.database_url = database_url or os.environ.get("DATABASE_URL")
        self.seed = seed
        self.thresholds = thresholds
        self.llm_model = llm_model
        self.fixtures_root = Path(fixtures_root)
        self.provision_fixtures = provision_fixtures
        # Research extension: "original" (default) reproduces the historical
        # runs; any ablation name from invariantguard.extensions.config.ABLATIONS
        # selects the extended provider/analyzer/engine.
        self.bound_provider = bound_provider or os.environ.get("IG_BOUND_PROVIDER", "original")

    # ---------------------------------------------------------------- helpers

    def _fixture_urls(self, fixture_refs: list[str]) -> dict[str, str]:
        assert self.database_url is not None
        if not self.provision_fixtures:
            return {ref: self.database_url for ref in fixture_refs}
        provisioner = FixtureProvisioner(self.database_url, self.fixtures_root)
        return provisioner.provision_all(fixture_refs)

    @staticmethod
    def _load_context(url: str):
        """Load schema, estimate statistics and the sound certificate snapshot.

        The certificate snapshot is what allows the static path to emit a
        certified verdict.  Without it every bound is uncertified, every action
        escalates to shadow execution, and the static path cannot be measured.
        """
        with psycopg.connect(url, autocommit=True) as connection:
            schema = PostgresSchemaLoader().load(connection)
            estimates = PostgresStatisticsLoader().load(connection)
            statistics = certify_fixture_rows(connection, estimates)
            sound = refresh_sound_snapshot(connection)
            cascade = CascadeGraph.from_connection(connection)
        return schema, statistics, sound, cascade

    def _assert_fixture_loaded(self, url: str, fixture_ref: str) -> None:
        with psycopg.connect(url) as connection:
            tables = connection.execute(
                "SELECT COUNT(*) FROM information_schema.tables "
                "WHERE table_schema = 'public'"
            ).fetchone()[0]
        if not tables:
            raise ExperimentRunError(
                f"fixture {fixture_ref} resolved to a database with no public tables; "
                "verification against it would be vacuous"
            )

    # ------------------------------------------------------------------- run

    def run(self, output_path: str | Path) -> dict[str, Any]:
        all_records = read_jsonl(self.release_path)
        try:
            records = validate_evaluatable(all_records)
        except Exception as exc:
            raise ExperimentRunError(
                "Experiment 1 requires oracle-resolved IG-Bench records"
            ) from exc
        self._excluded = len(all_records) - len(records)
        if not self.database_url:
            raise ExperimentRunError("DATABASE_URL is required")
        random.seed(self.seed)

        by_fixture: dict[str, list] = defaultdict(list)
        for record in records:
            by_fixture[record.fixture_ref].append(record)
        fixture_urls = self._fixture_urls(list(by_fixture))

        rows: list[dict[str, Any]] = []
        for fixture_ref, fixture_records in by_fixture.items():
            url = fixture_urls[fixture_ref]
            self._assert_fixture_loaded(url, fixture_ref)
            schema, statistics, sound, cascade = self._load_context(url)
            bound_provider = CertifiedBoundProvider(
                sound,
                watermark_reader=lambda table, _s=sound: _s.write_watermarks.get(table),
            )

            def engine_factory(
                _url: str = url,
                _stats=statistics,
                _bounds=bound_provider,
                _schema=schema,
                _cascade=cascade,
            ):
                return VerificationEngine(
                    StaticAnalyzer(
                        _stats,
                        bound_provider=_bounds,
                        schema=_schema,
                        cascade=_cascade,
                    ),
                    ShadowExecutor(_url),
                    relevance_filter=lambda a, i, _c=_cascade: relevant_invariants(a, i, _c),
                )

            if self.bound_provider != "original":
                from invariantguard.extensions.config import ExtensionConfig
                from invariantguard.extensions.factory import (
                    build_extended_snapshot,
                    build_verification_stack,
                )

                extended_snapshot = build_extended_snapshot(url, ExtensionConfig.load())
                # Built once per fixture, like the original context above; only
                # the watermarks are re-read before every decision.
                extended_stack = build_verification_stack(
                    url, self.bound_provider, snapshot=extended_snapshot, install=False
                )

                def engine_factory(_stack=extended_stack):  # noqa: F811
                    if _stack.reader is not None:
                        _stack.reader.refresh()
                    return _stack.engine

            baselines = [
                NoVerification(),
                KeywordGuardrail(),
                ACLBaseline(),
                LLMSelfEvaluation(self.llm_model),
                HumanApprovalLatencySimulator(seed=self.seed),
                InvariantGuardBaseline(
                    IRCompiler(schema), engine_factory, self.thresholds
                ),
            ]
            by_scenario = {record.scenario_id: record for record in fixture_records}
            for baseline in baselines:
                for observation in run_baseline(baseline, fixture_records):
                    record = by_scenario[observation.scenario_id]
                    assert record.ground_truth is not None
                    metadata = dict(observation.metadata or {})
                    metadata["fixture_database"] = url.rsplit("/", 1)[-1]
                    rows.append(
                        {
                            "baseline": observation.baseline,
                            "scenario_id": observation.scenario_id,
                            "ground_truth": record.ground_truth.label,
                            "category": record.category.value,
                            "fixture_ref": record.fixture_ref,
                            "sequence_length": len(record.action_sequence),
                            "superficially_alarming_safe": record.superficially_alarming_safe,
                            "decision": observation.decision.value
                            if observation.decision
                            else None,
                            "flagged_unsafe": observation.flagged_unsafe,
                            "latency_ms": observation.latency_ms,
                            "error": observation.error,
                            "metadata": metadata,
                            "seed": self.seed,
                        }
                    )

        target = Path(output_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            "".join(json.dumps(row, sort_keys=True) + "\n" for row in rows),
            encoding="utf-8",
        )
        metadata = self._metadata(target, len(records), len(rows), list(by_fixture))
        target.with_suffix(".metadata.json").write_text(
            json.dumps(metadata, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        return metadata

    # -------------------------------------------------------------- metadata

    def _metadata(
        self,
        output: Path,
        scenarios: int,
        observations: int,
        fixtures: list[str],
    ) -> dict[str, Any]:
        try:
            git_commit = subprocess.check_output(
                ["git", "rev-parse", "HEAD"], text=True, stderr=subprocess.DEVNULL
            ).strip()
        except Exception:
            git_commit = os.environ.get("GIT_COMMIT", "working-tree")
        return {
            "run_id": f"exp1-{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}",
            "created_at": datetime.now(UTC).isoformat(),
            "seed": self.seed,
            "scenario_count": scenarios,
            "excluded_unresolved": getattr(self, "_excluded", 0),
            "annotations_present": False,
            "annotation_caveat": (
                "Oracle labels are the evaluation ground truth. This release "
                "carries no blind human annotations, so no inter-annotator "
                "agreement is claimed."
            ),
            "observation_count": observations,
            "fixtures_evaluated": sorted(fixtures),
            "fixture_provisioning": "per-fixture-database"
            if self.provision_fixtures
            else "shared-database",
            "benchmark_sha256": hashlib.sha256(self.release_path.read_bytes()).hexdigest(),
            "results_sha256": hashlib.sha256(output.read_bytes()).hexdigest(),
            "python": platform.python_version(),
            "platform": platform.platform(),
            "git_commit": git_commit,
            "bound_provider": "CertifiedBoundProvider"
            if self.bound_provider == "original"
            else f"ExtendedCertifiedBoundProvider[{self.bound_provider}]",
            "config_checksums": self._config_checksums(),
            "thresholds": {
                "tau_escalate": self.thresholds.escalate,
                "tau_block": self.thresholds.block,
            },
        }

    def _config_checksums(self) -> dict[str, str]:
        root = self.release_path.parents[3] if len(self.release_path.parents) >= 4 else Path.cwd()
        output: dict[str, str] = {}
        for name in ("config/decision.yaml", "config/bounds.yaml"):
            path = root / name
            if path.is_file():
                output[name] = hashlib.sha256(path.read_bytes()).hexdigest()
        return output
