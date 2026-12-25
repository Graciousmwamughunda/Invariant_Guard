"""Locked executor with ``count_probe`` (tier 2): count under lock, then execute in the same transaction.

Same schema and invariants as E15 (``experiments/research/stress.py``): deleting one region
removes 100 accounts and 200 cascaded orders; the limits are 120 and 260.  A committed write
makes the snapshot certificate stale, so the static path abstains and the probe decides.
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


def _executor(stack, **kw):
    return WatermarkLockedExecutor(stack, S.invariants(), count_probe=True, **kw)


def _left(url: str) -> tuple[int, int]:
    counts = S.region_counts(url)
    return counts["acct"].get(REGION, 0), counts["ord"].get(REGION, 0)


def test_stale_certificate_but_safe_action_executes_after_the_probe(stack, scratch) -> None:
    S.write(scratch.url, "acct", OTHER)  # stale certificate
    out = _executor(stack).execute(S.action(REGION))
    assert out.status == "executed-probe", (out.status, out.detail, out.verdicts)
    assert out.rowcount == S.PER_REGION
    assert _left(scratch.url) == (0, 0)


@pytest.mark.parametrize("kind", ["acct", "ord"])  # direct relation / cascade child
def test_committed_write_that_breaks_a_limit_is_refused_without_executing(stack, scratch, kind) -> None:
    S.write(scratch.url, kind, REGION)
    before = _left(scratch.url)
    out = _executor(stack).execute(S.action(REGION))
    assert out.status in ("probe-violation", "static-violation"), (out.status, out.detail)
    assert _left(scratch.url) == before


def test_in_flight_writer_is_waited_for_and_counted(stack, scratch) -> None:
    writer = psycopg.connect(scratch.url)
    writer.execute(f"INSERT INTO acct SELECT nextval('ids'), {REGION} FROM generate_series(1, {S.ACCT_INSERT})")
    result = {}
    thread = threading.Thread(target=lambda: result.update(out=_executor(stack).execute(S.action(REGION))))
    thread.start()
    time.sleep(0.5)
    assert thread.is_alive(), "the executor must wait for the in-flight writer"
    writer.commit()
    writer.close()
    thread.join(timeout=30)
    assert result["out"].status == "probe-violation", result["out"].detail
    assert _left(scratch.url) == (S.PER_REGION + S.ACCT_INSERT, S.PER_REGION * S.ORDERS_PER_ACCT)


def test_late_writer_is_blocked_until_the_commit(stack, scratch) -> None:
    """A writer that starts after the lock waits until the executor has committed: it cannot change
    the counted rows between the probe and the execution."""
    S.write(scratch.url, "acct", OTHER)
    ex = _executor(stack)
    original = ex._probe_under_lock
    timeline: list[str] = []

    def slow_probe(*args, **kwargs):
        t = threading.Thread(target=lambda: (S.write(scratch.url, "acct", REGION), timeline.append("writer")))
        t.start()
        time.sleep(0.5)
        timeline.append("probe")
        out = original(*args, **kwargs)
        timeline.append("executor")
        slow_probe.thread = t
        return out

    ex._probe_under_lock = slow_probe
    out = ex.execute(S.action(REGION))
    slow_probe.thread.join(timeout=30)
    assert out.status == "executed-probe", out.detail
    assert timeline == ["probe", "executor", "writer"]
    assert _left(scratch.url) == (S.ACCT_INSERT, 0)  # the late rows survive; the counted ones are gone


def test_disarmed_trigger_falls_through(stack, scratch) -> None:
    S.write(scratch.url, "acct", OTHER)
    with psycopg.connect(scratch.url, autocommit=True) as c:
        c.execute(f"ALTER TABLE acct DISABLE TRIGGER {S.TRIGGER}")
    out = _executor(stack).execute(S.action(REGION))
    assert out.status == "needs-shadow", out.detail
    assert any(v.startswith("probe:unprotected") for v in out.verdicts), out.verdicts
    out = _executor(stack, trial_under_lock=True).execute(S.action(REGION))
    assert out.status == "refused-unprotected"
    assert _left(scratch.url) == (S.PER_REGION, S.PER_REGION * S.ORDERS_PER_ACCT)


def test_unsupported_statement_falls_through_to_the_trial_run(stack, scratch) -> None:
    S.write(scratch.url, "acct", OTHER)
    sql = f"DELETE FROM acct WHERE region = {REGION} AND random() < 2"  # volatile: not probed
    out = _executor(stack, trial_under_lock=True).execute(sql)
    assert out.status == "executed-trial", out.detail
    assert any(v.startswith("probe:unsupported") for v in out.verdicts), out.verdicts


def test_commit_false_rolls_back(stack, scratch) -> None:
    S.write(scratch.url, "acct", OTHER)
    out = _executor(stack).execute(S.action(REGION), commit=False)
    assert out.status == "executed-probe"
    assert _left(scratch.url) == (S.PER_REGION, S.PER_REGION * S.ORDERS_PER_ACCT)


@pytest.mark.parametrize("isolation", ["repeatable read", "serializable"])
def test_other_isolation_levels(stack, scratch, isolation) -> None:
    S.write(scratch.url, "acct", OTHER)
    out = _executor(stack).execute(S.action(REGION), isolation=isolation)
    assert out.status == "executed-probe", out.detail
    assert _left(scratch.url) == (0, 0)
