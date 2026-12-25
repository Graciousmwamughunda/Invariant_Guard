from pathlib import Path

import invariantguard.experiments.scalability as scalability
from invariantguard.experiments.scalability import ScalePoint, ScalabilityRunner
from invariantguard.ir import IRCompiler
from invariantguard.ir.metadata import TEST_SCHEMA
from invariantguard.models import RawAction
from invariantguard.models import Invariant, OperationType, RelationKind, Scope
from invariantguard.verifier.shadow_executor import ShadowExecutor
from invariantguard.verifier.engine import VerificationEngine
from invariantguard.verifier.shadow_executor import ShadowExecutor
from invariantguard.verifier.static_analyzer import StaticAnalyzer, StatisticsSnapshot


def test_scalability_fixture_escapes_modulo_with_bound_parameters(monkeypatch) -> None:
    calls = []

    class Connection:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, query, params=None):
            calls.append((query, params))

    monkeypatch.setattr(scalability.psycopg, "connect", lambda _url: Connection())
    ScalabilityRunner("postgresql://unused").prepare(1_000_000)

    insert_query, params = calls[2]
    assert "value %% 100" in insert_query
    assert params == (1_000_000,)


def test_scalability_runner_checkpoints_and_resumes(tmp_path: Path, monkeypatch) -> None:
    output = tmp_path / "experiment4_scalability.csv"
    runner = ScalabilityRunner("postgresql://unused", repetitions=2)
    measured: list[ScalePoint] = []

    def fake_measure(point, progress=None, action_progress=None):
        measured.append(point)
        if action_progress is not None:
            action_progress(1, 1, 1)
            action_progress(2, 1, 1)
        if progress is not None:
            progress(1, 1.0)
            progress(2, 2.0)
        return {
            "scale_axis": point.axis,
            "database_rows": point.database_rows,
            "invariant_count": point.invariant_count,
            "sequence_length": point.sequence_length,
            "p50_ms": 1.0,
            "p95_ms": 2.0,
            "p99_ms": 2.0,
            "memory_delta_bytes": 0,
            "cpu_seconds": 0.01,
            "shadow_query_mode": runner.SHADOW_QUERY_MODE,
        }

    monkeypatch.setattr(runner, "measure_query", fake_measure)
    points = [ScalePoint(1, 1, 1), ScalePoint(2, 1, 1)]
    runner.run(points, output, progress=False)
    assert measured == points
    assert output.exists()

    measured.clear()
    runner.run(points, output, progress=False)
    assert measured == []


def test_sequence_progress_reports_static_actions() -> None:
    compiler = IRCompiler(TEST_SCHEMA)
    actions = tuple(
        compiler.compile_one(RawAction("UPDATE users SET name = name", "fixture", str(i)))
        for i in range(3)
    )
    progress: list[tuple[int, int]] = []
    result = VerificationEngine(
        StaticAnalyzer(StatisticsSnapshot()), ShadowExecutor(lambda: None)
    ).verify_sequence(actions, (), progress=lambda done, total: progress.append((done, total)))
    assert result.overall.value == "safe"
    assert progress == [(1, 3), (2, 3), (3, 3)]


def test_scalability_shadow_mode_groups_only_identical_invariants() -> None:
    scope = Scope(frozenset({"public.ig_scale_items"}), frozenset({"value"}), frozenset({OperationType.UPDATE}))
    first = Invariant(
        "a", scope, None, "SELECT TRUE", RelationKind.POINT,
        (("expected", True), ("operator", "eq")), 5
    )
    second = Invariant(
        "b", scope, None, "SELECT TRUE", RelationKind.POINT,
        (("expected", True), ("operator", "eq")), 5
    )
    different = Invariant(
        "c", scope, None, "SELECT FALSE", RelationKind.POINT,
        (("expected", True), ("operator", "eq")), 5
    )
    executor = ShadowExecutor("postgresql://unused", deduplicate_identical_invariants=True)
    groups = executor._evaluation_groups((first, second, different))
    assert [[item.invariant_id for item in group] for group in groups] == [["a", "b"], ["c"]]
