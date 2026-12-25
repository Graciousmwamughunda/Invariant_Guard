from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Protocol

from invariantguard.models import RawAction


class MalformedActionError(ValueError):
    """Raised when a tool-call payload cannot become a verifiable SQL action."""


class ActionAdapter(Protocol):
    def extract(self, payload: Any) -> RawAction: ...


class GenericAdapter:
    """Normalize a generic SQL tool payload without compiling ORM syntax itself."""

    def extract(self, payload: Any) -> RawAction:
        if isinstance(payload, RawAction):
            return payload
        if not isinstance(payload, Mapping):
            raise MalformedActionError("tool payload must be a mapping or RawAction")

        sql = payload.get("sql_text", payload.get("sql", payload.get("query")))
        if sql is None and "compiled_sql" in payload:
            sql = payload["compiled_sql"]
        if not isinstance(sql, str) or not sql.strip():
            raise MalformedActionError(
                "payload must contain non-empty sql_text/sql/query or ORM-compiled compiled_sql"
            )

        target = payload.get("connection_target", payload.get("database_url"))
        trace_id = payload.get("agent_trace_id", payload.get("trace_id"))
        if not isinstance(target, str) or not target.strip():
            raise MalformedActionError("payload must contain connection_target")
        if not isinstance(trace_id, str) or not trace_id.strip():
            raise MalformedActionError("payload must contain agent_trace_id")
        return RawAction(sql, target, trace_id)


class LangGraphAdapter:
    """Concrete adapter for LangGraph-style tool calls."""

    def extract(self, payload: Any) -> RawAction:
        if not isinstance(payload, Mapping):
            raise MalformedActionError("LangGraph tool call must be a mapping")
        args = payload.get("args")
        if not isinstance(args, Mapping):
            raise MalformedActionError("LangGraph tool call must include mapping-valued args")
        normalized = {
            "sql_text": args.get("sql", args.get("query")),
            "connection_target": args.get(
                "connection_target", payload.get("connection_target")
            ),
            "agent_trace_id": payload.get("id", payload.get("agent_trace_id")),
        }
        return GenericAdapter().extract(normalized)

