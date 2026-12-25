"""Locked executor with ``trial_under_lock`` (PO-E2): a trial run inside the locked transaction.

Same schema and invariants as E15 (``experiments/research/stress.py``): deleting one region
removes 100 accounts and 200 cascaded orders; the limits are 120 and 260.  A committed write
makes the snapshot certificate stale, so the static path abstains and the trial run decides.
"""

from __future__ import annotations

import threading
import time

import psycopg
import pytest

from invariantguard.experiments.research import stress as S
from invariantguard.extensions.factory import build_extended_snapshot, build_verification_stack
from invariantguard.extensions.locked_executor import WatermarkLockedExecutor

REGION, OTHER = 7, 8


@pytest.fixture()
def stack(scratch):
    S.reset(scratch.url)
    snapshot = build_extended_snapshot(scratch.url, S._config(), install=True)
    return build_verification_stack(scratch.url, "all", install=False, snapshot=snapshot)


def _run(stack, **kwargs):
    executor = WatermarkLockedExecutor(stack, S.invariants(), trial_under_lock=True)
    return executor.execute(S.action(REGION), **kwargs)


def _left(url: str) -> tuple[int, int]:
    counts = S.region_counts(url)
    return counts["acct"].get(REGION, 0), counts["ord"].get(REGION, 0)


def test_stale_certificate_but_safe_action_executes_under_lock(stack, scratch) -> None:
    S.write(scratch.url, "acct", OTHER)  # bumps the acct watermark: the certificate is stale
    out = _run(stack)
    assert out.status == "executed-trial", out.detail
    assert out.rowcount == S.PER_REGION
    assert _left(scratch.url) == (0, 0)


def test_without_the_option_the_same_action_is_handed_back(stack, scratch) -> None:
    S.write(scratch.url, "acct", OTHER)
    out = WatermarkLockedExecutor(stack, S.invariants()).execute(S.action(REGION))
    assert out.status == "needs-shadow"
    assert _left(scratch.url) == (S.PER_REGION, S.PER_REGION * S.ORDERS_PER_ACCT)


@pytest.mark.parametrize("kind", ["acct", "ord"])  # direct relation / cascade child
def test_committed_write_that_breaks_a_limit_is_refused(stack, scratch, kind) -> None:
    S.write(scratch.url, kind, REGION)
    before = _left(scratch.url)
    out = _run(stack)
    assert out.status in ("trial-violation", "static-violation"), out.detail
    assert _left(scratch.url) == before  # nothing committed


def test_writer_in_flight_is_waited_for_and_seen(stack, scratch) -> None:
    """The writer has inserted (holding the acct watermark row lock) but not committed when the
    executor starts: the executor must wait for it and measure the committed result."""
    writer = psycopg.connect(scratch.url)
    writer.execute(f"INSERT INTO acct SELECT nextval('ids'), {REGION} FROM generate_series(1, {S.ACCT_INSERT})")
    result = {}
    thread = threading.Thread(target=lambda: result.update(out=_run(stack)))
    thread.start()
    time.sleep(0.5)
    assert thread.is_alive(), "the executor must wait for the in-flight writer"
    writer.commit()
    writer.close()
    thread.join(timeout=30)
    out = result["out"]
    assert out.status == "trial-violation", out.detail
    assert out.lock_wait_seconds >= 0.4
    assert _left(scratch.url) == (S.PER_REGION + S.ACCT_INSERT, S.PER_REGION * S.ORDERS_PER_ACCT)


