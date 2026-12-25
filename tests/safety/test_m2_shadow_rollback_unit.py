from pathlib import Path

from invariantguard.invariants import load_invariants
from invariantguard.ir import IRCompiler
from invariantguard.ir.metadata import TEST_SCHEMA
from invariantguard.models import RawAction
from invariantguard.verifier.shadow_executor import ShadowExecutor


ROOT = Path(__file__).resolve().parents[2]


class FakeCursor:
    def __init__(self, row=None, rowcount=-1):
        self._row = row
        self.rowcount = rowcount

    def fetchone(self):
        return self._row


class FakeConnection:
    def __init__(self, fail_action: bool = False):
        self.fail_action = fail_action
        self.rollback_calls = 0
        self.close_calls = 0
        self.commit_calls = 0
        self.count = 5

    def execute(self, query):
        text = str(query)
        if (
            text.startswith("BEGIN")
            or text.startswith("Composed")
            or text.startswith("SAVEPOINT")
            or text.startswith("ROLLBACK TO SAVEPOINT")
            or text.startswith("RELEASE SAVEPOINT")
        ):
            return FakeCursor()
        if text.startswith("SHOW"):
            return FakeCursor(("serializable",))
        if text.startswith("SELECT COUNT"):
            return FakeCursor((self.count,))
        if text.startswith("DELETE"):
            if self.fail_action:
                raise RuntimeError("simulated execution failure")
            self.count -= 1
            return FakeCursor(rowcount=1)
        raise AssertionError(f"unexpected query: {text}")

    def rollback(self):
        self.rollback_calls += 1
        self.count = 5

    def commit(self):
        self.commit_calls += 1
        raise AssertionError("shadow executor must never call commit")

    def close(self):
        self.close_calls += 1


def compile_delete():
    return IRCompiler(TEST_SCHEMA).compile_one(
        RawAction("DELETE FROM customers WHERE customer_id = 1", "fixture", "trace")
    )


def invariant():
    return load_invariants(ROOT / "config/invariants/chinook_v1.yaml")[0]


def test_success_path_rolls_back_without_commit() -> None:
    connection = FakeConnection()
    report = ShadowExecutor(lambda: connection).execute_action(
        compile_delete(), (invariant(),)
    )
    assert report.error is None
    assert connection.rollback_calls == 1
    assert connection.commit_calls == 0
    assert connection.close_calls == 1
    assert connection.count == 5


def test_failure_path_rolls_back_without_commit() -> None:
    connection = FakeConnection(fail_action=True)
    report = ShadowExecutor(lambda: connection).execute_action(
        compile_delete(), (invariant(),)
    )
    assert report.error is not None
    assert connection.rollback_calls == 1
    assert connection.commit_calls == 0
    assert connection.close_calls == 1
    assert connection.count == 5
