"""Extension A (R6): conjunction bounds with joint certificates.

Original rule (kept when ``flags.r6_joint`` is off)::

    U(p1 AND ... AND pk) = min_i U(pi)          (any child outside grammar -> |T|)

Extended rule::

    U(AND) = min( min_i U(pi), J_U )
    L(AND) = max over covers G of  sum_{g in G} L(g) - (|G| - 1) |T|      (Frechet)

``J_U`` is the minimum of the joint certificates that apply:

* **contradiction**: two equalities on one column with different keys, an
  empty fused integer range, a key outside an IN list, ``IS NULL`` together
  with a comparison on the same column -> ``J_U = 0``;
* **fused range**: all integer range atoms on one column are intersected and
  bounded by the exact-count histogram (tighter than bounding each atom);
* **composite unique key**: equality (or IN) atoms with non-null literals on
  every column of a non-partial, non-deferrable unique index -> product of
  list sizes (1 for plain equalities);
* **exact joint frequency**: a snapshot summary over ``(a, b)`` gives exact
  counts for listed key pairs and a residual bound for unlisted ones;
* **joint maximum frequency**: when literals are not exactly comparable, every
  key pair has at most ``max_nonnull(a, b)`` rows.

Optimizer statistics never enter any of these rules.
"""

from __future__ import annotations

import math
from itertools import product
from typing import Any

from invariantguard.extensions.certificates import Interval
from invariantguard.extensions.interval_certificates import (
    NOMATCH,
    UNSUPPORTED,
    BoundContext,
    PredicateBounder,
    exact_key,
    integer_range,
)
from invariantguard.extensions.predicates import (
    And,
    Compare,
    InList,
    NullTest,
    Or,
    Pred,
    flatten_and,
)

MAX_JOINT_COMBINATIONS = 64


# ----------------------------------------------------------------- implication


def _value_set(ctx: BoundContext, atom: Pred) -> frozenset[Any] | None:
    """Exact key set an atom restricts its column to, or None."""
    if isinstance(atom, Compare) and atom.op == "=":
        key = exact_key(ctx.info(atom.column), atom.literal)
        if key is UNSUPPORTED:
            return None
        return frozenset() if key is NOMATCH else frozenset({key})
    if isinstance(atom, InList) and not atom.negated:
        keys = [exact_key(ctx.info(atom.column), lit) for lit in atom.literals if not lit.is_null]
        if any(k is UNSUPPORTED for k in keys):
            return None
        return frozenset(k for k in keys if k is not NOMATCH)
    return None


def _int_range(ctx: BoundContext, atom: Pred) -> tuple[float, float] | None:
    if isinstance(atom, Compare) and atom.op in ("=", "<", "<=", ">", ">="):
        info = ctx.info(atom.column)
        if info is None or info.key_kind != "int":
            return None
        return integer_range(atom.op, atom.literal)  # type: ignore[return-value]
    return None


def _requires_nonnull(atom: Pred) -> str | None:
    if isinstance(atom, Compare) and not atom.literal.is_null:
        return atom.column
    if isinstance(atom, InList):
        return atom.column
    if isinstance(atom, NullTest) and not atom.is_null:
        return atom.column
    return None


def implies(ctx: BoundContext, p: Pred, q: Pred) -> bool:
    """Sound but incomplete syntactic implication ``p => q`` (TRUE rows)."""
    if p == q:
        return True
    if isinstance(q, And):
        return all(implies(ctx, p, item) for item in q.children)
    if isinstance(p, Or):
        return all(implies(ctx, item, q) for item in p.children)
    if isinstance(p, And):
        if any(implies(ctx, item, q) for item in p.children):
            return True
    if isinstance(q, Or):
        return any(implies(ctx, p, item) for item in q.children)
    column_p = getattr(p, "column", None)
    column_q = getattr(q, "column", None)
    if column_p is None or column_p != column_q:
        return False
    if isinstance(q, NullTest) and not q.is_null:
        return _requires_nonnull(p) == column_p
    set_p = _value_set(ctx, p)
    set_q = _value_set(ctx, q)
    if set_p is not None and set_q is not None:
        return set_p <= set_q
    range_p = _int_range(ctx, p)
    range_q = _int_range(ctx, q)
    if range_p is not None and range_q is not None:
        if range_p[0] > range_p[1]:
            return True  # p is unsatisfiable
        return range_q[0] <= range_p[0] and range_p[1] <= range_q[1]
    if set_p is not None and range_q is not None:
        return all(isinstance(k, int) and range_q[0] <= k <= range_q[1] for k in set_p)
    return False


