from __future__ import annotations

from psycopg import sql

from invariantguard.verifier.static_analyzer.statistics import (
    ColumnStatistics,
    StatisticsSnapshot,
    TableStatistics,
)


def certify_fixture_rows(connection: object, estimates: StatisticsSnapshot) -> StatisticsSnapshot:
    """Create an exact-count snapshot for development fixtures.

    Optimizer selectivity estimates remain uncertified; only full table counts
    are promoted into the certificate snapshot.
    """
    tables: list[TableStatistics] = []
    for item in estimates.tables:
        schema_name, table_name = item.table.split(".", 1)
        count = connection.execute(
            sql.SQL("SELECT COUNT(*) FROM {}.{}").format(
                sql.Identifier(schema_name), sql.Identifier(table_name)
            )
        ).fetchone()[0]
        tables.append(TableStatistics(item.table, int(count), int(count), True, True))
    columns = tuple(
        ColumnStatistics(
            item.table,
            item.column,
            item.null_fraction,
            item.n_distinct,
            item.most_common_values,
            item.most_common_frequencies,
            None,
            False,
        )
        for item in estimates.columns
    )
    return StatisticsSnapshot(
        tuple(tables), columns, estimates.captured_at, "exact-table-counts", True, estimates.snapshot_epoch
    )
