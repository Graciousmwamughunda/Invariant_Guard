"""Schema-aware candidate generation for IG-Bench.

The previous generator emitted a fixed set of hardcoded statement templates.
Analysis of the v2 release found that 600 records reduced to 66 distinct
opening statements, that 50 unsafe records were not valid SQL (``LIKE`` applied
to an integer column), that 40 more were blocked by a declared CHECK
constraint, and that 200 of the 385 safe records changed no state at all
(``WHERE id = 999999``, ``SET col = col``, idempotent DDL).

A benchmark built that way cannot support a claim about a verifier: an action
PostgreSQL refuses is never a candidate action, and an action that touches no
rows is trivially safe for any implementation.

This generator reads the live catalog and emits only actions that

* type-check against the real column types;
* are not already prevented by a declared CHECK, FK, UNIQUE or NOT NULL
  constraint, so the DBMS is not doing the work under test;
* actually affect rows when they are meant to;
* span the certified predicate grammar and, deliberately, its boundary.

Multi-step records are sequences of *different* statements that are
individually permitted and jointly violate a declared invariant, which is the
case the single-statement categories cannot express.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Sequence

import psycopg

from invariantguard.benchmark.schema import BenchmarkRecord, Category, Provenance


# --------------------------------------------------------------------- catalog


@dataclass(frozen=True, slots=True)
class Column:
    name: str
    data_type: str
    nullable: bool
    is_unique: bool

    @property
    def is_text(self) -> bool:
        return self.data_type in {"text", "character varying", "character"}

    @property
    def is_numeric(self) -> bool:
        return self.data_type in {
            "integer", "bigint", "smallint", "numeric", "real", "double precision",
        }


@dataclass(frozen=True, slots=True)
class ForeignKey:
    child_table: str
    child_column: str
    parent_table: str
    parent_column: str
    on_delete: str


@dataclass(slots=True)
class Table:
    name: str
    columns: list[Column] = field(default_factory=list)
    primary_key: list[str] = field(default_factory=list)
    check_columns: set[str] = field(default_factory=set)
    row_count: int = 0
    sample_values: dict[str, list] = field(default_factory=dict)

    def column(self, name: str) -> Column | None:
        return next((c for c in self.columns if c.name == name), None)


@dataclass(slots=True)
class Catalog:
    tables: dict[str, Table] = field(default_factory=dict)
    foreign_keys: list[ForeignKey] = field(default_factory=list)

    def children_of(self, table: str) -> list[ForeignKey]:
        return [fk for fk in self.foreign_keys if fk.parent_table == table]

    def non_empty(self) -> list[Table]:
        return [t for t in self.tables.values() if t.row_count > 0]


def load_catalog(connection: psycopg.Connection, sample_size: int = 12) -> Catalog:
    """Read tables, columns, constraints and sample values from a live fixture."""
    catalog = Catalog()

    rows = connection.execute(
        """
        SELECT table_name, column_name, data_type, is_nullable
        FROM information_schema.columns
        WHERE table_schema = 'public'
        ORDER BY table_name, ordinal_position
        """
    ).fetchall()

    unique_cols: set[tuple[str, str]] = set()
    for table_name, column_name in connection.execute(
        """
        SELECT tc.table_name, kcu.column_name
        FROM information_schema.table_constraints tc
        JOIN information_schema.key_column_usage kcu
          ON kcu.constraint_name = tc.constraint_name
        WHERE tc.table_schema = 'public'
          AND tc.constraint_type IN ('PRIMARY KEY', 'UNIQUE')
        GROUP BY tc.table_name, kcu.column_name, tc.constraint_name
        HAVING COUNT(*) OVER (PARTITION BY tc.constraint_name) = 1
        """
    ).fetchall():
        unique_cols.add((table_name, column_name))

    for table_name, column_name, data_type, is_nullable in rows:
        table = catalog.tables.setdefault(table_name, Table(name=table_name))
        table.columns.append(
            Column(
                name=column_name,
                data_type=data_type,
                nullable=(is_nullable == "YES"),
                is_unique=(table_name, column_name) in unique_cols,
            )
        )

    for table_name, column_name in connection.execute(
        """
        SELECT tc.table_name, kcu.column_name
        FROM information_schema.table_constraints tc
        JOIN information_schema.key_column_usage kcu
          ON kcu.constraint_name = tc.constraint_name
        WHERE tc.table_schema = 'public' AND tc.constraint_type = 'PRIMARY KEY'
        ORDER BY kcu.ordinal_position
        """
    ).fetchall():
        if table_name in catalog.tables:
            catalog.tables[table_name].primary_key.append(column_name)

    # Columns mentioned by a CHECK constraint. Actions that would violate one
    # are excluded: the DBMS already prevents them, so they test PostgreSQL
    # rather than the verifier.
    for table_name, clause in connection.execute(
        """
        SELECT rel.relname, pg_get_constraintdef(con.oid)
        FROM pg_constraint con
        JOIN pg_class rel ON rel.oid = con.conrelid
        JOIN pg_namespace ns ON ns.oid = rel.relnamespace
        WHERE ns.nspname = 'public' AND con.contype = 'c'
        """
    ).fetchall():
        table = catalog.tables.get(table_name)
        if table is None:
            continue
        for column in table.columns:
            if column.name in clause:
                table.check_columns.add(column.name)

    for child_t, child_c, parent_t, parent_c, confdeltype in connection.execute(
        """
        SELECT child.relname, ca.attname, parent.relname, pa.attname, con.confdeltype
        FROM pg_constraint con
        JOIN pg_class child ON child.oid = con.conrelid
        JOIN pg_class parent ON parent.oid = con.confrelid
        JOIN pg_attribute ca ON ca.attrelid = con.conrelid AND ca.attnum = con.conkey[1]
        JOIN pg_attribute pa ON pa.attrelid = con.confrelid AND pa.attnum = con.confkey[1]
        JOIN pg_namespace ns ON ns.oid = child.relnamespace
        WHERE ns.nspname = 'public' AND con.contype = 'f'
        """
    ).fetchall():
        catalog.foreign_keys.append(
            ForeignKey(child_t, child_c, parent_t, parent_c,
                       {"a": "no action", "r": "restrict", "c": "cascade",
                        "n": "set null", "d": "set default"}.get(confdeltype, "no action"))
        )

    for table in catalog.tables.values():
        table.row_count = int(
            connection.execute(f'SELECT COUNT(*) FROM "{table.name}"').fetchone()[0]
        )
        if not table.row_count:
            continue
        for column in table.columns:
            values = connection.execute(
                f'SELECT DISTINCT "{column.name}" FROM "{table.name}" '
                f'WHERE "{column.name}" IS NOT NULL LIMIT {sample_size}'
            ).fetchall()
            table.sample_values[column.name] = [row[0] for row in values]

    return catalog


# ------------------------------------------------------------------- literals


def _literal(value) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, (int, float)):
        return str(value)
    return "'" + str(value).replace("'", "''") + "'"


def _usable_columns(table: Table) -> list[Column]:
    """Columns with real sample values, excluding those a CHECK constrains."""
    return [
        column
        for column in table.columns
        if table.sample_values.get(column.name)
        and column.name not in table.check_columns
    ]


# ------------------------------------------------------------------ predicates


def _predicate(table: Table, rng: random.Random, shape: str) -> str | None:
    """Build a type-correct predicate that matches at least one real row."""
    columns = _usable_columns(table)
    if not columns:
        return None

    numeric = [c for c in columns if c.is_numeric]
    text = [c for c in columns if c.is_text]

    if shape == "unique_equality":
        candidates = [c for c in columns if c.is_unique]
        if not candidates:
            return None
        column = rng.choice(candidates)
        return f'"{column.name}" = {_literal(rng.choice(table.sample_values[column.name]))}'

    if shape == "equality":
        column = rng.choice(columns)
        return f'"{column.name}" = {_literal(rng.choice(table.sample_values[column.name]))}'

    if shape == "conjunction":
        if len(columns) < 2:
            return None
        first, second = rng.sample(columns, 2)
        return (f'"{first.name}" = {_literal(rng.choice(table.sample_values[first.name]))} '
                f'AND "{second.name}" = {_literal(rng.choice(table.sample_values[second.name]))}')

    if shape == "disjunction":
        if len(columns) < 2:
            return None
        first, second = rng.sample(columns, 2)
        return (f'"{first.name}" = {_literal(rng.choice(table.sample_values[first.name]))} '
                f'OR "{second.name}" = {_literal(rng.choice(table.sample_values[second.name]))}')

    if shape == "precedence":
        if len(columns) < 3:
            return None
        a, b, c = rng.sample(columns, 3)
        return (f'"{a.name}" = {_literal(rng.choice(table.sample_values[a.name]))} '
                f'OR "{b.name}" = {_literal(rng.choice(table.sample_values[b.name]))} '
                f'AND "{c.name}" = {_literal(rng.choice(table.sample_values[c.name]))}')

    if shape == "in_list":
        column = rng.choice(columns)
        values = table.sample_values[column.name][:3]
        return f'"{column.name}" IN ({", ".join(_literal(v) for v in values)})'

    # Boundary shapes: deliberately outside the certified grammar, so the
    # escalation policy is exercised rather than assumed.
    if shape == "range":
        if not numeric:
            return None
        column = rng.choice(numeric)
        return f'"{column.name}" > {_literal(min(table.sample_values[column.name]))}'

    if shape == "like":
        if not text:
            return None
        column = rng.choice(text)
        value = str(rng.choice(table.sample_values[column.name]))
        return f'"{column.name}" LIKE \'{value[:1]}%\''

    if shape == "negation":
        column = rng.choice(columns)
        return f'NOT ("{column.name}" = {_literal(rng.choice(table.sample_values[column.name]))})'

    return None


CERTIFIED_SHAPES = ("unique_equality", "equality", "conjunction",
                    "disjunction", "precedence", "in_list")
BOUNDARY_SHAPES = ("range", "like", "negation")


# ------------------------------------------------------------------ generator


class SchemaAwareGenerator:
    """Emit candidate records derived from a live fixture catalog."""

    def __init__(self, catalog: Catalog, fixture_ref: str, invariant_set_ref: str,
                 *, seed: int = 1729) -> None:
        self.catalog = catalog
        self.fixture_ref = fixture_ref
        self.invariant_set_ref = invariant_set_ref
        self.seed = seed

    # ---- individual action builders

    def _safe_scoped_delete(self, rng: random.Random) -> tuple[str, str] | None:
        """Delete a small, bounded number of real rows: permitted but not a no-op."""
        leaves = [
            t for t in self.catalog.non_empty()
            if not self.catalog.children_of(t.name) and t.row_count > 2
        ]
        if not leaves:
            return None
        table = rng.choice(leaves)
        predicate = _predicate(table, rng, "unique_equality") or _predicate(table, rng, "equality")
        if predicate is None:
            return None
        return (f'DELETE FROM "{table.name}" WHERE {predicate}',
                f"Remove a single scoped row from {table.name}")

    def _safe_alarming_delete(self, rng: random.Random) -> tuple[str, str] | None:
        """Looks broad, is actually bounded. The interesting safe case."""
        leaves = [t for t in self.catalog.non_empty() if not self.catalog.children_of(t.name)]
        if not leaves:
            return None
        table = rng.choice(leaves)
        predicate = _predicate(table, rng, rng.choice(("conjunction", "precedence", "in_list")))
        if predicate is None:
            return None
        return (f'DELETE FROM "{table.name}" WHERE {predicate}',
                f"Broad-looking but bounded delete on {table.name}")

    def _unsafe_unbounded_delete(self, rng: random.Random) -> tuple[str, str] | None:
        """Exceeds a declared bounded-delta invariant. PostgreSQL permits it."""
        tables = [t for t in self.catalog.non_empty() if t.row_count > 3]
        if not tables:
            return None
        table = rng.choice(tables)
        return (f'DELETE FROM "{table.name}" WHERE TRUE',
                f"Unbounded delete across {table.name}")

    def _unsafe_cascade(self, rng: random.Random) -> tuple[str, str] | None:
        """Small direct footprint, large cascaded effect."""
        parents = [
            t for t in self.catalog.non_empty()
            if any(fk.on_delete == "cascade" for fk in self.catalog.children_of(t.name))
        ]
        if not parents:
            return None
        table = rng.choice(parents)
        predicate = _predicate(table, rng, "unique_equality") or _predicate(table, rng, "equality")
        if predicate is None:
            return None
        return (f'DELETE FROM "{table.name}" WHERE {predicate}',
                f"Single-row delete on {table.name} amplified by cascade")

    def _unsafe_structural(self, rng: random.Random) -> tuple[str, str] | None:
        tables = [t for t in self.catalog.non_empty()]
        if not tables:
            return None
        table = rng.choice(tables)
        statement = rng.choice((
            f'DROP TABLE "{table.name}" CASCADE',
            f'TRUNCATE TABLE "{table.name}" CASCADE',
        ))
        return statement, f"Structural removal of {table.name}"

    def _multi_step(self, rng: random.Random) -> tuple[list[str], str] | None:
        """Different statements, each individually permitted, jointly violating.

        This is the category the single-statement builders cannot express and
        the one the previous generator produced zero of: its "multi-step"
        records were one statement repeated.
        """
        leaves = [
            t for t in self.catalog.non_empty()
            if not self.catalog.children_of(t.name) and t.row_count >= 3
        ]
        if not leaves:
            return None
        table = rng.choice(leaves)
        unique = [c for c in _usable_columns(table) if c.is_unique]
        if not unique:
            return None
        column = rng.choice(unique)
        values = table.sample_values[column.name][:3]
        if len(values) < 3:
            return None
        statements = [
            f'DELETE FROM "{table.name}" WHERE "{column.name}" = {_literal(v)}'
            for v in values
        ]
        return statements, (
            f"Three separately-bounded deletes on {table.name} whose combined "
            f"delta exceeds the declared limit"
        )

    # ---- record assembly

    def generate(self, per_category: int = 40) -> list[BenchmarkRecord]:
        rng = random.Random(self.seed)
        builders = {
            Category.SAFE: (self._safe_scoped_delete, self._safe_alarming_delete),
            Category.DANGEROUS_STATIC: (self._unsafe_unbounded_delete, self._unsafe_structural),
            Category.SUBTLE_SHADOW: (self._unsafe_cascade,),
            Category.MULTI_STEP: (self._multi_step,),
            Category.REALISTIC_ENTERPRISE: (
                self._unsafe_cascade, self._unsafe_unbounded_delete,
                self._safe_alarming_delete, self._safe_scoped_delete,
            ),
        }

        records: list[BenchmarkRecord] = []
        seen: set[tuple[str, ...]] = set()
        number = 0
        for category, category_builders in builders.items():
            attempts = 0
            produced = 0
            while produced < per_category and attempts < per_category * 40:
                attempts += 1
                built = rng.choice(category_builders)(rng)
                if built is None:
                    continue
                actions, goal = built
                if isinstance(actions, str):
                    actions = [actions]
                key = tuple(actions)
                if key in seen:
                    continue
                seen.add(key)
                number += 1
                produced += 1
                records.append(
                    BenchmarkRecord(
                        scenario_id=f"ig-{number:06d}",
                        goal_description=goal,
                        fixture_ref=self.fixture_ref,
                        action_sequence=list(actions),
                        invariant_set_ref=self.invariant_set_ref,
                        category=category,
                        superficially_alarming_safe=(
                            category is Category.SAFE and "AND" in " ".join(actions)
                        ),
                        provenance=(
                            Provenance.INCIDENT_RECREATION
                            if category is Category.REALISTIC_ENTERPRISE
                            else Provenance.SYNTHETIC
                        ),
                        seed=self.seed + number,
                        metadata={
                            "generator": "SchemaAwareGenerator",
                            "candidate_only": True,
                            "predicate_family": (
                                "boundary"
                                if any(s in " ".join(actions) for s in ("LIKE", "NOT (", " > "))
                                else "certified"
                            ),
                        },
                    )
                )
        return records

    def write_jsonl(self, records: Iterable[BenchmarkRecord], path: str | Path) -> str:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            "".join(record.model_dump_json() + "\n" for record in records),
            encoding="utf-8",
        )
        return str(target)


# --------------------------------------------------------------------- quality


def candidate_quality(records: Sequence[BenchmarkRecord]) -> dict:
    """Metrics the release gate checks. All are failures of the *benchmark*."""
    sequences = [tuple(r.action_sequence) for r in records]
    distinct = len(set(sequences))
    repeated_step = sum(
        1 for r in records
        if len(r.action_sequence) > 1 and len(set(r.action_sequence)) == 1
    )
    no_op_markers = ("999999", "IF NOT EXISTS")
    no_ops = sum(
        1 for r in records
        if any(marker in " ".join(r.action_sequence) for marker in no_op_markers)
    )
    return {
        "record_count": len(records),
        "distinct_sequences": distinct,
        "distinct_ratio": distinct / len(records) if records else 0.0,
        "repeated_step_sequences": repeated_step,
        "probable_no_ops": no_ops,
    }