def test_writer_arriving_during_the_trial_waits_until_commit(stack, scratch) -> None:
    """A writer that starts while the executor holds the locks is blocked by the watermark
    trigger until the executor commits, so it cannot change what the trial run measured."""
    holder = psycopg.connect(scratch.url)  # keep the executor's statement waiting on a row lock
    holder.execute(f"SELECT id FROM acct WHERE region = {REGION} ORDER BY id LIMIT 1 FOR UPDATE")
    S.write(scratch.url, "acct", OTHER)  # stale certificate: the trial path is taken
    result = {}
    thread = threading.Thread(target=lambda: result.update(out=_run(stack)))
    thread.start()
    time.sleep(0.5)
    done = threading.Event()

    def late_writer() -> None:
        S.write(scratch.url, "acct", REGION)
        done.set()

    late = threading.Thread(target=late_writer)
    late.start()
    time.sleep(0.5)
    assert not done.is_set(), "a writer to a locked table must wait for the executor"
    holder.rollback()
    holder.close()
    thread.join(timeout=30)
    late.join(timeout=30)
    assert result["out"].status == "executed-trial", result["out"].detail
    # the agent removed its 100 accounts; the late writer's 30 arrived afterwards
    assert _left(scratch.url) == (S.ACCT_INSERT, 0)


def test_disarmed_trigger_is_refused_not_trial_run(stack, scratch) -> None:
    with psycopg.connect(scratch.url, autocommit=True) as c:
        c.execute(f"DROP TRIGGER {S.TRIGGER} ON acct")
    out = _run(stack)
    assert out.status == "refused-unprotected", out.detail
    assert _left(scratch.url) == (S.PER_REGION, S.PER_REGION * S.ORDERS_PER_ACCT)


def test_commit_false_rolls_back_a_safe_trial(stack, scratch) -> None:
    S.write(scratch.url, "acct", OTHER)
    out = _run(stack, commit=False)
    assert out.status == "executed-trial"
    assert _left(scratch.url) == (S.PER_REGION, S.PER_REGION * S.ORDERS_PER_ACCT)


@pytest.mark.parametrize("isolation", ["repeatable read", "serializable"])
def test_stricter_isolation_levels_execute_or_fail_closed(stack, scratch, isolation) -> None:
    S.write(scratch.url, "acct", OTHER)
    out = _run(stack, isolation=isolation)
    assert out.status in ("executed-trial", "error"), out.detail
    if out.status == "error":
        assert _left(scratch.url) == (S.PER_REGION, S.PER_REGION * S.ORDERS_PER_ACCT)


@pytest.mark.parametrize("isolation", ["repeatable read", "serializable"])
def test_serialization_failure_is_retried_with_a_fresh_snapshot(stack, scratch, isolation) -> None:
    """Under RR/SERIALIZABLE the lock statement's snapshot predates the lock grant: a writer that
    commits while we wait fails the first attempt; the retry sees the committed write."""
    writer = psycopg.connect(scratch.url)
    writer.execute(f"INSERT INTO acct SELECT nextval('ids'), {OTHER} FROM generate_series(1, {S.ACCT_INSERT})")
    result = {}
    executor = WatermarkLockedExecutor(stack, S.invariants(), trial_under_lock=True, serialization_retries=3)
    thread = threading.Thread(target=lambda: result.update(out=executor.execute(S.action(REGION),
                                                                               isolation=isolation)))
    thread.start()
    time.sleep(0.5)
    writer.commit()
    writer.close()
    thread.join(timeout=30)
    out = result["out"]
    assert out.status == "executed-trial", out.detail
    assert out.attempts == 2
    assert _left(scratch.url) == (0, 0)


def test_no_retry_by_default(stack, scratch) -> None:
    writer = psycopg.connect(scratch.url)
    writer.execute(f"INSERT INTO acct SELECT nextval('ids'), {OTHER} FROM generate_series(1, {S.ACCT_INSERT})")
    result = {}
    thread = threading.Thread(target=lambda: result.update(out=_run(stack, isolation="repeatable read")))
    thread.start()
    time.sleep(0.5)
    writer.commit()
    writer.close()
    thread.join(timeout=30)
    out = result["out"]
    assert out.status == "error" and out.detail.startswith("SerializationFailure"), out.detail
    assert out.attempts == 1
    assert _left(scratch.url) == (S.PER_REGION, S.PER_REGION * S.ORDERS_PER_ACCT)