# ----------------------------------------------------------------- conjunction


def _frechet(lowers: list[int], rows: int) -> int:
    if not lowers:
        return rows
    return max(0, sum(lowers) - (len(lowers) - 1) * rows)


class _ColumnGroup:
    __slots__ = ("column", "atoms", "values", "values_exact", "range", "null_state", "eq_any")

    def __init__(self, column: str) -> None:
        self.column = column
        self.atoms: list[Pred] = []
        self.values: frozenset[Any] | None = None  # intersection of value sets
        self.values_exact = True  # every atom is represented by ``values``
        self.range: tuple[float, float] = (-math.inf, math.inf)
        self.null_state: bool | None = None  # True: IS NULL, False: non-null required
        self.eq_any = False


def _groups(ctx: BoundContext, conjuncts: tuple[Pred, ...]) -> tuple[dict[str, _ColumnGroup], list[int]]:
    groups: dict[str, _ColumnGroup] = {}
    others: list[int] = []
    for index, atom in enumerate(conjuncts):
        column = getattr(atom, "column", None)
        if column is None or ctx.info(column) is None or (isinstance(atom, InList) and atom.negated):
            others.append(index)
            continue
        if isinstance(atom, Compare) and atom.op == "<>":
            others.append(index)
            continue
        group = groups.setdefault(column, _ColumnGroup(column))
        group.atoms.append(atom)
        if isinstance(atom, NullTest):
            state = atom.is_null
            if group.null_state is not None and group.null_state != state:
                group.null_state = "contradiction"  # type: ignore[assignment]
            elif group.null_state is None:
                group.null_state = state
            group.values_exact = False if state is False else group.values_exact
            continue
        if group.null_state is True:
            group.null_state = "contradiction"  # type: ignore[assignment]
        elif group.null_state is None:
            group.null_state = False
        if isinstance(atom, Compare) and atom.op == "=" and not atom.literal.is_null:
            group.eq_any = True
        values = _value_set(ctx, atom)
        if values is not None:
            group.values = values if group.values is None else group.values & values
        else:
            group.values_exact = False
        rng = _int_range(ctx, atom)
        if rng is not None:
            group.range = (max(group.range[0], rng[0]), min(group.range[1], rng[1]))
            if not (isinstance(atom, Compare) and atom.op == "="):
                group.values_exact = False
    return groups, others


