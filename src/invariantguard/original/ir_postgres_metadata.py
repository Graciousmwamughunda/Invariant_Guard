from __future__ import annotations

import psycopg

from invariantguard.ir.metadata import SchemaSnapshot


class PostgresSchemaLoader:
    def load(self, connection: psycopg.Connection) -> SchemaSnapshot:
        all_columns = connection.execute(
            """
            SELECT table_schema || '.' || table_name, column_name
            FROM information_schema.columns
            WHERE table_schema NOT IN ('pg_catalog', 'information_schema')
            """
        ).fetchall()
        indexed = connection.execute(
            """
            SELECT n.nspname || '.' || t.relname, a.attname,
                   (i.indisunique AND i.indnkeyatts = 1) AS column_is_unique
            FROM pg_index i
            JOIN pg_class t ON t.oid = i.indrelid
            JOIN pg_namespace n ON n.oid = t.relnamespace
            JOIN LATERAL unnest(i.indkey) WITH ORDINALITY AS key(attnum, ordinality)
              ON key.ordinality <= i.indnkeyatts
            JOIN pg_attribute a ON a.attrelid = t.oid AND a.attnum = key.attnum
            WHERE i.indisvalid AND i.indisready
              AND n.nspname NOT IN ('pg_catalog', 'information_schema')
            """
        ).fetchall()
        indexed_columns = frozenset((table, column) for table, column, _ in indexed)
        unique_columns = frozenset(
            (table, column) for table, column, is_unique in indexed if is_unique
        )
        schema_version = connection.execute(
            "SELECT txid_current()::text || ':' || current_database()"
        ).fetchone()[0]
        return SchemaSnapshot(
            unique_columns=unique_columns,
            indexed_columns=indexed_columns,
            all_columns=frozenset(all_columns),
            schema_version=schema_version,
        )
