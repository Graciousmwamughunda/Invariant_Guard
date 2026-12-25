import pytest

from invariantguard.extraction.adapters import (
    GenericAdapter,
    LangGraphAdapter,
    MalformedActionError,
)


def test_generic_adapter_normalizes_payload() -> None:
    action = GenericAdapter().extract(
        {
            "sql": "UPDATE customers SET credit_cents = 1 WHERE customer_id = 1",
            "connection_target": "fixture",
            "trace_id": "trace-1",
        }
    )
    assert action.agent_trace_id == "trace-1"
    assert action.sql_text.startswith("UPDATE")


def test_langgraph_adapter_extracts_tool_args() -> None:
    action = LangGraphAdapter().extract(
        {
            "id": "call-1",
            "connection_target": "fixture",
            "args": {"query": "DELETE FROM customers WHERE customer_id = 4"},
        }
    )
    assert action.agent_trace_id == "call-1"


@pytest.mark.parametrize("payload", [{}, {"sql": ""}, "not-a-mapping"])
def test_malformed_payload_fails_closed(payload: object) -> None:
    with pytest.raises(MalformedActionError):
        GenericAdapter().extract(payload)

