from __future__ import annotations

from dataclasses import dataclass


def canonical_table(table: str) -> str:
    return table if "." in table else f"public.{table}"


@dataclass(frozen=True, slots=True)
class SchemaSnapshot:
    unique_columns: frozenset[tuple[str, str]] = frozenset()
    indexed_columns: frozenset[tuple[str, str]] = frozenset()
    all_columns: frozenset[tuple[str, str]] = frozenset()
    schema_version: str = "unknown"

    def is_unique(self, table: str, column: str) -> bool:
        return (canonical_table(table), column) in self.unique_columns

    def is_indexed(self, table: str, column: str) -> bool:
        key = (canonical_table(table), column)
        return key in self.indexed_columns or key in self.unique_columns


TEST_SCHEMA = SchemaSnapshot(
    unique_columns=frozenset(
        {
            ("public.artists", "artist_id"),
            ("public.artists", "name"),
            ("public.albums", "album_id"),
            ("public.customers", "customer_id"),
            ("public.customers", "email"),
            ("public.invoices", "invoice_id"),
            ("public.invoice_lines", "invoice_line_id"),
        }
    ),
    indexed_columns=frozenset(
        {
            ("public.albums", "artist_id"),
            ("public.customers", "country"),
            ("public.customers", "account_status"),
            ("public.invoices", "customer_id"),
            ("public.invoices", "status"),
            ("public.invoice_lines", "invoice_id"),
        }
    ),
    schema_version="chinook-derived-v1",
)

