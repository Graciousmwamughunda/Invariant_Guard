import json
import time
from pathlib import Path

from invariantguard.logging.audit import DecisionLogger, decision_record
from invariantguard.models import (
    ActionIR,
    Decision,
    DecisionResult,
    InvariantEvidence,
    OperationType,
    OverallVerdict,
    PredicateClass,
    RawAction,
    RiskResult,
    VerificationResult,
    Verdict,
)


def result() -> DecisionResult:
    verification = VerificationResult(
        (InvariantEvidence("inv", Verdict.SATISFIED, "static"),),
        OverallVerdict.SAFE,
    )
    return DecisionResult(
        Decision.SAFE, verification, RiskResult(0, ()), "trace-1"
    )


def action() -> ActionIR:
    return ActionIR(
        OperationType.UPDATE,
        "public.customers",
        frozenset({"credit_cents"}),
        PredicateClass.EQUALITY_UNIQUE,
        frozenset(),
        "UPDATE customers SET credit_cents = 1 WHERE customer_id = 1",
        frozenset({"public.customers"}),
    )


def test_logger_appends_structured_record(tmp_path: Path) -> None:
    path = tmp_path / "decisions.jsonl"
    logger = DecisionLogger(path)
    record = decision_record(
        RawAction("UPDATE customers SET credit_cents = 1", "fixture", "trace-1"),
        (action(),),
        result(),
    )
    logger.log(record)
    logger.close()
    lines = path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    assert json.loads(lines[0])["decision"] == "SAFE"


def test_connection_password_is_redacted_from_audit_record() -> None:
    record = decision_record(
        RawAction(
            "UPDATE customers SET credit_cents = 1",
            "postgresql://user:secret@db.example:5432/app",
            "trace-1",
        ),
        (action(),),
        result(),
    )
    assert "secret" not in record["connection_target"]
    assert "***" in record["connection_target"]


def test_logger_failure_alerts_without_raising(tmp_path: Path) -> None:
    alerts: list[str] = []
    bad_parent = tmp_path / "a-file"
    bad_parent.write_text("not a directory", encoding="utf-8")
    logger = DecisionLogger(bad_parent / "decisions.jsonl", alert=alerts.append)
    logger.log({"record": 1})
    logger.close()
    assert alerts
