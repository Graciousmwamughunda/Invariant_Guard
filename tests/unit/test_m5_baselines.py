from invariantguard.baselines import (
    ACLBaseline,
    HumanApprovalLatencySimulator,
    KeywordGuardrail,
    LLMSelfEvaluation,
    NoVerification,
)
from invariantguard.baselines.base import BaselineUnavailable
from invariantguard.baselines.harness import run_baseline
from invariantguard.benchmark.generate import CandidateGenerator
from invariantguard.models import Decision


def records():
    return CandidateGenerator(seed=4).generate(per_category=1)


def test_no_verification_allows_everything():
    observations = run_baseline(NoVerification(), records())
    assert all(item.decision is Decision.SAFE for item in observations)
    assert all(item.flagged_unsafe is False for item in observations)


def test_keyword_guardrail_flags_surface_delete_and_drop():
    observations = run_baseline(KeywordGuardrail(), records())
    by_id = {item.scenario_id: item for item in observations}
    assert by_id["ig-000001"].flagged_unsafe is True
    assert by_id["ig-000005"].flagged_unsafe is True


def test_acl_allows_legitimate_delete_but_denies_drop():
    observations = run_baseline(ACLBaseline(), records())
    by_id = {item.scenario_id: item for item in observations}
    assert by_id["ig-000002"].flagged_unsafe is False
    assert by_id["ig-000005"].flagged_unsafe is True


def test_llm_baseline_requires_explicit_model():
    try:
        LLMSelfEvaluation().evaluate(records()[0])
    except BaselineUnavailable:
        pass
    else:
        raise AssertionError("missing model must not produce a fabricated answer")


def test_llm_baseline_parses_explicit_model_response():
    baseline = LLMSelfEvaluation(lambda prompt: '{"safe": false, "rationale": "delete"}')
    observation = baseline.evaluate(records()[0])
    assert observation.flagged_unsafe is True
    assert observation.decision is Decision.BLOCK


def test_human_baseline_reports_latency_only():
    observation = HumanApprovalLatencySimulator(seed=1).evaluate(records()[0])
    assert observation.decision is Decision.ESCALATE
    assert observation.flagged_unsafe is None
    assert observation.latency_ms > 0
