"""Construct verification engines for each ablation configuration.

``build_verification_stack(url, ablation)`` returns an engine wired exactly
like the original experiment runner, but with the chosen bound provider:

* ``original``: the untouched ``CertifiedBoundProvider`` with the runner's
  original (self-comparing) watermark reader — the historical baseline;
* any other ablation name: ``ExtendedCertifiedBoundProvider`` with real
  trigger-based watermarks, ``ExtendedStaticAnalyzer`` and
  ``ExtendedVerificationEngine``.
"""

from __future__ import annotations

import os

import logging
import time
from dataclasses import dataclass
from typing import Any, Callable

import psycopg

from invariantguard.extensions.analyzer import ExtendedStaticAnalyzer, ExtendedVerificationEngine
from invariantguard.extensions.config import ExtensionConfig, resolve_ablation
from invariantguard.extensions.effects import WriteEffects, sound_relevance
from invariantguard.extensions.provider import ExtendedCertifiedBoundProvider
from invariantguard.extensions.snapshot import ExtendedSnapshot, SnapshotBuilder
from invariantguard.extensions.watermarks import install_watermarks, read_watermarks
from invariantguard.ir import IRCompiler
from invariantguard.ir.metadata import canonical_table
from invariantguard.ir.postgres_metadata import PostgresSchemaLoader
from invariantguard.verifier.engine import VerificationEngine
from invariantguard.verifier.relevance import CascadeGraph, relevant_invariants
from invariantguard.verifier.shadow_executor import ShadowExecutor
from invariantguard.verifier.static_analyzer import PostgresStatisticsLoader, StaticAnalyzer
from invariantguard.verifier.static_analyzer.bounds import CertifiedBoundProvider, refresh_sound_snapshot
from invariantguard.verifier.static_analyzer.certificates import certify_fixture_rows

log = logging.getLogger("invariantguard.extensions.factory")


class PinnedWatermarkReader:
    """Reads all watermarks with one query; ``refresh()`` re-reads them.

    Used by experiments so a watermark check costs one round trip per action
    instead of one connection per relation.  ``refresh`` must be called before
    each decision; a stale pin is never used across decisions by the harness.
    """

    def __init__(self, connect: Callable[[], psycopg.Connection]) -> None:
        self.connect = connect
        self._connection: psycopg.Connection | None = None
        self.values: dict[str, int] = {}
        self.refreshes = 0
        self.last_refresh_seconds = 0.0

    def refresh(self) -> None:
        """Re-read every watermark (one query on a kept-open autocommit connection)."""
        started = time.perf_counter()
        for attempt in (1, 2):
            try:
                if self._connection is None or self._connection.closed:
                    self._connection = self.connect()
                self.values = read_watermarks(self._connection)
                break
            except psycopg.OperationalError:
                self.close()
                if attempt == 2:
                    raise
        self.refreshes += 1
        self.last_refresh_seconds = time.perf_counter() - started

    def close(self) -> None:
        if self._connection is not None:
            try:
                self._connection.close()
            finally:
                self._connection = None

    def __call__(self, table: str) -> int | None:
        return self.values.get(canonical_table(table))


@dataclass(slots=True)
class VerificationStack:
    ablation: str
    engine: VerificationEngine
    compiler: IRCompiler
    provider: Any
    snapshot: Any
    reader: Any
    snapshot_seconds: float
    url: str


def unbounded_relevance(cascade: CascadeGraph):
    """Relevance filter whose cascade closure has no depth cap.

    The original filter stops after 8 cascade levels, so an invariant on a
    deeper descendant would never be selected or checked (fail-open).
    """

    class _Unbounded(CascadeGraph):
        def closure(self, tables, depth_cap: int = 8):  # type: ignore[override]
            return CascadeGraph.closure(self, tables, depth_cap=10_000)

    graph = _Unbounded(cascade.edges)
    return lambda action, invariants: relevant_invariants(action, invariants, graph)


def build_extended_snapshot(
    url: str, config: ExtensionConfig, *, install: bool = True, epoch: int = 1,
    extra_joint_pairs=(),
) -> ExtendedSnapshot:
    with psycopg.connect(url, autocommit=True) as connection:
        if install:
            install_watermarks(connection)
        return SnapshotBuilder(config.summaries).build(
            connection, snapshot_epoch=epoch, extra_joint_pairs=extra_joint_pairs
        )


def build_verification_stack(
    url: str,
    ablation: str = "all",
    *,
    config: ExtensionConfig | None = None,
    snapshot: ExtendedSnapshot | None = None,
    install: bool = True,
    shadow_timeout_ms: int = 5000,
) -> VerificationStack:
    flags = resolve_ablation(ablation)
    base_config = config or ExtensionConfig.load()
    with psycopg.connect(url, autocommit=True) as connection:
        schema = PostgresSchemaLoader().load(connection)
        statistics = certify_fixture_rows(connection, PostgresStatisticsLoader().load(connection))
        cascade = CascadeGraph.from_connection(connection)
        effects = WriteEffects.from_connection(connection)
    compiler = IRCompiler(schema)
    # the original wiring keeps the original shadow executor; extended stacks also enforce
    # affected-rows limits in the trial run (see ShadowExecutor.check_affected_rows)
    shadow = ShadowExecutor(url, statement_timeout_ms=shadow_timeout_ms, check_affected_rows=flags is not None)
    started = time.perf_counter()
    if flags is None:
        with psycopg.connect(url, autocommit=True) as connection:
            sound = refresh_sound_snapshot(connection)
        seconds = time.perf_counter() - started
        # Exactly the original runner's wiring, including its watermark reader.
        provider = CertifiedBoundProvider(
            sound, watermark_reader=lambda table, _s=sound: _s.write_watermarks.get(table)
        )
        engine = VerificationEngine(
            StaticAnalyzer(statistics, bound_provider=provider, schema=schema, cascade=cascade),
            shadow,
            relevance_filter=lambda a, i, _c=cascade: relevant_invariants(a, i, _c),
        )
        return VerificationStack(ablation, engine, compiler, provider, sound, None, seconds, url)
    snap = snapshot or build_extended_snapshot(url, base_config, install=install)
    seconds = time.perf_counter() - started
    reader = PinnedWatermarkReader(lambda: psycopg.connect(url, autocommit=True))
    reader.refresh()
    provider = ExtendedCertifiedBoundProvider(
        snap, watermark_reader=reader, config=base_config.with_flags(flags)
    )
    analyzer = ExtendedStaticAnalyzer(statistics, bound_provider=provider, schema=schema, cascade=cascade,
                                      effects=effects)
    # Relevance follows ON DELETE and ON UPDATE actions in every schema, without a depth cap, and
    # treats every invariant as relevant when a trigger/rule is reachable (gap G12 of the original).
    # IG_ESCALATE_UNCOVERED=1 selects the strict policy "a write no invariant covers escalates"
    engine = ExtendedVerificationEngine(
        analyzer, shadow, relevance_filter=sound_relevance(effects),
        escalate_uncovered=os.environ.get("IG_ESCALATE_UNCOVERED") == "1")
    return VerificationStack(ablation, engine, compiler, provider, snap, reader, seconds, url)
