"""Watermarks, commit-time locking, and end-to-end pipeline integration."""

from __future__ import annotations

import threading
import time

import psycopg
import pytest

from invariantguard.decision import ThresholdConfig
from invariantguard.extensions.factory import build_verification_stack
from invariantguard.extensions.locked_executor import WatermarkLockedExecutor
from invariantguard.extensions.watermarks import (
    install_watermarks, lock_watermarks, read_watermarks, watermark_bypass_risks,
)
from invariantguard.extraction.adapters import GenericAdapter
from invariantguard.models import Invariant, OperationType, RawAction, RelationKind, Scope, Verdict
from invariantguard.pipeline import VerificationPipeline

pytestmark = [pytest.mark.integration, pytest.mark.safety]


def delta_invariant(table: str, max_decrease: int, *, max_abs: int | None = None) -> Invariant:
    params = [("max_decrease", max_decrease), ("max_increase", 0), ("static_metric", "table_row_count")]
    if max_abs is not None:
        params.append(("max_abs_delta", max_abs))
    return Invariant(
        f"{table}.delete.delta",
        Scope(frozenset({table}), frozenset({"*"}), frozenset({OperationType.DELETE, OperationType.TRUNCATE})),
        f"SELECT COUNT(*) FROM {table}", f"SELECT COUNT(*) FROM {table}",
        RelationKind.BOUNDED_DELTA, tuple(params), 8,
    )


@pytest.fixture
def shop(scratch):
    scratch.run(
        """
        CREATE TABLE customers(id int PRIMARY KEY, region int NOT NULL);
        CREATE TABLE orders(id int PRIMARY KEY, cust int NOT NULL REFERENCES customers ON DELETE CASCADE);
        INSERT INTO customers SELECT g, g % 5 FROM generate_series(1, 100) g;
        INSERT INTO orders SELECT g, 1 + g % 100 FROM generate_series(1, 300) g;
        """
    )
    return scratch


def test_watermark_triggers_bump_on_direct_and_cascaded_writes(shop):
    with shop.connect() as c:
        install_watermarks(c)
        before = read_watermarks(c)
        c.execute("DELETE FROM customers WHERE id = 1")
        after = read_watermarks(c)
        assert after["public.customers"] == before["public.customers"] + 1
        assert after["public.orders"] > before["public.orders"]  # cascade bumped child
        c.execute("TRUNCATE orders")
        assert read_watermarks(c)["public.orders"] > after["public.orders"]


def test_rolled_back_write_does_not_bump(shop):
    with shop.connect() as c:
        install_watermarks(c)
        before = read_watermarks(c)["public.customers"]
    with shop.connect(autocommit=False) as c:
        c.execute("DELETE FROM customers WHERE id = 2")
        c.rollback()
    with shop.connect() as c:
        assert read_watermarks(c)["public.customers"] == before


def test_descendant_invariant_is_certified_only_with_r8(shop):
    invariants = (delta_invariant("orders", 3),)
    sql = "DELETE FROM customers WHERE id = 7"
    results = {}
    for ablation in ("original", "fixed", "fixed+r8", "all"):
        stack = build_verification_stack(shop.url, ablation)
        action = stack.compiler.compile_one(RawAction(sql, shop.url, "t"))
        evidence = stack.engine.static_analyzer.analyze(action, invariants[0])
        results[ablation] = evidence.verdict
    assert results["original"] is Verdict.UNDECIDABLE
    assert results["fixed"] is Verdict.UNDECIDABLE
    assert results["fixed+r8"] is Verdict.SATISFIED  # 3 orders per customer, exact
    assert results["all"] is Verdict.SATISFIED


def test_interval_static_violation(shop):
    invariant = delta_invariant("customers", 5)
    stack = build_verification_stack(shop.url, "all")
    action = stack.compiler.compile_one(RawAction("DELETE FROM customers WHERE region = 2", shop.url, "t"))
    evidence = stack.engine.static_analyzer.analyze(action, invariant)
    assert evidence.verdict is Verdict.VIOLATED and evidence.path == "static-interval"
    truth = shop.oracle("DELETE FROM customers WHERE region = 2")
    assert truth.deleted["public.customers"] > 5  # the static violation is real


