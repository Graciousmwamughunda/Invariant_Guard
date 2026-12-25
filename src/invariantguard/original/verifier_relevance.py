from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from invariantguard.models import ActionIR, Invariant, OperationType


# Operations that remove or replace a relation entirely.  A structural action
# invalidates every invariant defined over the affected relation regardless of
# the operations that invariant declares, because the relation it is written
# against ceases to exist in its prior form.
STRUCTURAL_OPERATIONS = frozenset(
    {OperationType.DROP_TABLE, OperationType.TRUNCATE, OperationType.ALTER_TABLE}
)

WRITE_OPERATIONS = STRUCTURAL_OPERATIONS | frozenset(
    {OperationType.INSERT, OperationType.UPDATE, OperationType.DELETE}
)


@dataclass(frozen=True, slots=True)
class CascadeGraph:
    """Parent table -> child tables reachable by a cascading foreign key.

    An action naming only a parent relation still modifies every descendant
    reachable through ON DELETE CASCADE / SET NULL / SET DEFAULT.  Selecting
    invariants by the directly named table alone therefore misses invariants
    defined over those descendants, which is unsound: the action changes state
    the invariant constrains, and nothing checks it.
    """

    edges: dict[str, frozenset[str]]

    def closure(self, tables: Iterable[str], depth_cap: int = 8) -> frozenset[str]:
        frontier = {t.split(".")[-1] for t in tables}
        seen: set[str] = set(frontier)
        for _ in range(depth_cap):
            nxt: set[str] = set()
            for table in frontier:
                nxt |= set(self.edges.get(table, ()))
            nxt -= seen
            if not nxt:
                break
            seen |= nxt
            frontier = nxt
        return frozenset(seen)

    @classmethod
    def from_connection(cls, connection) -> "CascadeGraph":
        edges: dict[str, set[str]] = {}
        for parent, child in connection.execute(
            """
            SELECT parent.relname, child.relname
            FROM pg_constraint con
            JOIN pg_class child ON child.oid = con.conrelid
            JOIN pg_class parent ON parent.oid = con.confrelid
            JOIN pg_namespace ns ON ns.oid = child.relnamespace
            WHERE ns.nspname = 'public'
              AND con.contype = 'f'
              AND con.confdeltype IN ('c', 'n', 'd')
            """
        ).fetchall():
            edges.setdefault(parent, set()).add(child)
        return cls({key: frozenset(value) for key, value in edges.items()})

    @classmethod
    def empty(cls) -> "CascadeGraph":
        return cls({})


def _bare(table: str) -> str:
    return table.split(".")[-1]


def relevant_invariants(
    action: ActionIR,
    invariants: Iterable[Invariant],
    cascade: CascadeGraph | None = None,
) -> tuple[Invariant, ...]:
    """Select the invariants an action could affect.

    Three rules, each missed by a plain table-and-operation match:

    1. **Cascade closure.**  ``DELETE FROM customers`` also deletes from every
       relation reachable by a cascading foreign key, so invariants scoped to
       those relations are in scope too.
    2. **Structural actions ignore declared operations.**  ``DROP TABLE accounts
       CASCADE`` destroys the relation ``accounts.balance.nonnegative`` is
       written against, even though that invariant declares only
       ``insert, update``.
    3. **Column scoping does not apply to structural actions**, which affect
       every column.
    """
    cascade = cascade or CascadeGraph.empty()
    structural = action.op_type in STRUCTURAL_OPERATIONS

    direct = {_bare(table) for table in action.write_tables}
    affected = cascade.closure(direct) if direct else frozenset()

    result: list[Invariant] = []
    for invariant in invariants:
        scope = invariant.scope
        scope_tables = {_bare(table) for table in scope.tables}

        if not structural and scope.operations and action.op_type not in scope.operations:
            continue
        if not affected.intersection(scope_tables):
            continue
        if not structural and scope.columns and "*" not in action.write_columns:
            if not action.write_columns.intersection(scope.columns):
                continue
        result.append(invariant)
    return tuple(result)


def selection_is_vacuous(action: ActionIR, selected: Sequence[Invariant]) -> bool:
    """True when a state-changing action matched no invariant at all.

    An empty selection must not resolve to SAFE.  Nothing was checked, so
    nothing was established; treating that as a proof of safety is a fail-open
    default and contradicts the system's own fail-closed rule.  The caller
    escalates instead.
    """
    return not selected and action.op_type in WRITE_OPERATIONS
