"""E7: can a stale certificate authorise an unsafe action under concurrency?

Setup: ``acct(id, region)`` with 1000 rows, 100 per region; invariant
"at most 120 rows of acct are deleted" (bounded delta).  The agent action is
``DELETE FROM acct WHERE region = 3`` — 100 rows, safe on the snapshot.  A
concurrent writer inserts 50 more ``region = 3`` rows, after which the same
action deletes 150 rows and violates the invariant.

Schedules
  ``before-decision``   writer commits after the certificate snapshot, before the decision;
  ``between``           writer commits after the decision, before execution;
  ``racing``            writer commits at a random moment in a parallel thread.

Modes
  ``original``          original stack (decide with the engine, then execute separately —
                        the VerifiedConnectionProxy order);
  ``extended``          extended stack, watermarks re-read at decision time, then execute
                        separately;
  ``extended-locked``   static path through WatermarkLockedExecutor (lock, validate,
                        execute, commit in one transaction); abstentions fall back to the
                        ordinary decide-then-execute path.

An outcome is *unsafe* if the committed action deleted more than 120 rows.
We count unsafe commits and, separately, unsafe commits whose authorising
decision came from the static (certificate) path.
"""

from __future__ import annotations

import random
import threading
import time
from collections import Counter
from typing import Any

import psycopg

from invariantguard.experiments.research.workloads import ensure_database
from invariantguard.extensions.factory import build_verification_stack
from invariantguard.extensions.locked_executor import WatermarkLockedExecutor
from invariantguard.models import (
    Invariant,
    OperationType,
    OverallVerdict,
    RawAction,
    RelationKind,
    Scope,
    Verdict,
)

LIMIT = 120
ACTION = "DELETE FROM acct WHERE region = 3"
WRITE = "INSERT INTO acct SELECT 100000 + g, 3 FROM generate_series(1, 50) g"


def invariant() -> Invariant:
    return Invariant(
        "acct.delete<=120",
        Scope(frozenset({"acct"}), frozenset({"*"}), frozenset({OperationType.DELETE, OperationType.TRUNCATE})),
        "SELECT COUNT(*) FROM acct", "SELECT COUNT(*) FROM acct", RelationKind.BOUNDED_DELTA,
        (("max_decrease", LIMIT), ("max_increase", 0), ("static_metric", "table_row_count")), 9,
    )


def reset(url: str) -> None:
    with psycopg.connect(url, autocommit=True) as connection:
        connection.execute("DROP TABLE IF EXISTS acct; CREATE TABLE acct(id int PRIMARY KEY, region int NOT NULL);"
                           "INSERT INTO acct SELECT g, g % 10 FROM generate_series(1, 1000) g; ANALYZE acct")


def writer(url: str) -> None:
    with psycopg.connect(url, autocommit=True) as connection:
        connection.execute(WRITE)


def decide(stack, inv) -> tuple[bool, str]:
    if stack.reader is not None:
        stack.reader.refresh()
    action = stack.compiler.compile_one(RawAction(ACTION, stack.url, "e7"))
    result = stack.engine.verify_action(action, (inv,))
    paths = {e.path for e in result.per_invariant}
    authorised = result.overall is OverallVerdict.SAFE and all(e.verdict is Verdict.SATISFIED
                                                               for e in result.per_invariant)
    return authorised, "static" if paths <= {"static"} else "shadow"


def execute(url: str) -> int:
    with psycopg.connect(url, autocommit=True) as connection:
        return connection.execute(ACTION).rowcount


def trial(url: str, mode: str, schedule: str, rng: random.Random) -> dict[str, Any]:
    reset(url)
    inv = invariant()
    stack = build_verification_stack(url, "original" if mode == "original" else "all", install=mode != "original")
    racer = None
    if schedule == "before-decision":
        writer(url)
    elif schedule == "racing":
        delay = rng.uniform(0, 0.05)
        racer = threading.Thread(target=lambda: (time.sleep(delay), writer(url)))
        racer.start()
    record: dict[str, Any] = {"mode": mode, "schedule": schedule, "stale_detected": False}
    if mode == "extended-locked":
        outcome = WatermarkLockedExecutor(stack, (inv,)).execute(ACTION)
        record["locked_status"] = outcome.status
        if outcome.status == "executed-static":
            record.update(authorised=True, path="static", deleted=outcome.rowcount)
        else:
            record["stale_detected"] = outcome.status == "needs-shadow"
            if schedule == "between":
                writer(url)
            authorised, path = decide(stack, inv)
            record.update(authorised=authorised, path=path, deleted=execute(url) if authorised else 0)
    else:
        authorised, path = decide(stack, inv)
        if schedule == "between":
            writer(url)
        record.update(authorised=authorised, path=path, deleted=execute(url) if authorised else 0)
        if mode == "extended":
            record["stale_detected"] = getattr(stack.provider, "stale_detections", 0) > 0
    if racer is not None:
        racer.join()
    record["unsafe_commit"] = record["deleted"] > LIMIT
    return record


def run(admin_url: str, trials: int = 30, seed: int = 7) -> dict[str, Any]:
    url = ensure_database(admin_url, "ig_exp_concurrency", reset=True)
    rng = random.Random(seed)
    records = []
    for mode in ("original", "extended", "extended-locked"):
        for schedule in ("before-decision", "between", "racing"):
            for _ in range(trials):
                records.append(trial(url, mode, schedule, rng))
    summary: dict[str, Any] = {}
    for mode in ("original", "extended", "extended-locked"):
        for schedule in ("before-decision", "between", "racing"):
            mine = [r for r in records if r["mode"] == mode and r["schedule"] == schedule]
            summary[f"{mode}/{schedule}"] = {
                "trials": len(mine),
                "authorised_static": sum(1 for r in mine if r["authorised"] and r["path"] == "static"),
                "authorised_shadow": sum(1 for r in mine if r["authorised"] and r["path"] != "static"),
                "unsafe_commits": sum(1 for r in mine if r["unsafe_commit"]),
                "unsafe_commits_authorised_by_static_path": sum(
                    1 for r in mine if r["unsafe_commit"] and r["path"] == "static"),
                "stale_detected": sum(1 for r in mine if r["stale_detected"]),
                "locked_status": dict(Counter(r.get("locked_status") for r in mine if r.get("locked_status"))),
            }
    return {"limit": LIMIT, "action": ACTION, "concurrent_write": WRITE, "summary": summary, "records": records}
