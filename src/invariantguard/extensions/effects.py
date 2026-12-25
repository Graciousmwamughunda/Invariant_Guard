"""Which relations can a write action change? (sound over-approximation)

Used by the extended stack for two decisions that the original gets wrong
(see ``docs/original_soundness_theorem.md``, gap G12):

* **Relevance.**  The original relevance filter follows only ``ON DELETE``
  referential actions, only in schema ``public``, and ignores triggers and
  rewrite rules.  An ``UPDATE`` of a referenced key fires ``ON UPDATE
  CASCADE / SET NULL / SET DEFAULT`` on child tables, and a user trigger (or
  rule) on any table the action reaches can write to *any* other table (an
  audit log, a counter).  Invariants on those tables were dropped before
  analysis, so neither the static nor the shadow path checked them and the
  engine could answer SAFE for an action that violates them.
* **The UPDATE row-count rule.**  "An UPDATE cannot change a table's row
  count" holds only if no trigger or rule fires anywhere the update
  propagates, not just on the target table.

The model: an edge ``parent -> child`` for every foreign key whose
``ON DELETE`` *or* ``ON UPDATE`` action writes the child (``CASCADE``,
``SET NULL``, ``SET DEFAULT``), in every user schema, followed transitively
without a depth cap.  This over-approximates the relations an action can
reach through referential actions (it ignores which columns an UPDATE
writes, and SET NULL/DEFAULT chains).  If any reached relation has a user
trigger or a rewrite rule, the action's effects are unknown: every invariant
is relevant and none is decided statically.

``TRUNCATE ... CASCADE`` is different: PostgreSQL empties every table that
references a truncated table through *any* foreign key, whatever its
``ON DELETE`` action (``RESTRICT`` and ``NO ACTION`` included).  A second
graph, ``fk_edges``, holds every foreign key; structural actions (``TRUNCATE``,
``DROP TABLE``) close over it as well.  Missing it let ``TRUNCATE departments
CASCADE`` through an ``ON DELETE RESTRICT`` key to ``employees`` select no
invariant at all (IG-Bench ig-000223).

The graph is read from the catalog when the verification stack is built;
DDL issued afterwards (a new trigger or FK) is not seen until the stack is
rebuilt — the same assumption as for the certificate snapshot.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable

from invariantguard.extensions.watermarks import TRIGGER_PREFIX

_WRITING_ACTIONS = ("c", "n", "d")  # CASCADE, SET NULL, SET DEFAULT


def bare(table: str) -> str:
    return table.split(".")[-1].strip('"')


@dataclass(frozen=True, slots=True)
class WriteEffects:
    """Referential-action reachability and side-effecting objects, by bare table name."""

    edges: dict[str, frozenset[str]]
    side_effects: dict[str, tuple[str, ...]]
    fk_edges: dict[str, frozenset[str]] = field(default_factory=dict)

    @classmethod
    def from_connection(cls, connection: Any) -> "WriteEffects":
        edges: dict[str, set[str]] = {}
        for parent, child in connection.execute(
            """
            SELECT parent.relname, child.relname
            FROM pg_constraint con
            JOIN pg_class child ON child.oid = con.conrelid
            JOIN pg_class parent ON parent.oid = con.confrelid
            JOIN pg_namespace ns ON ns.oid = child.relnamespace
            WHERE con.contype = 'f'
              AND ns.nspname NOT IN ('pg_catalog', 'information_schema')
              AND (con.confdeltype = ANY(%s) OR con.confupdtype = ANY(%s))
            """,
            (list(_WRITING_ACTIONS), list(_WRITING_ACTIONS)),
        ).fetchall():
            edges.setdefault(parent, set()).add(child)
        side: dict[str, list[str]] = {}
        for table, trigger in connection.execute(
            """
            SELECT c.relname, t.tgname
            FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE NOT t.tgisinternal AND t.tgname NOT LIKE %s
              AND n.nspname NOT IN ('pg_catalog', 'information_schema')
            """,
            (TRIGGER_PREFIX + "%",),
        ).fetchall():
            side.setdefault(table, []).append(f"trigger {trigger}")
        for table, rule in connection.execute(
            """
            SELECT c.relname, r.rulename
            FROM pg_rewrite r JOIN pg_class c ON c.oid = r.ev_class
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE r.rulename <> '_RETURN' AND n.nspname NOT IN ('pg_catalog', 'information_schema')
            """
        ).fetchall():
            side.setdefault(table, []).append(f"rule {rule}")
        fk: dict[str, set[str]] = {}
        for parent, child in connection.execute(
            """
            SELECT parent.relname, child.relname
            FROM pg_constraint con
            JOIN pg_class child ON child.oid = con.conrelid
            JOIN pg_class parent ON parent.oid = con.confrelid
            JOIN pg_namespace ns ON ns.oid = child.relnamespace
            WHERE con.contype = 'f'
              AND ns.nspname NOT IN ('pg_catalog', 'information_schema')
            """
        ).fetchall():
            fk.setdefault(parent, set()).add(child)
        return cls({k: frozenset(v) for k, v in edges.items()}, {k: tuple(v) for k, v in side.items()},
                   {k: frozenset(v) for k, v in fk.items()})

    def closure(self, tables: Iterable[str]) -> frozenset[str]:
        """All relations reachable from ``tables`` through writing referential actions (no depth cap)."""
        seen = {bare(t) for t in tables}
        frontier = set(seen)
        while frontier:
            nxt = set()
            for table in frontier:
                nxt |= self.edges.get(table, frozenset())
            frontier = nxt - seen
            seen |= frontier
        return frozenset(seen)

    def structural_closure(self, tables: Iterable[str]) -> frozenset[str]:
        """Relations a ``TRUNCATE ... CASCADE`` / ``DROP`` of ``tables`` can change (any FK, any action)."""
        seen = {bare(t) for t in tables}
        frontier = set(seen)
        while frontier:
            nxt = set()
            for table in frontier:
                nxt |= self.edges.get(table, frozenset()) | self.fk_edges.get(table, frozenset())
            frontier = nxt - seen
            seen |= frontier
        return frozenset(seen)

    def unknown_effects(self, tables: Iterable[str]) -> list[str]:
        """Triggers/rules on ``tables`` (already closed): their writes are not modelled."""
        return [f"{table}: {item}" for table in sorted(tables) for item in self.side_effects.get(table, ())]


def sound_relevance(effects: WriteEffects):
    """Relevance filter for the extended stack (see module docstring).

    * Effects unknown (a trigger or rule is reachable): every invariant is relevant.
    * Invariants on a table the action names directly: the original rules
      (declared operations, column scoping; structural actions ignore both).
    * Invariants on a table reached only through referential actions: always
      relevant.  The operation there differs from the action's (``DELETE``
      with ``SET NULL`` updates the child) and so do the columns (an ``UPDATE``
      of ``parent.k`` changes ``child.fk``), so neither filter applies.
    """
    from invariantguard.verifier.relevance import STRUCTURAL_OPERATIONS

    def relevance(action, invariants):
        invariants = tuple(invariants)
        direct = {bare(t) for t in action.write_tables}
        if not direct:
            return invariants
        structural = action.op_type in STRUCTURAL_OPERATIONS
        reached = effects.structural_closure(direct) if structural else effects.closure(direct)
        if effects.unknown_effects(reached):
            return invariants
        result = []
        for invariant in invariants:
            scope = invariant.scope
            tables = {bare(t) for t in scope.tables}
            if not tables & reached:
                continue
            if tables & (reached - direct):
                result.append(invariant)
                continue
            if not structural and scope.operations and action.op_type not in scope.operations:
                continue
            # "*" in the invariant's column scope means every column (the shipped invariant files use
            # it); the original filter honoured "*" only on the action's side, so an INSERT/UPDATE
            # naming its columns never selected a "*"-scoped invariant and was admitted unchecked.
            if (not structural and scope.columns and "*" not in scope.columns
                    and "*" not in action.write_columns and not action.write_columns & scope.columns):
                continue
            result.append(invariant)
        return tuple(result)

    return relevance
