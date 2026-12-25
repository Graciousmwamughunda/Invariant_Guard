"""Unit tests (no database) for the research extensions."""

from __future__ import annotations

import hashlib
import itertools
import random
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from invariantguard.extensions.certificates import (
    InconsistentCertificateError,
    Interval,
    StaticDecision,
    interval_decision,
)
from invariantguard.extensions.config import ABLATIONS, ExtensionConfig
from invariantguard.extensions.disjunction_overlap import hunter_worsley_upper, maximum_spanning_tree_weight
from invariantguard.extensions.predicates import And, Compare, InList, Opaque, Or, statement_shape
from invariantguard.extensions.provider import ExtendedCertifiedBoundProvider
from invariantguard.extensions.snapshot import (
    ColumnInfo,
    ExtendedSnapshot,
    FKEdge,
    FrequencySummary,
    Histogram,
)

ROOT = Path(__file__).resolve().parents[2]


# ------------------------------------------------------------------ predicates

def test_alias_and_qualified_columns_are_resolved():
    shape = statement_shape("DELETE FROM public.t AS x WHERE x.a = 1 AND a = 2")
    assert shape.target == "public.t"
    assert isinstance(shape.predicate, And)
    first, second = shape.predicate.children
    assert isinstance(first, Compare) and first.column == "a"
    assert isinstance(second, Compare)  # unqualified column of the only relation


def test_join_sources_make_unqualified_columns_opaque():
    shape = statement_shape("DELETE FROM t USING u WHERE a = 1 AND t.b = 2")
    left, right = shape.predicate.children
    assert isinstance(left, Opaque) and isinstance(right, Compare)


def test_where_inside_string_literal_is_not_a_clause():
    shape = statement_shape("UPDATE t SET note = 'x WHERE id = 1' WHERE k = 5")
    assert isinstance(shape.predicate, Compare) and shape.predicate.column == "k"


def test_between_not_in_and_flip():
    shape = statement_shape("DELETE FROM t WHERE a BETWEEN 1 AND 3 OR 5 < b OR c NOT IN (1, 2)")
    assert isinstance(shape.predicate, Or)
    between, flipped, not_in = shape.predicate.children
    assert isinstance(between, And)
    assert flipped == Compare("b", ">", flipped.literal)
    assert isinstance(not_in, InList) and not_in.negated


def test_subquery_is_opaque():
    shape = statement_shape("DELETE FROM t WHERE id IN (SELECT id FROM u)")
    assert isinstance(shape.predicate, Opaque)


# ------------------------------------------------------------------ R7 math

def test_pairwise_subtraction_counterexample_and_tree_is_sound():
    # Three identical one-row sets.  Subtracting all pairwise overlaps gives 0.
    uppers, lowers = [1, 1, 1], [[0, 1, 1], [1, 0, 1], [1, 1, 0]]
    all_pairs = sum(uppers) - sum(lowers[i][j] for i, j in itertools.combinations(range(3), 2))
    assert all_pairs == 0  # invalid: the union has 1 row
    tree_bound, edges = hunter_worsley_upper(uppers, lowers, rows=10)
    assert tree_bound == 1 and len(edges) == 2


def test_inconsistent_overlap_fails():
    with pytest.raises(InconsistentCertificateError):
        hunter_worsley_upper([2, 3], [[0, 5], [5, 0]], rows=10)


@settings(max_examples=300, deadline=None)
@given(st.integers(1, 6), st.integers(0, 2**31), st.integers(1, 12))
def test_hunter_worsley_is_sound_on_random_set_families(k, seed, universe):
    rng = random.Random(seed)
    sets = [{x for x in range(universe) if rng.random() < rng.random()} for _ in range(k)]
    union = set().union(*sets)
    # Certified bounds: exact sizes inflated by slack; exact intersections deflated by slack.
    uppers = [len(s) + rng.randint(0, 2) for s in sets]
    lowers = [[0] * k for _ in range(k)]
    for i, j in itertools.combinations(range(k), 2):
        value = max(0, len(sets[i] & sets[j]) - rng.randint(0, 1))
        lowers[i][j] = lowers[j][i] = value
    bound, _ = hunter_worsley_upper(uppers, lowers, rows=universe)
    assert bound >= len(union)


def test_maximum_spanning_tree_weight():
    weight, edges = maximum_spanning_tree_weight([[0, 5, 1], [5, 0, 2], [1, 2, 0]])
    assert weight == 7 and len(edges) == 2


