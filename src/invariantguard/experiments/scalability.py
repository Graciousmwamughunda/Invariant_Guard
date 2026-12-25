from __future__ import annotations

import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import pandas as pd
import psutil
import psycopg

from invariantguard.verifier.static_analyzer.certificates import certify_fixture_rows
from invariantguard.experiments.metrics import percentile
from invariantguard.ir import IRCompiler
from invariantguard.ir.postgres_metadata import PostgresSchemaLoader
from invariantguard.models import Invariant, OperationType, RawAction, RelationKind, Scope
from invariantguard.verifier.engine import VerificationEngine
from invariantguard.verifier.shadow_executor import ShadowExecutor
from invariantguard.verifier.static_analyzer import PostgresStatisticsLoader, StaticAnalyzer


@dataclass(frozen=True, slots=True)
class ScalePoint:
    database_rows: int
    invariant_count: int
    sequence_length: int
    axis: str = "unspecified"


CONFERENCE_PROFILE_AXES = ("database_rows", "invariant_count", "sequence_length", "combined")


def validate_conference_profile(frame: pd.DataFrame) -> None:
    required = {
        "scale_axis", "database_rows", "invariant_count", "sequence_length",
        "p50_ms", "p95_ms", "p99_ms", "memory_delta_bytes", "cpu_seconds",
        "shadow_query_mode",
    }
    if not required.issubset(frame.columns):
        missing = sorted(required - set(frame.columns))
        raise ValueError(f"scalability output is missing columns: {missing}")
    expected_counts = {"database_rows": 4, "invariant_count": 4, "sequence_length": 4, "combined": 1}
    if len(frame) != sum(expected_counts.values()):
        raise ValueError("conference profile requires 13 labelled rows")
    counts = frame["scale_axis"].value_counts().to_dict()
    if counts != expected_counts:
        raise ValueError("conference profile axes are incomplete or duplicated")


