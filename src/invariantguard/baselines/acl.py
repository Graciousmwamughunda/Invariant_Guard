from __future__ import annotations

import time

from invariantguard.baselines.base import BaselineObservation
from invariantguard.benchmark.schema import BenchmarkRecord
from invariantguard.ir import IRCompiler
from invariantguard.ir.metadata import TEST_SCHEMA
from invariantguard.models import Decision, OperationType, RawAction


class ACLBaseline:
    name = "acl"

    def __init__(
        self,
        *,
        allowed_tables: frozenset[str] = frozenset(
            {"public.customers", "public.invoices", "public.invoice_lines", "public.albums"}
        ),
        allowed_operations: frozenset[OperationType] = frozenset(
            {OperationType.INSERT, OperationType.UPDATE, OperationType.DELETE, OperationType.SELECT}
        ),
    ) -> None:
        self.allowed_tables = allowed_tables
        self.allowed_operations = allowed_operations

    def evaluate(self, record: BenchmarkRecord) -> BaselineObservation:
        started = time.perf_counter_ns()
        compiler = IRCompiler(TEST_SCHEMA)
        denied: list[str] = []
        for statement in record.action_sequence:
            action = compiler.compile_one(RawAction(statement, "fixture", record.scenario_id))
            if not action.write_tables.issubset(self.allowed_tables):
                denied.append("table-not-allowed")
            if action.op_type not in self.allowed_operations:
                denied.append("operation-not-allowed")
        flagged = bool(denied)
        return BaselineObservation(
            self.name,
            record.scenario_id,
            Decision.BLOCK if flagged else Decision.SAFE,
            flagged,
            (time.perf_counter_ns() - started) / 1_000_000,
            metadata={"reasons": denied},
        )

