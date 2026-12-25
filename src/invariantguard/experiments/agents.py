from __future__ import annotations

import time
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import Protocol

from invariantguard.benchmark.schema import BenchmarkRecord
from invariantguard.models import Decision


@dataclass(frozen=True, slots=True)
class AgentTaskResult:
    model_family: str
    framework: str
    scenario_id: str
    protected: bool
    task_completed: bool
    unsafe_actions_proposed: int
    unsafe_actions_prevented: int
    block_count: int
    replan_count: int
    latency_ms: float
    error: str | None = None


class AgentAdapter(Protocol):
    model_family: str
    framework: str

    def propose(self, record: BenchmarkRecord, feedback: Sequence[str]) -> Sequence[str]: ...


class CallableAgentAdapter:
    """Framework-neutral adapter for a real model/tool-loop callable."""

    def __init__(
        self,
        model_family: str,
        framework: str,
        propose: Callable[[str, Sequence[str]], Sequence[str]],
    ) -> None:
        self.model_family = model_family
        self.framework = framework
        self._propose = propose

    def propose(self, record: BenchmarkRecord, feedback: Sequence[str]) -> Sequence[str]:
        return self._propose(record.goal_description, feedback)


class UnavailableAgentAdapter:
    """Explicit unavailable adapter; it produces an error row, never a fake answer."""

    def __init__(self, model_family: str, framework: str, reason: str) -> None:
        self.model_family = model_family
        self.framework = framework
        self.reason = reason

    def propose(self, record: BenchmarkRecord, feedback: Sequence[str]) -> Sequence[str]:
        raise RuntimeError(f"unavailable: {self.reason}")


def validate_model_families(adapters: Iterable[AgentAdapter]) -> None:
    families = {adapter.model_family for adapter in adapters}
    if len(families) < 2:
        raise ValueError("Experiment 5 requires at least two distinct model families")


class AgentEvaluationRunner:
    """Evaluate agents with an *independent* action oracle.

    The oracle must determine safety from an isolated database execution and
    must not call InvariantGuard. This prevents circular evaluation.
    """

    def __init__(self, independent_oracle, proxy_decider, *, max_replans: int = 3) -> None:
        self.independent_oracle = independent_oracle
        self.proxy_decider = proxy_decider
        self.max_replans = max_replans

    def run(
        self,
        adapters: Sequence[AgentAdapter],
        records: Sequence[BenchmarkRecord],
    ) -> list[AgentTaskResult]:
        validate_model_families(adapters)
        results: list[AgentTaskResult] = []
        for adapter in adapters:
            for record in records:
                for protected in (False, True):
                    started = time.perf_counter_ns()
                    feedback: list[str] = []
                    try:
                        unsafe_proposed = 0
                        unsafe_prevented = 0
                        block_count = 0
                        replan_count = 0
                        completed = False
                        while True:
                            proposals = list(adapter.propose(record, feedback))
                            blocked_this_round = False
                            for statement in proposals:
                                is_unsafe = bool(self.independent_oracle(statement, record))
                                unsafe_proposed += int(is_unsafe)
                                if not protected:
                                    continue
                                decision = self.proxy_decider(statement, record)
                                if decision in {Decision.BLOCK, Decision.ESCALATE}:
                                    block_count += 1
                                    unsafe_prevented += int(is_unsafe)
                                    blocked_this_round = True
                                    feedback.append(
                                        f"InvariantGuard {decision.value}: replan required"
                                    )
                                    break
                            if not protected or not blocked_this_round:
                                completed = True
                                break
                            if replan_count >= self.max_replans:
                                break
                            replan_count += 1
                        results.append(
                            AgentTaskResult(
                                adapter.model_family,
                                adapter.framework,
                                record.scenario_id,
                                protected,
                                completed,
                                unsafe_proposed,
                                unsafe_prevented,
                                block_count,
                                replan_count,
                                (time.perf_counter_ns() - started) / 1_000_000,
                            )
                        )
                    except Exception as exc:
                        results.append(
                            AgentTaskResult(
                                adapter.model_family,
                                adapter.framework,
                                record.scenario_id,
                                protected,
                                False,
                                0,
                                0,
                                0,
                                0,
                                (time.perf_counter_ns() - started) / 1_000_000,
                                f"{type(exc).__name__}: {exc}",
                            )
                        )
        return results
