"""Extension D: interval certificates ``L <= A <= U`` for single-table predicates.

``PredicateBounder.interval(pred)`` returns an :class:`Interval` for the number
of target rows on which ``pred`` evaluates to TRUE.  Atom rules are in this
module; conjunction (R6) and disjunction (R7) are delegated to
``joint_predicate`` and ``disjunction_overlap``.

Two notions are tracked separately:

* the **upper** side, which may authorise a static ``SATISFIED`` verdict;
* the **lower** side, which is always computed (R7 needs intersection lower
  bounds) but is only *exposed* for decisions when ``flags.interval`` is set.

Every rule below is proved in ``docs/extension_soundness_theorems.md``.
The sentinel ``NOMATCH`` denotes a literal that provably equals no stored value
(e.g. ``int_col = 2.5``).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from invariantguard.extensions.certificates import Interval
from invariantguard.extensions.config import ExtensionFlags
from invariantguard.extensions.predicates import (
    And,
    Compare,
    InList,
    Literal,
    Not,
    NullTest,
    Opaque,
    Or,
    Pred,
    TrueConst,
)
from invariantguard.extensions.snapshot import ColumnInfo, ExtendedSnapshot, FrequencySummary


class _NoMatch:
    def __repr__(self) -> str:  # pragma: no cover - diagnostic
        return "NOMATCH"


NOMATCH = _NoMatch()
UNSUPPORTED = object()


def exact_key(info: ColumnInfo | None, literal: Literal) -> Any:
    """Map a literal to the key PostgreSQL equality would compare, or UNSUPPORTED.

    Only cases where Python equality provably coincides with PostgreSQL
    equality are supported: integer columns with integer/decimal literals,
    deterministic-collation text columns with string literals, boolean columns
    with boolean literals.
    """
    if info is None or literal.is_null:
        return UNSUPPORTED
    kind = info.key_kind
    if kind == "int":
        if literal.kind == "int":
            return int(literal.value)
        if literal.kind == "decimal":
            value: Decimal = literal.value
            if not value.is_finite():
                return UNSUPPORTED
            return int(value) if value == value.to_integral_value() else NOMATCH
        return UNSUPPORTED
    if kind == "str" and literal.kind == "str":
        return literal.value
    if kind == "bool" and literal.kind == "bool":
        return bool(literal.value)
    return UNSUPPORTED


def integer_range(op: str, literal: Literal) -> tuple[float | int, float | int] | None:
    """Closed integer interval of column values satisfying ``col op literal``."""
    if literal.kind == "int":
        value: Decimal | int = int(literal.value)
    elif literal.kind == "decimal" and literal.value.is_finite():
        value = literal.value
    else:
        return None
    floor = math.floor(value)
    ceil = math.ceil(value)
    if op == "<":
        return (-math.inf, ceil - 1)
    if op == "<=":
        return (-math.inf, floor)
    if op == ">":
        return (floor + 1, math.inf)
    if op == ">=":
        return (ceil, math.inf)
    if op == "=":
        return (int(value), int(value)) if floor == ceil else (1, 0)  # empty when non-integral
    return None


@dataclass(slots=True)
class BoundContext:
    snapshot: ExtendedSnapshot
    table: str
    flags: ExtensionFlags
    rows: int
    max_disjuncts: int = 16

    def info(self, column: str) -> ColumnInfo | None:
        return self.snapshot.column(self.table, column)

    def freq(self, *columns: str) -> FrequencySummary | None:
        return self.snapshot.freq(self.table, columns)

    def nonnull(self, column: str) -> int:
        summary = self.freq(column)
        if summary is None:
            return self.rows
        return self.rows - summary.null_rows

    def null_rows(self, column: str) -> int:
        summary = self.freq(column)
        return summary.null_rows if summary is not None else self.rows

    def unique(self, column: str) -> bool:
        return self.snapshot.is_unique_column(self.table, column)


def _opaque(ctx: BoundContext, why: str) -> Interval:
    return Interval(0, ctx.rows, ctx.rows, (f"opaque:{why}",), False, False)


def loose(ctx: BoundContext, lower: int, null_hi: int, why: str, exact_source: bool = False) -> Interval:
    """Outside the active grammar: upper side is ``|T|``; lower side is kept."""
    return Interval(min(lower, ctx.rows), ctx.rows, min(null_hi, ctx.rows), (f"loose:{why}",), exact_source, False)


class PredicateBounder:
    """Compute an interval for every predicate node (the function is total).

    A node outside the grammar enabled by the flags yields an interval with
    ``in_grammar=False`` and upper side ``|T|``, reproducing the original
    grammar's fall-back while keeping any valid lower bound.
    """

    def __init__(self, ctx: BoundContext) -> None:
        self.ctx = ctx

    # ------------------------------------------------------------------ entry
    def interval(self, pred: Pred) -> Interval:
        ctx = self.ctx
        if isinstance(pred, TrueConst):
            return Interval(ctx.rows, ctx.rows, 0, ("exact-table-row-count",), True)
        if isinstance(pred, Opaque):
            return _opaque(ctx, pred.reason)
        if isinstance(pred, Compare):
            return self.compare(pred)
        if isinstance(pred, InList):
            return self.in_list(pred)
        if isinstance(pred, NullTest):
            return self.null_test(pred)
        if isinstance(pred, Not):
            return self.negation(pred)
        if isinstance(pred, And):
            from invariantguard.extensions.joint_predicate import conjunction

            return conjunction(self, pred)
        if isinstance(pred, Or):
            from invariantguard.extensions.disjunction_overlap import disjunction

            return disjunction(self, pred)
        return _opaque(ctx, type(pred).__name__)

    interval_or_opaque = interval

    # ------------------------------------------------------------------ atoms
    def compare(self, atom: Compare) -> Interval:
        ctx = self.ctx
        info = ctx.info(atom.column)
        if info is None:
            return _opaque(ctx, f"unknown column {atom.column}")
        if atom.literal.is_null:
            # ``col op NULL`` is NULL on every row: matches nothing.
            return Interval(0, 0, ctx.rows, ("null-literal-comparison",), True)
        null_hi = ctx.null_rows(atom.column)
        if atom.op == "=":
            return self._equality(atom, info, null_hi)
        if atom.op == "<>":
            eq = self._equality(Compare(atom.column, "=", atom.literal), info, null_hi, force_exact=True)
            nonnull = ctx.nonnull(atom.column)
            lower = max(0, nonnull - eq.hi) if eq.in_grammar else 0
            if not ctx.flags.exact_atoms:
                return loose(ctx, lower, null_hi, "not-equal")
            if not eq.in_grammar:
                return Interval(0, nonnull, null_hi, ("nonnull-count",))
            return Interval(
                lower, max(lower, nonnull - eq.lo), null_hi,
                ("complement-of-exact-equality",), eq.lo_exact_source,
            )
        # Range comparison.
        return self._range(atom.column, info, integer_range(atom.op, atom.literal), null_hi)

    def _range(
        self, column: str, info: ColumnInfo, bounds: tuple[float | int, float | int] | None, null_hi: int
    ) -> Interval:
        ctx = self.ctx
        lower, upper, methods = 0, None, []
        histogram = ctx.snapshot.histograms.get((ctx.table, column))
        if info.key_kind == "int" and bounds is not None and bounds[0] > bounds[1]:
            return Interval(0, 0, null_hi, ("empty-integer-range",), True)
        if info.key_kind == "int" and bounds is not None and histogram is not None:
            lower, hist_upper = histogram.interval(*bounds)
            upper = hist_upper
            methods.append("exact-count-histogram")
        if not ctx.flags.exact_atoms:
            # Original grammar: ranges are not certified.  Lower bounds stay
            # available internally for R7.
            return loose(ctx, lower, null_hi, "range", upper is not None)
        nonnull = ctx.nonnull(column)
        if upper is None:
            return Interval(0, nonnull, null_hi, ("nonnull-count",))
        return Interval(lower, min(upper, nonnull), null_hi, tuple(methods), True)

    def _equality(
        self, atom: Compare, info: ColumnInfo, null_hi: int, *, force_exact: bool = False
    ) -> Interval:
        ctx = self.ctx
        summary = ctx.freq(atom.column)
        key = exact_key(info, atom.literal)
        # Base (original) upper bound: unique -> 1, else max frequency incl. NULL group.
        base_upper: int | None = None
        base_method = ""
        if ctx.unique(atom.column):
            base_upper, base_method = 1, "unique-constraint"
        elif summary is not None:
            base_upper, base_method = summary.max_with_null, "max-frequency"
        lower = 0
        exact_upper: int | None = None
        exact_source = False
        if key is NOMATCH:
            exact_upper, lower, exact_source = 0, 0, True
        elif summary is not None and key is not UNSUPPORTED:
            exact_upper = min(summary.upper(key), summary.max_nonnull)
            lower = summary.lower(key)
            exact_source = summary.exact(key)
        elif summary is not None:
            exact_upper = summary.max_nonnull
        if ctx.flags.exact_atoms or force_exact:
            candidates = [v for v in (base_upper, exact_upper) if v is not None]
            if not candidates:
                return Interval(lower, ctx.nonnull(atom.column), null_hi, ("nonnull-count",))
            upper = min(min(candidates), ctx.rows)
            method = "exact-value-frequency" if exact_upper is not None and upper == exact_upper else base_method
            return Interval(lower, upper, null_hi, (method,), exact_source)
        if base_upper is None:
            return loose(ctx, lower, null_hi, "equality-without-certificate", exact_source)
        return Interval(lower, base_upper, null_hi, (base_method,), exact_source)

    def in_list(self, atom: InList) -> Interval:
        ctx = self.ctx
        info = ctx.info(atom.column)
        if info is None:
            return _opaque(ctx, f"unknown column {atom.column}")
        null_hi = ctx.null_rows(atom.column)
        literals = [lit for lit in atom.literals if not lit.is_null]
        if len(literals) != len(atom.literals):
            # ``x IN (..., NULL)`` is NULL (not FALSE) on every row that does not
            # match a non-null element, so any row may evaluate to NULL.
            null_hi = ctx.rows
        if atom.negated:
            if len(literals) != len(atom.literals):
                # ``x NOT IN (..., NULL)`` is never TRUE.
                return Interval(0, 0, ctx.rows, ("not-in-with-null",), True)
            positive = self.in_list(InList(atom.column, atom.literals, False))
            nonnull = ctx.nonnull(atom.column)
            lower = max(0, nonnull - positive.hi) if positive.in_grammar else 0
            if not ctx.flags.exact_atoms:
                return loose(ctx, lower, null_hi, "not-in")
            if not positive.in_grammar:
                return Interval(0, nonnull, null_hi, ("nonnull-count",))
            return Interval(
                lower, max(lower, nonnull - positive.lo), null_hi,
                ("complement-of-in-list",), positive.lo_exact_source,
            )
        summary = ctx.freq(atom.column)
        count = len(atom.literals)  # original R5 counts list entries as written
        base_upper: int | None = None
        if ctx.unique(atom.column):
            base_upper = min(ctx.rows, count)
        elif summary is not None:
            base_upper = min(ctx.rows, count * summary.max_with_null)
        keys = [exact_key(info, lit) for lit in literals]
        lower = 0
        exact_upper: int | None = None
        exact_source = False
        if summary is not None and keys and all(k is not UNSUPPORTED for k in keys):
            distinct = {k for k in keys if k is not NOMATCH}
            exact_upper = min(ctx.rows, sum(summary.upper(k) for k in distinct))
            lower = sum(summary.lower(k) for k in distinct)
            exact_source = all(summary.exact(k) for k in distinct)
        elif summary is not None:
            exact_upper = min(ctx.nonnull(atom.column), len(literals) * summary.max_nonnull)
        if not literals:
            return Interval(0, 0, null_hi, ("in-list-of-nulls",), True)
        if ctx.flags.exact_atoms:
            candidates = [v for v in (base_upper, exact_upper) if v is not None]
            upper = min(candidates) if candidates else ctx.nonnull(atom.column)
            return Interval(lower, upper, null_hi, ("exact-in-list",), exact_source)
        if base_upper is None:
            return loose(ctx, lower, null_hi, "in-list-without-certificate", exact_source)
        return Interval(lower, base_upper, null_hi, ("in-list",), exact_source)

    def null_test(self, atom: NullTest) -> Interval:
        ctx = self.ctx
        summary = ctx.freq(atom.column)
        if ctx.info(atom.column) is None or summary is None:
            return _opaque(ctx, f"no summary for {atom.column}")
        exact = summary.null_rows if atom.is_null else ctx.rows - summary.null_rows
        if not ctx.flags.exact_atoms:
            return loose(ctx, exact, 0, "null-test", True)
        return Interval(exact, exact, 0, ("exact-null-count",), True)

    def negation(self, pred: Not) -> Interval:
        """``U(NOT p) <= |T| - L(p)``; ``L(NOT p) >= |T| - U(p) - N(p)``."""
        ctx = self.ctx
        inner = self.interval(pred.child)
        upper = max(0, ctx.rows - inner.lo)
        lower = max(0, ctx.rows - inner.hi - inner.null_hi)
        if not ctx.flags.interval:
            return loose(ctx, lower, inner.null_hi, "negation")
        return Interval(min(lower, upper), upper, inner.null_hi, ("negation",) + inner.methods)