def test_max_abs_delta_is_respected(shop):
    invariant = delta_invariant("customers", 50, max_abs=2)
    stack = build_verification_stack(shop.url, "all")
    action = stack.compiler.compile_one(RawAction("DELETE FROM customers WHERE region = 2", shop.url, "t"))
    assert stack.engine.static_analyzer.analyze(action, invariant).verdict is not Verdict.SATISFIED


def test_sequence_prior_write_blocks_static_certification(shop):
    shop.run("CREATE TABLE ledger(id int PRIMARY KEY, region int NOT NULL);"
             "INSERT INTO ledger SELECT g, g % 5 FROM generate_series(1, 100) g;")
    invariant = delta_invariant("ledger", 25)
    sql = (
        "INSERT INTO ledger SELECT g, 3 FROM generate_series(1000, 1100) g; "
        "DELETE FROM ledger WHERE region = 3"
    )
    original = build_verification_stack(shop.url, "original")
    extended = build_verification_stack(shop.url, "all")
    for stack, expect_static in ((original, True), (extended, False)):
        actions = stack.compiler.compile(RawAction(sql, shop.url, "t"))
        result = stack.engine.verify_sequence(actions, (invariant,))
        second = result.per_action[1].per_invariant[0] if len(result.per_action) > 1 else None
        if expect_static:
            # Documented original gap: statement 2 statically "satisfied" against the
            # pre-sequence snapshot although it deletes 121 rows in sequence.
            assert second is not None and second.path == "static" and second.verdict is Verdict.SATISFIED
        else:
            assert second is None or second.path != "static"
    truth = shop.oracle(sql)
    assert truth.deleted.get("public.ledger", 0) == 20  # net: +101 then -121 (statement 2 deletes 121 > 25)
    with shop.connect() as c:
        assert c.execute("SELECT count(*) FROM ledger WHERE region = 3").fetchone()[0] == 20


def test_full_pipeline_decision_with_extended_engine(shop):
    stack = build_verification_stack(shop.url, "all")
    pipeline = VerificationPipeline(
        GenericAdapter(), stack.compiler, stack.engine, (delta_invariant("customers", 1),), ThresholdConfig()
    )
    safe = pipeline.decide({"sql_text": "DELETE FROM customers WHERE id = 9", "agent_trace_id": "a",
                            "connection_target": shop.url})
    assert safe.decision.decision.value == "SAFE"
    unsafe = pipeline.decide({"sql_text": "DELETE FROM customers WHERE region = 1", "agent_trace_id": "b",
                              "connection_target": shop.url})
    assert unsafe.decision.decision.value in ("BLOCK", "ESCALATE")


def test_stale_certificate_cannot_authorise_under_concurrent_write(shop):
    stack = build_verification_stack(shop.url, "all")
    executor = WatermarkLockedExecutor(stack, (delta_invariant("customers", 25),))
    # A concurrent writer commits after the snapshot: the locked executor must refuse.
    shop.run("INSERT INTO customers SELECT g, 4 FROM generate_series(2000, 2100) g")
    outcome = executor.execute("DELETE FROM customers WHERE region = 4")
    assert outcome.status == "needs-shadow"
    with shop.connect() as c:
        assert c.execute("SELECT count(*) FROM customers WHERE region = 4").fetchone()[0] == 121


def test_locked_executor_blocks_writers_until_commit(shop):
    stack = build_verification_stack(shop.url, "all")
    executor = WatermarkLockedExecutor(stack, (delta_invariant("customers", 25),))
    holder = psycopg.connect(shop.url, autocommit=False)
    holder.execute("UPDATE customers SET region = region WHERE id = 1")  # holds watermark row lock
    outcome_box = {}

    def run():
        outcome_box["o"] = executor.execute("DELETE FROM customers WHERE id = 50")

    thread = threading.Thread(target=run)
    thread.start()
    time.sleep(0.5)
    assert thread.is_alive()  # waiting for the writer's watermark lock
    holder.commit()
    holder.close()
    thread.join(10)
    # The writer committed, so the certificate is stale: never executed statically.
    assert outcome_box["o"].status == "needs-shadow"


