from __future__ import annotations

import hashlib
import json
import queue
import sys
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlsplit, urlunsplit

from invariantguard.models import ActionIR, DecisionResult, RawAction


def decision_record(
    raw_action: RawAction,
    actions: tuple[ActionIR, ...],
    result: DecisionResult,
    *,
    error_code: str | None = None,
) -> dict[str, Any]:
    return {
        "record_version": 1,
        "created_at": datetime.now(UTC).isoformat(),
        "trace_id": result.trace_id,
        "sql_sha256": hashlib.sha256(raw_action.sql_text.encode("utf-8")).hexdigest(),
        "sql_text": raw_action.sql_text,
        "connection_target": _redact_connection_target(raw_action.connection_target),
        "actions": [
            {
                "op_type": item.op_type.value,
                "target_table": item.target_table,
                "target_tables": sorted(item.target_tables),
                "write_columns": sorted(item.write_columns),
                "predicate_class": item.predicate_class.value,
                "statement_index": item.statement_index,
            }
            for item in actions
        ],
        "decision": result.decision.value,
        "risk_score": result.risk.score,
        "contributing_invariants": list(result.risk.contributing_invariants),
        "overall_verdict": result.verification.overall.value,
        "per_invariant": [
            {
                "invariant_id": item.invariant_id,
                "verdict": item.verdict.value,
                "path": item.path,
                "explanation": item.explanation,
            }
            for item in result.verification.per_invariant
        ],
        "error_code": error_code,
    }


def _redact_connection_target(target: str) -> str:
    try:
        parsed = urlsplit(target)
        if not parsed.scheme or parsed.password is None:
            return target
        username = parsed.username or ""
        host = parsed.hostname or ""
        port = f":{parsed.port}" if parsed.port else ""
        netloc = f"{username}:***@{host}{port}"
        return urlunsplit((parsed.scheme, netloc, parsed.path, parsed.query, parsed.fragment))
    except ValueError:
        return "<redacted-invalid-connection-target>"


class DecisionLogger:
    """Append-only best-effort logger; a logging failure never changes a decision."""

    _STOP = object()

    def __init__(
        self,
        path: str | Path,
        *,
        alert: Callable[[str], None] | None = None,
        max_queue: int = 10_000,
    ) -> None:
        self.path = Path(path)
        self.alert = alert or (lambda message: print(message, file=sys.stderr))
        self._queue: queue.Queue[object] = queue.Queue(maxsize=max_queue)
        self._closed = False
        self._worker = threading.Thread(target=self._run, name="ig-decision-logger", daemon=True)
        self._worker.start()

    def log(self, record: dict[str, Any]) -> None:
        if self._closed:
            self.alert("InvariantGuard audit logger is closed")
            return
        try:
            self._queue.put_nowait(record)
        except Exception as exc:
            self.alert(f"InvariantGuard audit enqueue failed: {type(exc).__name__}: {exc}")

    def close(self, timeout: float = 5.0) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            self._queue.put(self._STOP, timeout=timeout)
            self._worker.join(timeout=timeout)
        except Exception as exc:
            self.alert(f"InvariantGuard audit logger close failed: {type(exc).__name__}: {exc}")

    def _run(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as stream:
                while True:
                    item = self._queue.get()
                    if item is self._STOP:
                        break
                    stream.write(json.dumps(item, sort_keys=True, default=str) + "\n")
                    stream.flush()
        except Exception as exc:
            self.alert(f"InvariantGuard audit write failed: {type(exc).__name__}: {exc}")
