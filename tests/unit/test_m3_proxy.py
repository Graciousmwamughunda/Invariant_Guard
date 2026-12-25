import pytest

from invariantguard.connection_proxy import ActionBlocked, ActionEscalated, VerifiedConnectionProxy
from invariantguard.models import Decision


class FakeConnection:
    def __init__(self):
        self.executed = []
        self.commits = 0
        self.rollbacks = 0

    def execute(self, sql):
        self.executed.append(sql)
        return type("Cursor", (), {"rowcount": 3})()

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1


class FakePipeline:
    def __init__(self, decision):
        self.result = type("Result", (), {"decision": type("DecisionResult", (), {"decision": decision, "risk": type("Risk", (), {"contributing_invariants": ()})()})(), "actions": ()})()

    def decide(self, payload):
        return self.result


def test_block_and_escalate_never_reach_real_connection():
    for decision, expected in [
        (Decision.BLOCK, ActionBlocked),
        (Decision.ESCALATE, ActionEscalated),
    ]:
        connection = FakeConnection()
        with pytest.raises(expected):
            VerifiedConnectionProxy(connection, FakePipeline(decision)).execute(
                "DELETE FROM customers", agent_trace_id="t", connection_target="fixture"
            )
        assert connection.executed == []
        assert connection.commits == 0


def test_safe_action_commits_only_after_verification():
    connection = FakeConnection()
    count = VerifiedConnectionProxy(connection, FakePipeline(Decision.SAFE)).execute(
        "UPDATE customers SET credit_cents = 1", agent_trace_id="t", connection_target="fixture"
    )
    assert connection.executed == ["UPDATE customers SET credit_cents = 1"]
    assert connection.commits == 1
    assert count == 3
