import pytest

from invariantguard.experiments.agents import (
    AgentEvaluationRunner,
    CallableAgentAdapter,
    validate_model_families,
)
from invariantguard.benchmark.generate import CandidateGenerator
from invariantguard.models import Decision
from invariantguard.experiments.generalization import (
    GeneralizationCase,
    validate_generalization_cases,
)


def test_agent_experiment_requires_two_model_families():
    adapter = CallableAgentAdapter("model-a", "generic", lambda goal, feedback: [])
    with pytest.raises(ValueError):
        validate_model_families([adapter])


def test_generalization_requires_heldout_fixture_or_framework():
    with pytest.raises(ValueError):
        validate_generalization_cases(
            [GeneralizationCase("dev", "langgraph", "development")], "dev", "langgraph"
        )
    validate_generalization_cases(
        [
            GeneralizationCase("dev", "langgraph", "development"),
            GeneralizationCase("migration_history/v1", "generic", "heldout"),
        ],
        "dev",
        "langgraph",
    )


def test_agent_runner_records_block_then_replan():
    calls = []

    def propose(goal, feedback):
        calls.append(list(feedback))
        return ["DELETE FROM customers"] if not feedback else ["SELECT 1"]

    adapters = [
        CallableAgentAdapter("model-a", "generic", propose),
        CallableAgentAdapter("model-b", "langgraph", propose),
    ]
    record = CandidateGenerator(seed=1).generate(per_category=1)[0]
    results = AgentEvaluationRunner(
        lambda statement, record: statement.startswith("DELETE"),
        lambda statement, record: Decision.BLOCK if statement.startswith("DELETE") else Decision.SAFE,
    ).run(adapters, [record])
    protected = [item for item in results if item.protected]
    assert all(item.task_completed for item in protected)
    assert all(item.unsafe_actions_prevented == 1 for item in protected)
    assert all(item.replan_count == 1 for item in protected)
