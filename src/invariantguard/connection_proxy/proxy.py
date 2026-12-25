from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import psycopg

from invariantguard.models import Decision, OperationType
from invariantguard.pipeline import VerificationPipeline
from invariantguard.verifier.static_analyzer.cache import SessionMetadataCache


class ActionBlocked(RuntimeError):
    pass


class ActionEscalated(RuntimeError):
    pass


class VerifiedConnectionProxy:
    """The DB-call interception point; callers must use this for write-capable access."""

    def __init__(
        self,
        connection: psycopg.Connection,
        pipeline: VerificationPipeline,
        *,
        metadata_cache: SessionMetadataCache | None = None,
    ) -> None:
        self.connection = connection
        self.pipeline = pipeline
        self.metadata_cache = metadata_cache

    def execute(
        self,
        sql_text: str,
        *,
        agent_trace_id: str,
        connection_target: str,
    ) -> int:
        payload = {
            "sql_text": sql_text,
            "agent_trace_id": agent_trace_id,
            "connection_target": connection_target,
        }
        result = self.pipeline.decide(payload)
        if result.decision.decision is Decision.BLOCK:
            raise ActionBlocked(
                f"InvariantGuard blocked trace {agent_trace_id}: "
                f"{result.decision.risk.contributing_invariants}"
            )
        if result.decision.decision is Decision.ESCALATE:
            raise ActionEscalated(
                f"InvariantGuard escalated trace {agent_trace_id}: "
                f"{result.decision.risk.contributing_invariants}"
            )
        try:
            cursor = self.connection.execute(sql_text)
            affected_rows = getattr(cursor, "rowcount", -1)
            self.connection.commit()
        except Exception:
            self.connection.rollback()
            raise
        if self.metadata_cache and any(
            item.op_type in {OperationType.ALTER_TABLE, OperationType.DROP_TABLE}
            for item in result.actions
        ):
            self.metadata_cache.invalidate_schema(connection_target)
        return int(affected_rows)