def joint_certificates(
    ctx: BoundContext, conjuncts: tuple[Pred, ...], children: list[Interval]
) -> tuple[int, int, list[str]]:
    """Return ``(J_U, J_L, methods)`` for a flattened conjunction."""
    rows = ctx.rows
    methods: list[str] = []
    upper = rows
    groups, others = _groups(ctx, conjuncts)
    nonnull_of = {}

    # ---- contradictions
    for group in groups.values():
        if group.null_state == "contradiction":
            return 0, 0, ["contradiction:null-test"]
        if group.values is not None and not group.values:
            return 0, 0, ["contradiction:disjoint-values"]
        if group.range[0] > group.range[1]:
            return 0, 0, ["contradiction:empty-integer-range"]
        if group.values is not None and group.range != (-math.inf, math.inf):
            if all(isinstance(k, int) for k in group.values) and not any(
                group.range[0] <= k <= group.range[1] for k in group.values
            ):
                return 0, 0, ["contradiction:values-outside-range"]

    # ---- per-column fused groups (upper and lower of each column group)
    group_bounds: dict[str, tuple[int, int, bool]] = {}  # column -> (lo, hi, lower_valid_for_group)
    for column, group in groups.items():
        lo, hi, valid = 0, rows, True
        summary = ctx.freq(column)
        if group.null_state is True:
            if summary is not None:
                lo = hi = summary.null_rows
            else:
                valid = False
        elif group.values is not None and summary is not None:
            keys = group.values
            if group.range != (-math.inf, math.inf):
                keys = frozenset(k for k in keys if isinstance(k, int) and group.range[0] <= k <= group.range[1])
            hi = min(rows, sum(summary.upper(k) for k in keys))
            lo = sum(summary.lower(k) for k in keys) if group.values_exact else 0
            methods.append(f"fused-values:{column}")
        elif group.range != (-math.inf, math.inf):
            histogram = ctx.snapshot.histograms.get((ctx.table, column))
            only_ranges = all(_int_range(ctx, a) is not None for a in group.atoms)
            if histogram is not None:
                hist_lo, hist_hi = histogram.interval(*group.range)
                hi = hist_hi
                lo = hist_lo if only_ranges else 0
                methods.append(f"fused-range:{column}")
        else:
            valid = False
        if summary is not None and group.null_state is False:
            hi = min(hi, rows - summary.null_rows)
        nonnull_of[column] = hi
        group_bounds[column] = (lo, hi, valid)
        upper = min(upper, hi)

    # ---- composite unique keys
    for key in ctx.snapshot.keys(ctx.table):
        if len(key.columns) < 2:
            continue
        sizes: list[int] = []
        for column in key.columns:
            group = groups.get(column)
            if group is None:
                break
            if group.values is not None:
                sizes.append(len(group.values))
            elif group.eq_any:
                sizes.append(1)
            else:
                break
        else:
            bound = math.prod(sizes)
            if bound < upper:
                methods.append(f"composite-unique:{key.name}")
            upper = min(upper, bound)

    # ---- joint frequency summaries and the cover-based lower bound
    lower = _frechet([c.lo for c in children], rows)
    singleton_groups = [group_bounds[c][0] if group_bounds[c][2] else 0 for c in group_bounds]
    other_lowers = [children[i].lo for i in others]
    lower = max(lower, _frechet(singleton_groups + other_lowers, rows))
    for (table, columns), summary in ctx.snapshot.frequencies.items():
        if table != ctx.table or len(columns) != 2:
            continue
        a, b = columns
        ga, gb = groups.get(a), groups.get(b)
        if ga is None or gb is None:
            continue
        if ga.values is not None and gb.values is not None and len(ga.values) * len(gb.values) <= MAX_JOINT_COMBINATIONS:
            pairs = list(product(sorted(ga.values, key=repr), sorted(gb.values, key=repr)))
            joint_hi = sum(summary.upper(pair) for pair in pairs)
            joint_lo = sum(summary.lower(pair) for pair in pairs) if ga.values_exact and gb.values_exact else 0
            if joint_hi < upper:
                methods.append(f"exact-joint-frequency:{a},{b}")
            upper = min(upper, joint_hi)
            rest = [group_bounds[c][0] if group_bounds[c][2] else 0 for c in group_bounds if c not in (a, b)]
            cover_lower = _frechet([joint_lo] + rest + other_lowers, rows)
            if cover_lower > lower:
                methods.append(f"joint-lower:{a},{b}")
            lower = max(lower, cover_lower)
        elif ga.eq_any and gb.eq_any:
            if summary.max_nonnull < upper:
                methods.append(f"joint-max-frequency:{a},{b}")
            upper = min(upper, summary.max_nonnull)
    return upper, lower, methods


def conjunction(bounder: PredicateBounder, pred: And) -> Interval:
    ctx = bounder.ctx
    rows = ctx.rows
    conjuncts = flatten_and(pred)
    children = [bounder.interval(child) for child in conjuncts]
    null_hi = min(rows, sum(child.null_hi for child in children))
    lower = _frechet([child.lo for child in children], rows)
    methods = ["predicate-and"]
    # Containment: if one conjunct implies all others, AND = that conjunct.
    for index, conjunct in enumerate(conjuncts):
        if children[index].lo > lower and all(
            implies(ctx, conjunct, other) for j, other in enumerate(conjuncts) if j != index
        ):
            lower = children[index].lo
            methods.append("containment-lower")
    exact = all(child.lo_exact_source for child in children)
    if not ctx.flags.r6_joint:
        if any(not child.in_grammar for child in children):
            return Interval(min(lower, rows), rows, null_hi, ("predicate-and:outside-grammar",), exact, False)
        upper = min(child.hi for child in children)
        return Interval(lower, upper, null_hi, tuple(methods), exact)
    upper = min(child.hi for child in children)
    joint_hi, joint_lo, joint_methods = joint_certificates(ctx, conjuncts, children)
    upper = min(upper, joint_hi)
    lower = max(lower, joint_lo)
    return Interval(lower, upper, null_hi, tuple(methods + joint_methods), exact)


def conjunction_of(bounder: PredicateBounder, left: Pred, right: Pred) -> Interval:
    """Interval of ``left AND right`` (used by R7 for pairwise intersections)."""
    return conjunction(bounder, And((left, right)))


__all__ = ["conjunction", "conjunction_of", "implies", "joint_certificates", "Or"]
