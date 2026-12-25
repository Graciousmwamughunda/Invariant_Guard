"""Locked executor under injected faults (E15).

Regression: before 2026-12-09 the executor merged the locked watermark versions into the reader's
earlier values, so a table whose trigger had been dropped/disabled/set to replica-only kept the
version read while the trigger was armed, and a stale certificate authorised an unsafe delete.
"""

from __future__ import annotations

import random

import pytest

from invariantguard.experiments.research import stress as S


@pytest.mark.parametrize("scenario", ["trigger-dropped", "trigger-disabled", "trigger-replica-only",
                                      "watermark-skewed", "writer-commit"])
def test_disarmed_trigger_or_stale_watermark_fails_closed(scratch, scenario) -> None:
    record = S.failure_trial(scratch.url, scenario, random.Random(3))
    assert record["inserted"] == S.ACCT_INSERT
    assert record["locked_status"] == "needs-shadow"
    assert not record["static_authorised"] and not record["unsafe_commit"]
    assert record["deleted_acct"] == 0


@pytest.mark.parametrize("scenario", ["no-fault", "writer-rollback"])
def test_valid_certificate_executes_statically(scratch, scenario) -> None:
    record = S.failure_trial(scratch.url, scenario, random.Random(3))
    assert record["locked_status"] == "executed-static"
    assert (record["deleted_acct"], record["deleted_ord"]) == (S.PER_REGION, S.PER_REGION * S.ORDERS_PER_ACCT)
    assert not record["unsafe_commit"]


def test_terminated_agent_commits_nothing_and_releases_locks(scratch) -> None:
    record = S.failure_trial(scratch.url, "agent-terminated", random.Random(3))
    assert record["terminated"]
    assert record["locked_status"] == "error"  # reported, not raised
    assert record["deleted_acct"] == 0 and record["deleted_ord"] == 0
    assert record["followup_status"] == "executed-static"
