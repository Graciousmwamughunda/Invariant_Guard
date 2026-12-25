from __future__ import annotations

from dataclasses import dataclass
from time import monotonic

from invariantguard.ir.metadata import SchemaSnapshot
from invariantguard.verifier.static_analyzer.statistics import StatisticsSnapshot


@dataclass(slots=True)
class _TimedStatistics:
    value: StatisticsSnapshot
    loaded_at: float


class SessionMetadataCache:
    """Schema facts are explicit-invalidated; cardinality statistics use a TTL."""

    def __init__(self, statistics_ttl_seconds: float = 60.0) -> None:
        if statistics_ttl_seconds <= 0:
            raise ValueError("statistics_ttl_seconds must be positive")
        self.statistics_ttl_seconds = statistics_ttl_seconds
        self._schemas: dict[str, SchemaSnapshot] = {}
        self._statistics: dict[str, _TimedStatistics] = {}

    def get_schema(self, connection_target: str) -> SchemaSnapshot | None:
        return self._schemas.get(connection_target)

    def put_schema(self, connection_target: str, value: SchemaSnapshot) -> None:
        self._schemas[connection_target] = value

    def invalidate_schema(self, connection_target: str) -> None:
        self._schemas.pop(connection_target, None)
        self._statistics.pop(connection_target, None)

    def get_statistics(self, connection_target: str) -> StatisticsSnapshot | None:
        timed = self._statistics.get(connection_target)
        if timed is None:
            return None
        if monotonic() - timed.loaded_at > self.statistics_ttl_seconds:
            self._statistics.pop(connection_target, None)
            return None
        return timed.value

    def put_statistics(self, connection_target: str, value: StatisticsSnapshot) -> None:
        self._statistics[connection_target] = _TimedStatistics(value, monotonic())

