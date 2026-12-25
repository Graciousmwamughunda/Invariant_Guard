from __future__ import annotations

from dataclasses import dataclass
from math import ceil
from typing import Any

from invariantguard.ir.metadata import canonical_table
from invariantguard.models import ActionIR, BoundInterval, PredicateClass


@dataclass(frozen=True, slots=True)
class Bound:
    """A row-count upper bound with explicit proof provenance.

    ``lower``/``upper``/``source`` are compatibility views used by the existing
    evidence model.  New code should use ``value``/``certified``/``provenance``.
    """

    value: int
    certified: bool
    provenance: str
    snapshot_epoch: int | None = None
    lower_value: int = 0

    def __post_init__(self) -> None:
        if self.lower_value < 0 or self.value < self.lower_value:
            raise ValueError("invalid bound interval")

    @property
    def lower(self) -> int:
        return self.lower_value

    @property
    def upper(self) -> int:
        return self.value

    @property
    def source(self) -> str:
        return self.provenance


@dataclass(frozen=True, slots=True)
class TableStatistics:
    table: str
    row_estimate: int
    row_upper_bound: int | None = None
    certified_upper_bound: bool = False
    exact_row_count: bool = False


@dataclass(frozen=True, slots=True)
class ColumnStatistics:
    table: str
    column: str
    null_fraction: float = 0.0
    n_distinct: float = 0.0
    most_common_values: tuple[Any, ...] = ()
    most_common_frequencies: tuple[float, ...] = ()
    conservative_selectivity_upper: float | None = None
    certified_selectivity_upper: bool = False


@dataclass(frozen=True, slots=True)
class StatisticsSnapshot:
    tables: tuple[TableStatistics, ...] = ()
    columns: tuple[ColumnStatistics, ...] = ()
    captured_at: str = "unknown"
    source: str = "pg_catalog/pg_stats"
    certified: bool = True
    snapshot_epoch: int = 0

    def table(self, table: str) -> TableStatistics | None:
        canonical = canonical_table(table)
        return next((item for item in self.tables if canonical_table(item.table) == canonical), None)

    def column(self, table: str, column: str) -> ColumnStatistics | None:
        canonical = canonical_table(table)
        return next(
            (
                item
                for item in self.columns
                if canonical_table(item.table) == canonical and item.column == column
            ),
            None,
        )

    def affected_rows_bound(self, action: ActionIR, safety_margin: float) -> Bound | None:
        if action.affected_row_upper_hint is not None:
            return Bound(
                action.affected_row_upper_hint,
                True,
                "grammar-exact-values-cardinality",
                self.snapshot_epoch,
                action.affected_row_upper_hint,
            )
        if action.predicate_class is PredicateClass.EQUALITY_UNIQUE:
            return Bound(1, self.certified, "unique-constraint", self.snapshot_epoch)
        if action.target_table is None:
            return None

        table = self.table(action.target_table)
        if table is None or table.row_upper_bound is None or not table.certified_upper_bound:
            return None
        if action.predicate_class is PredicateClass.UNCONDITIONAL:
            return Bound(
                table.row_upper_bound,
                bool(self.certified and table.certified_upper_bound),
                "exact-table-row-count"
                if table.exact_row_count
                else "certified-table-upper-bound",
                self.snapshot_epoch,
                table.row_upper_bound if table.exact_row_count else 0,
            )

        fact = action.predicate_fact
        if fact is None or fact.column is None:
            return None
        column = self.column(action.target_table, fact.column)
        if (
            column is None
            or column.conservative_selectivity_upper is None
            or not column.certified_selectivity_upper
        ):
            return None
        upper = min(
            table.row_upper_bound,
            ceil(
                table.row_upper_bound
                * column.conservative_selectivity_upper
                * max(1.0, safety_margin)
            ),
        )
        return Bound(
            upper,
            bool(self.certified and table.certified_upper_bound and column.certified_selectivity_upper),
            "certified-pg-stats-selectivity-upper-bound",
            self.snapshot_epoch,
        )
