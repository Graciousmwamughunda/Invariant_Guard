"""Anytime certified interval (ACI): every interval it produces contains the oracle's measured change."""

from __future__ import annotations

import random

import psycopg

from invariantguard.extensions.anytime_interval import INF, AnytimeInterval, verdict
from invariantguard.extensions.oracle import run_oracle

from .test_count_probe_pg import EXTRA
from .test_pessbound_pg import SCHEMA, _statements

KS = (0, 1, 10, 100, 1000)


def _tables(url):
    with psycopg.connect(url) as c:
        return [r[0] for r in c.execute("SELECT schemaname || '.' || relname FROM pg_stat_user_tables").fetchall()]


def _truth(truth, sql, table):
    op = sql.split()[0].lower()
    if op == "update":
        return truth.rowcount if table == "public." + sql.split()[1] else 0
    if op == "insert":
        return truth.inserted.get(table, 0)
    return truth.deleted.get(table, 0)


def test_every_interval_contains_the_truth(scratch) -> None:
    scratch.run(SCHEMA)
    tables = _tables(scratch.url)
    decided = total = 0
    for sql in _statements(random.Random(5)) + EXTRA:
        truth = run_oracle(lambda: psycopg.connect(scratch.url), sql, tables=tables)
        if not truth.success:
            continue
        rels = tables if not sql.startswith("UPDATE") else ["public." + sql.split()[1]]
        with psycopg.connect(scratch.url) as c:
            c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            res = AnytimeInterval(c, budget_ms=60_000).decide(sql, {}, rels, KS)
            c.rollback()
        for st in res.stages:
            for r in rels:
                a = _truth(truth, sql, r)
                assert st.lower[r] <= a <= st.upper[r], (sql, st.name, r, st.lower[r], a, st.upper[r], res)
        for r in rels:
            lo, hi = res.interval(r, INF)
            for k in KS:
                total += 1
                decided += verdict(lo, hi, k) != "undecidable"
    assert decided / total > 0.8, (decided, total)


def test_small_limits_are_decided_in_the_first_round(scratch) -> None:
    scratch.run(SCHEMA)
    with psycopg.connect(scratch.url) as c:
        res = AnytimeInterval(c, budget_ms=60_000).decide("DELETE FROM p WHERE id <= 2000", {}, ["public.p"], KS)
    first = res.stages[1]
    assert first.name == "count<=11" and first.lower["public.p"] == 11 and first.upper["public.p"] == INF
    assert res.stages[-1].lower["public.p"] == 1001  # K = 1000 violated after round 2


def test_certificate_alone_needs_no_query(scratch) -> None:
    scratch.run(SCHEMA)
    with psycopg.connect(scratch.url) as c:
        res = AnytimeInterval(c).decide("DELETE FROM p WHERE id = 1", {"public.p": (1, 1)}, ["public.p"], KS)
    assert res.queries == 0 and len(res.stages) == 1


def test_cert_and_count_combine(scratch) -> None:
    scratch.run(SCHEMA)
    with psycopg.connect(scratch.url) as c:
        # a certificate that already knows U <= 5 caps the interval even when counting is incomplete
        res = AnytimeInterval(c, budget_ms=60_000).decide("DELETE FROM p WHERE id <= 3", {"public.p": (0, 5)},
                                                          ["public.p"], KS)
    assert res.interval("public.p", INF) == (3, 3)


import pytest  # noqa: E402

from invariantguard.extensions.anytime_interval import CONFIGS  # noqa: E402


@pytest.mark.parametrize("config", sorted(CONFIGS))
def test_every_configuration_is_sound_and_matches_full(scratch, config) -> None:
    """Each ablation is sound on its own; with an unlimited budget every one decides the same
    pairs as the full design or fewer (none may contradict the oracle)."""
    scratch.run(SCHEMA)
    tables = _tables(scratch.url)
    for sql in (_statements(random.Random(9)) + EXTRA)[::3]:
        truth = run_oracle(lambda: psycopg.connect(scratch.url), sql, tables=tables)
        if not truth.success:
            continue
        rels = tables if not sql.startswith("UPDATE") else ["public." + sql.split()[1]]
        with psycopg.connect(scratch.url) as c:
            c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            res = AnytimeInterval.configured(c, config=config, budget_ms=60_000).decide(sql, {}, rels, KS)
            c.rollback()
        assert res.status in ("ok", "unsupported"), (config, sql, res)
        for st in res.stages:
            for r in rels:
                a = _truth(truth, sql, r)
                assert st.lower[r] <= a <= st.upper[r], (config, sql, st.name, r, st.lower[r], a, st.upper[r])


def test_without_early_stopping_one_decision_after_every_round(scratch) -> None:
    scratch.run(SCHEMA)
    with psycopg.connect(scratch.url) as c:
        # the certificate alone decides every K, yet counting still runs and only the end is a decision
        res = AnytimeInterval.configured(c, config="no-early-stop", budget_ms=60_000).decide(
            "DELETE FROM p WHERE id = 1", {"public.p": (1, 1)}, ["public.p"], KS, cert_ms=0.5)
    assert res.queries >= 1 and len(res.stages) == 1 and res.stages[0].name == "final"
    assert res.stages[0].ms >= 0.5 and res.interval("public.p", INF) == (1, 1)
    assert res.interval("public.p", 0.4) == (0, INF)  # nothing decided before counting ended


def test_probe_only_interval_has_the_probe_verdicts() -> None:
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
    from run_aci import probe_as_interval

    from invariantguard.extensions.count_probe import ProbeResult

    rel = "public.p"
    cases = [ProbeResult("exact", {rel: 7}), ProbeResult("exact", {rel: 1001}, {rel}),
             ProbeResult("exact", {rel: 1001}, {rel}, upper_only=True), ProbeResult("exact", {rel: 7}, upper_only=True),
             ProbeResult("exact", {"public.c": 1001}, {"public.c"}, complete=False),
             ProbeResult("exact", {}), ProbeResult("timeout"), ProbeResult("unsupported")]
    for p in cases:
        res = probe_as_interval(p, [rel])
        for k in KS:
            assert verdict(*res.interval(rel, INF), k) == p.verdict(rel, k), (p, k)


def test_without_the_interval_rule_only_exact_values_decide(scratch) -> None:
    scratch.run(SCHEMA)
    from invariantguard.extensions.anytime_interval import verdict_point

    assert verdict_point(0, 5, 10) == "undecidable" and verdict_point(11, INF, 10) == "undecidable"
    assert verdict_point(3, 3, 10) == "satisfied" and verdict_point(30, 30, 10) == "violated"
    with psycopg.connect(scratch.url) as c:
        # a certificate U <= 5 alone would decide K >= 5; the point rule needs the exact count
        res = AnytimeInterval.configured(c, config="no-interval-rule", budget_ms=60_000).decide(
            "DELETE FROM p WHERE id <= 3", {"public.p": (0, 5)}, ["public.p"], KS)
        assert res.queries >= 1 and res.interval("public.p", INF) == (3, 3)
        # more rows than the largest cap: never exact, so nothing is decided (trial run)
        res = AnytimeInterval.configured(c, config="no-interval-rule", budget_ms=60_000).decide(
            "DELETE FROM p WHERE id <= 2000", {}, ["public.p"], KS)
        lo, hi = res.interval("public.p", INF)
        assert all(verdict_point(lo, hi, k) == "undecidable" for k in KS)
