from __future__ import annotations

from datetime import UTC, datetime

import psycopg

from invariantguard.verifier.static_analyzer.statistics import (
    ColumnStatistics,
    StatisticsSnapshot,
    TableStatistics,
)


class PostgresStatisticsLoader:
    """Load pg_catalog/pg_stats estimates without mislabeling them as certified bounds."""

    def load(self, connection: psycopg.Connection) -> StatisticsSnapshot:
        table_rows = connection.execute(
            """
            SELECT n.nspname || '.' || c.relname, GREATEST(c.reltuples, 0)::bigint
            FROM pg_class c
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE c.relkind IN ('r', 'p') AND n.nspname NOT IN ('pg_catalog', 'information_schema')
            """
        ).fetchall()
        column_rows = connection.execute(
            """
            SELECT schemaname || '.' || tablename, attname, null_frac, n_distinct,
                   most_common_vals::text, most_common_freqs
            FROM pg_stats
            WHERE schemaname NOT IN ('pg_catalog', 'information_schema')
            """
        ).fetchall()
        return StatisticsSnapshot(
            tables=tuple(
                TableStatistics(table=table, row_estimate=int(estimate))
                for table, estimate in table_rows
            ),
            columns=tuple(
                ColumnStatistics(
                    table=table,
                    column=column,
                    null_fraction=float(null_fraction),
                    n_distinct=float(n_distinct),
                    most_common_values=(common_values,) if common_values else (),
                    most_common_frequencies=tuple(common_frequencies or ()),
                )
                for table, column, null_fraction, n_distinct, common_values, common_frequencies
                in column_rows
            ),
            captured_at=datetime.now(UTC).isoformat(),
        )