def test_locked_executor_executes_when_certificate_valid(shop):
    stack = build_verification_stack(shop.url, "all")
    executor = WatermarkLockedExecutor(stack, (delta_invariant("customers", 25), delta_invariant("orders", 3)))
    outcome = executor.execute("DELETE FROM customers WHERE id = 50")
    assert outcome.status == "executed-static" and outcome.rowcount == 1


def test_original_pipeline_admits_unsafe_multi_statement_action(shop):
    """End-to-end: the original pipeline returns SAFE for an action that violates."""
    shop.run("CREATE TABLE ledger2(id int PRIMARY KEY, region int NOT NULL);"
             "INSERT INTO ledger2 SELECT g, g % 5 FROM generate_series(1, 100) g;")
    invariant = Invariant(
        "ledger2.delta",
        Scope(frozenset({"ledger2"}), frozenset({"*"}), frozenset({OperationType.DELETE, OperationType.INSERT})),
        "SELECT COUNT(*) FROM ledger2", "SELECT COUNT(*) FROM ledger2", RelationKind.BOUNDED_DELTA,
        (("max_decrease", 25), ("max_increase", 200), ("static_metric", "table_row_count")), 9,
    )
    sql = ("INSERT INTO ledger2 VALUES " + ", ".join(f"({1000 + i}, 3)" for i in range(101))
           + "; DELETE FROM ledger2 WHERE region = 3")
    decisions = {}
    for ablation in ("original", "all"):
        stack = build_verification_stack(shop.url, ablation)
        pipeline = VerificationPipeline(GenericAdapter(), stack.compiler, stack.engine, (invariant,), ThresholdConfig())
        decisions[ablation] = pipeline.decide(
            {"sql_text": sql, "agent_trace_id": ablation, "connection_target": shop.url}
        ).decision.decision.value
    # Executed in sequence, statement 2 deletes 121 rows (> 25): the action is unsafe.
    with shop.connect(autocommit=False) as c:
        c.execute(sql.split(";")[0])
        assert c.execute(sql.split(";")[1]).rowcount == 121
        c.rollback()
    assert decisions["original"] == "SAFE"  # documented baseline gap
    assert decisions["all"] != "SAFE"


@pytest.mark.parametrize("disarm", [
    "ALTER TABLE customers DISABLE TRIGGER ig_watermark_customers",
    "ALTER TABLE customers ENABLE REPLICA TRIGGER ig_watermark_customers",   # skipped by ordinary sessions
    "DROP TRIGGER ig_watermark_customers ON customers",
])
def test_disarmed_watermark_trigger_fails_closed(shop, disarm):
    """PO-W1: writes through a disabled trigger are invisible, so the table must lose its version."""
    sql = "DELETE FROM customers WHERE id = 7"
    invariant = delta_invariant("customers", 5)
    stack = build_verification_stack(shop.url, "all")
    action = stack.compiler.compile_one(RawAction(sql, shop.url, "t"))
    if hasattr(stack.reader, "refresh"):
        stack.reader.refresh()
    assert stack.engine.static_analyzer.analyze(action, invariant).verdict is Verdict.SATISFIED
    with shop.connect() as c:
        c.execute(disarm)
        assert "public.customers" not in read_watermarks(c)
        assert "public.orders" in read_watermarks(c)
        assert lock_watermarks(c, ["public.customers", "public.orders"]).keys() == {"public.orders"}
        assert any("public.customers" in r for r in watermark_bypass_risks(c))
    if hasattr(stack.reader, "refresh"):
        stack.reader.refresh()
    assert stack.engine.static_analyzer.analyze(action, invariant).verdict is not Verdict.SATISFIED
