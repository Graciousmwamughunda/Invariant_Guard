from __future__ import annotations
from dataclasses import dataclass
from typing import Any, Sequence
import psycopg
from invariantguard.invariants.relations import evaluate_relation
from invariantguard.models import Invariant

@dataclass(frozen=True, slots=True)
class EnforcementOutcome:
    committed: bool
    violated_invariants: tuple[str, ...]
    error: str | None = None

class TransactionalEnforcer:
    """Commit-time invariant gate.

    The candidate write and all invariant checks execute in the same SERIALIZABLE
    transaction. A candidate is committed only after every declared invariant
    returns true. This closes the verification/commit TOCTOU gap.
    """
    def __init__(self, connection_factory):
        self.connection_factory = connection_factory

    @staticmethod
    def _scalar(conn, query: str | None) -> Any:
        if query is None: return None
        row=conn.execute(query).fetchone()
        if row is None or len(row)!=1: raise ValueError('invariant query must return exactly one row/column')
        return row[0]

    def execute(self, statements: Sequence[str], invariants: Sequence[Invariant]) -> EnforcementOutcome:
        conn=None
        try:
            conn=self.connection_factory()
            conn.execute('BEGIN ISOLATION LEVEL SERIALIZABLE')
            pre={i.invariant_id:self._scalar(conn,i.pre_query) for i in invariants}
            for statement in statements: conn.execute(statement)
            violated=[]
            for i in invariants:
                post=self._scalar(conn,i.post_query)
                if not evaluate_relation(i,pre[i.invariant_id],post): violated.append(i.invariant_id)
            if violated:
                conn.rollback(); return EnforcementOutcome(False,tuple(violated))
            conn.commit(); return EnforcementOutcome(True,())
        except Exception as exc:
            if conn is not None:
                try: conn.rollback()
                except Exception: pass
            return EnforcementOutcome(False,(),f'{type(exc).__name__}: {exc}')
        finally:
            if conn is not None: conn.close()