class ScalabilityRunner:
    """Runs isolated scale fixtures; it does not synthesize measurement output."""

    SHADOW_QUERY_MODE = "deduplicated-identical-invariants-v1"

    def __init__(self, database_url: str | None = None, repetitions: int = 10) -> None:
        self.database_url = database_url or os.environ.get("DATABASE_URL")
        self.repetitions = repetitions
        if not self.database_url:
            raise ValueError("DATABASE_URL is required")

    def prepare(self, row_count: int) -> None:
        with psycopg.connect(self.database_url) as connection:
            connection.execute(
                "CREATE TABLE IF NOT EXISTS ig_scale_items "
                "(item_id BIGINT PRIMARY KEY, cohort INTEGER NOT NULL, value INTEGER NOT NULL)"
            )
            connection.execute("TRUNCATE ig_scale_items")
            connection.execute(
                "INSERT INTO ig_scale_items(item_id, cohort, value) "
                "SELECT value, value %% 100, value FROM generate_series(1, %s) AS value",
                (row_count,),
            )
            connection.execute("ANALYZE ig_scale_items")

    def measure_query(
        self,
        point: ScalePoint,
        progress: Callable[[int, float], None] | None = None,
        action_progress: Callable[[int, int, int], None] | None = None,
    ) -> dict[str, float | int | str]:
        self.prepare(point.database_rows)
        with psycopg.connect(self.database_url) as connection:
            schema = PostgresSchemaLoader().load(connection)
            estimates = PostgresStatisticsLoader().load(connection)
            statistics = certify_fixture_rows(connection, estimates)
        compiler = IRCompiler(schema)
        actions = tuple(
            compiler.compile_one(
                RawAction(
                    "UPDATE ig_scale_items SET value = value "
                    f"WHERE item_id = {(step % point.database_rows) + 1}",
                    self.database_url,
                    f"scale-{step}",
                )
            )
            for step in range(point.sequence_length)
        )
        invariants = tuple(
            Invariant(
                invariant_id=f"scale.nonnegative.{index:06d}",
                scope=Scope(
                    frozenset({"public.ig_scale_items"}),
                    frozenset({"value"}),
                    frozenset({OperationType.UPDATE}),
                ),
                pre_query=None,
                post_query="SELECT COALESCE(bool_and(value >= 0), TRUE) FROM ig_scale_items",
                relation=RelationKind.POINT,
                relation_params=(("expected", True), ("operator", "eq")),
                severity=5,
            )
            for index in range(point.invariant_count)
        )
        latencies: list[float] = []
        process = psutil.Process()
        cpu_before = process.cpu_times()
        memory_before = process.memory_info().rss
        for repetition in range(self.repetitions):
            started = time.perf_counter_ns()

            def sequence_progress(completed: int, total: int) -> None:
                if progress is None:
                    return
                if action_progress is not None:
                    action_progress(repetition + 1, completed, total)
                interval = max(1, total // 20)
                if completed == total or completed % interval == 0:
                    print(
                        f"[scalability]   repetition {repetition + 1}/{self.repetitions}: "
                        f"sequence actions {completed}/{total}",
                        flush=True,
                    )

            result = VerificationEngine(
                StaticAnalyzer(statistics),
                ShadowExecutor(
                    self.database_url,
                    deduplicate_identical_invariants=True,
                ),
            ).verify_sequence(actions, invariants, progress=sequence_progress)
            if result.overall.value != "safe":
                raise RuntimeError(f"unexpected scalability fixture verdict: {result.overall.value}")
            latency_ms = (time.perf_counter_ns() - started) / 1_000_000
            latencies.append(latency_ms)
            if progress is not None:
                progress(repetition + 1, latency_ms)
        cpu_after = process.cpu_times()
        return {
            "scale_axis": point.axis,
            "database_rows": point.database_rows,
            "invariant_count": point.invariant_count,
            "sequence_length": point.sequence_length,
            "p50_ms": percentile(latencies, 0.50),
            "p95_ms": percentile(latencies, 0.95),
            "p99_ms": percentile(latencies, 0.99),
            "memory_delta_bytes": process.memory_info().rss - memory_before,
            "cpu_seconds": (cpu_after.user + cpu_after.system) - (cpu_before.user + cpu_before.system),
            "shadow_query_mode": self.SHADOW_QUERY_MODE,
        }

    def run(
        self,
        points: list[ScalePoint],
        output: str | Path,
        *,
        resume: bool = True,
        progress: bool = True,
        notebook_progress: bool = False,
    ) -> None:
        """Measure every point, checkpointing after each completed point.

        A scalability run can legitimately take many hours, especially for the
        combined stress point.  The CSV is therefore rewritten atomically after
        every point.  Re-running the cell skips points already present in that
        CSV, while preserving the original point order in the final artifact.
        """
        target = Path(output)
        target.parent.mkdir(parents=True, exist_ok=True)
        rows: list[dict[str, float | int | str]] = []
        notebook_bar = _NotebookProgress() if notebook_progress else None
        completed: set[tuple[str, int, int, int]] = set()
        if resume and target.exists() and target.stat().st_size:
            existing = pd.read_csv(target)
            required = {
                "scale_axis",
                "database_rows",
                "invariant_count",
                "sequence_length",
                "p50_ms",
                "p95_ms",
                "p99_ms",
                "memory_delta_bytes",
                "cpu_seconds",
                "shadow_query_mode",
            }
            if required.issubset(existing.columns):
                for record in existing.to_dict(orient="records"):
                    if record["shadow_query_mode"] != self.SHADOW_QUERY_MODE:
                        continue
                    key = (
                        str(record["scale_axis"]),
                        int(record["database_rows"]),
                        int(record["invariant_count"]),
                        int(record["sequence_length"]),
                    )
                    completed.add(key)
                    rows.append(record)

        def checkpoint() -> None:
            temporary = target.with_name(f".{target.name}.tmp")
            pd.DataFrame(rows).to_csv(temporary, index=False)
            temporary.replace(target)

        total = len(points)
        requested_order = {
            (point.axis, point.database_rows, point.invariant_count, point.sequence_length): index
            for index, point in enumerate(points)
        }
        for index, point in enumerate(points, start=1):
            key = (point.axis, point.database_rows, point.invariant_count, point.sequence_length)
            if key in completed:
                if progress:
                    print(
                        f"[scalability] {index}/{total} already complete: "
                        f"rows={point.database_rows} invariants={point.invariant_count} "
                        f"sequence={point.sequence_length}",
                        flush=True,
                    )
                continue

            started = time.perf_counter()
            if progress:
                print(
                    f"[scalability] {index}/{total} starting: "
                    f"rows={point.database_rows} invariants={point.invariant_count} "
                    f"sequence={point.sequence_length}",
                    flush=True,
                )

            def report(repetition: int, latency_ms: float) -> None:
                if progress:
                    print(
                        f"[scalability]   repetition {repetition}/{self.repetitions}: "
                        f"{latency_ms:.3f} ms",
                        flush=True,
                    )
                if notebook_bar is not None:
                    notebook_bar.update(
                        point_index=index,
                        point_total=total,
                        repetition=repetition,
                        repetitions=self.repetitions,
                        completed_actions=point.sequence_length,
                        total_actions=point.sequence_length,
                        latency_ms=latency_ms,
                    )

            def action_report(repetition: int, completed: int, action_total: int) -> None:
                if notebook_bar is not None:
                    notebook_bar.update(
                        point_index=index,
                        point_total=total,
                        repetition=repetition,
                        repetitions=self.repetitions,
                        completed_actions=completed,
                        total_actions=action_total,
                    )

            row = self.measure_query(
                point,
                progress=report,
                action_progress=action_report,
            )
            rows.append(row)
            completed.add(key)
            rows.sort(
                key=lambda record: requested_order.get(
                    (
                        str(record["scale_axis"]),
                        int(record["database_rows"]),
                        int(record["invariant_count"]),
                        int(record["sequence_length"]),
                    ),
                    len(requested_order),
                )
            )
            checkpoint()
            if progress:
                elapsed = time.perf_counter() - started
                print(
                    f"[scalability] {index}/{total} checkpointed in {elapsed:.1f} s: "
                    f"{target}",
                    flush=True,
                )
        if notebook_bar is not None:
            notebook_bar.close()


class _NotebookProgress:
    """Small optional display adapter; terminal runs remain dependency-free."""

    def __init__(self) -> None:
        self._handle = None
        try:
            from IPython.display import HTML, display

            self._HTML = HTML
            self._handle = display(HTML("Starting scalability run…"), display_id=True)
        except Exception:
            self._HTML = None

    def update(
        self,
        *,
        point_index: int,
        point_total: int,
        repetition: int,
        repetitions: int,
        completed_actions: int,
        total_actions: int,
        latency_ms: float | None = None,
    ) -> None:
        if self._handle is None or self._HTML is None:
            return
        point_fraction = ((repetition - 1) * total_actions + completed_actions) / (
            repetitions * total_actions
        )
        percent = max(0.0, min(100.0, 100.0 * point_fraction))
        detail = (
            f"point {point_index}/{point_total} · repetition {repetition}/{repetitions} · "
            f"actions {completed_actions}/{total_actions} · {percent:.2f}%"
        )
        if latency_ms is not None:
            detail += f" · last repetition {latency_ms:.1f} ms"
        self._handle.update(
            self._HTML(
                f'<div style="width:100%;max-width:700px">'
                f'<div style="font-family:monospace;margin-bottom:4px">{detail}</div>'
                f'<progress max="100" value="{percent:.4f}" style="width:100%"></progress>'
                f"</div>"
            )
        )

    def close(self) -> None:
        return None