# ------------------------------------------------------------------ decisions

def test_interval_decision_rule():
    assert interval_decision(0, 3, 5, upper_certified=True, lower_certified=True) is StaticDecision.CERTIFIED_SAFE
    assert interval_decision(6, 9, 5, upper_certified=True, lower_certified=True) is StaticDecision.CERTIFIED_VIOLATION
    assert interval_decision(6, 9, 5, upper_certified=True, lower_certified=False) is StaticDecision.UNDECIDABLE
    assert interval_decision(2, 9, 5, upper_certified=True, lower_certified=True) is StaticDecision.UNDECIDABLE
    assert interval_decision(0, 3, 5, upper_certified=False, lower_certified=True) is StaticDecision.UNDECIDABLE


def test_interval_rejects_inverted_endpoints():
    with pytest.raises(InconsistentCertificateError):
        Interval(5, 4, 0)


# ------------------------------------------------------------------ provider fail-closed

def _snapshot(**overrides) -> ExtendedSnapshot:
    base = dict(
        table_rows={"public.t": 10, "public.c": 30},
        columns={("public.t", "a"): ColumnInfo("public.t", "a", "int4", False, True, 4),
                 ("public.c", "pid"): ColumnInfo("public.c", "pid", "int4", False, True, 4)},
        frequencies={("public.t", ("a",)): FrequencySummary("public.t", ("a",), ("int",), {1: 6, 2: 4}, True, 0, 6, 6, 0, 2)},
        histograms={("public.t", "a"): Histogram("public.t", "a", (2,), (6, 4))},
        unique_keys={},
        foreign_keys=(FKEdge("fk", "public.t", ("a",), "public.c", ("pid",), "CASCADE", "NO ACTION", False, 3, 3, 30),),
        residuals=(),
        unmodelled={},
        watermarks={"public.t": 1, "public.c": 1},
        snapshot_epoch=1,
        captured_at="test",
    )
    base.update(overrides)
    return ExtendedSnapshot(**base)


def _provider(snapshot, reader, ablation="all"):
    return ExtendedCertifiedBoundProvider(
        snapshot, watermark_reader=reader, config=ExtensionConfig().with_flags(ABLATIONS[ablation])
    )


def test_missing_reader_fails_closed():
    bound = _provider(_snapshot(), None).bound_sql("DELETE FROM t WHERE a = 1")
    assert not bound.certified and bound.fail_kind == "stale"


def test_stale_child_watermark_fails_closed():
    bound = _provider(_snapshot(), lambda t: 1 if t == "public.t" else 2).bound_sql("DELETE FROM t WHERE a = 1")
    assert not bound.certified


def test_unmodelled_trigger_fails_closed():
    snapshot = _snapshot(unmodelled={"public.c": ("user trigger audit",)})
    bound = _provider(snapshot, lambda t: 1).bound_sql("DELETE FROM t WHERE a = 1")
    assert not bound.certified and bound.fail_kind == "unmodelled-trigger-rule-or-policy"


def test_inconsistent_summary_fails_closed():
    # Exact frequency 6 for a=1, but the table is claimed to have only 3 rows.
    snapshot = _snapshot(table_rows={"public.t": 3, "public.c": 30})
    bound = _provider(snapshot, lambda t: 1).bound_sql("DELETE FROM t WHERE a = 1 AND a >= 1")
    assert not bound.certified


def test_exact_interval_and_cascade():
    bound = _provider(_snapshot(), lambda t: 1).bound_sql("DELETE FROM t WHERE a = 1")
    assert bound.certified and bound.lower_certified
    assert dict(bound.per_relation_upper) == {"public.t": 6, "public.c": 18}
    assert bound.lower_value == 6 + 18


def test_unsupported_statement_fails_closed():
    bound = _provider(_snapshot(), lambda t: 1).bound_sql("MERGE INTO t USING c ON true WHEN MATCHED THEN DELETE")
    assert not bound.certified


# ------------------------------------------------------------------ baseline preservation

def test_original_modules_are_preserved_byte_for_byte():
    manifest = ROOT / "src/invariantguard/original/MANIFEST.sha256"
    for line in manifest.read_text().splitlines():
        digest, path = line.split()
        actual = hashlib.sha256((ROOT / "src/invariantguard" / path).read_bytes()).hexdigest()
        assert actual == digest, f"{path} drifted from the frozen baseline"
