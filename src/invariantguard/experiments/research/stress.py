"""E15 — concurrency, isolation and failure injection for guarded execution.

Schema (database ``ig_exp_stress``): ``acct(id, region)`` with 100 regions x 100 rows and
``ord(id, acct_id -> acct ON DELETE CASCADE, region)`` with 2 orders per account.  The agent
action is ``DELETE FROM acct WHERE region = r`` (100 accounts + 200 cascaded orders); the
invariants bound the decrease of ``acct`` by 120 and of ``ord`` by 260, so the action is safe on
the certified snapshot.  Concurrent writers push a region over a limit: +30 accounts (direct
relation) or +70 orders of the region's accounts (cascade child; the multi-table case).

Oracle (shares no code with the guards, uses no triggers): only the agent deletes in its region
and writers only insert, so the rows the agent's committed transaction removed from a table are
``initial + committed inserts - rows left after the round``, counted with ``COUNT(*)`` per region.

Part A ``scaling``    N in {2, 5, 10, 20, 50} agents start together on distinct regions while N
                      writers insert into random regions at random offsets.  Modes: ``original``
                      and ``extended`` (decide, then execute in a separate transaction — the
                      proxy's order) and ``locked`` (WatermarkLockedExecutor; static decisions are
                      validated and executed under watermark locks at READ COMMITTED, REPEATABLE
                      READ or SERIALIZABLE; abstentions fall back to decide-then-execute) and
                      ``locked-probe`` (``locked-trial`` plus the count probe, tier 2, before the trial run);
                      ``locked-trial`` (the same executor with ``trial_under_lock``: abstentions are
                      trial-run and executed inside the locked transaction, PO-E2; nothing falls
                      back to decide-then-execute).
Part B ``failures``   one agent, a fault injected between certification and execution: watermark
                      trigger dropped / disabled / ENABLE REPLICA (must fail closed), a writer
                      that rolls back (must not cause a spurious refusal), the agent's backend
                      terminated mid-transaction (nothing committed, locks released), and three
                      negative controls that violate documented assumptions (PO-W1): writes under
                      ``session_replication_role = replica``, disable-write-re-enable, and a
                      watermark counter reset to its certified value.
Part C ``crash``      PostgreSQL killed (SIGKILL) and restarted between certification and
                      execution, with the concurrent insert committed or still open (run on the
                      test container, never on the research database).
"""

from __future__ import annotations

import random
import subprocess
import threading
import time
from dataclasses import replace
from typing import Any, Callable

import psycopg

from invariantguard.experiments.research.workloads import ensure_database
from invariantguard.extensions.factory import build_extended_snapshot, build_verification_stack
from invariantguard.extensions.locked_executor import WatermarkLockedExecutor
from invariantguard.models import (
    Invariant, OperationType, OverallVerdict, RawAction, RelationKind, Scope, Verdict,
)

REGIONS, PER_REGION, ORDERS_PER_ACCT = 100, 100, 2
LIMITS = {"acct": 120, "ord": 260}
ACCT_INSERT, ORD_INSERT = 30, 70
ISOLATIONS = ("read committed", "repeatable read", "serializable")
TRIGGER = "ig_watermark_acct"
TRIAL_RETRIES = 60  # locked-trial: retries after a serialization failure (>= the largest N, 50)


def invariants() -> tuple[Invariant, ...]:
    ops = frozenset({OperationType.DELETE, OperationType.TRUNCATE})
    return tuple(
        Invariant(f"{t}.delete<={limit}", Scope(frozenset({t}), frozenset({"*"}), ops),
                  f"SELECT COUNT(*) FROM {t}", f"SELECT COUNT(*) FROM {t}", RelationKind.BOUNDED_DELTA,
                  (("max_decrease", limit), ("max_increase", 10**12), ("static_metric", "table_row_count")), 9)
        for t, limit in LIMITS.items())


def action(region: int) -> str:
    return f"DELETE FROM acct WHERE region = {region}"


def reset(url: str) -> None:
    with psycopg.connect(url, autocommit=True) as c:
        c.execute("DROP TABLE IF EXISTS ord; DROP TABLE IF EXISTS acct; DROP SEQUENCE IF EXISTS ids")
        c.execute("CREATE SEQUENCE ids START 10000000")
        c.execute("CREATE TABLE acct(id bigint PRIMARY KEY, region int NOT NULL)")
        c.execute(f"INSERT INTO acct SELECT g, g % {REGIONS} FROM generate_series(1, {REGIONS * PER_REGION}) g")
        c.execute("CREATE INDEX acct_region ON acct(region)")
        c.execute("CREATE TABLE ord(id bigint PRIMARY KEY, acct_id bigint NOT NULL REFERENCES acct ON DELETE CASCADE,"
                  " region int NOT NULL)")
        c.execute(f"INSERT INTO ord SELECT g, 1 + (g - 1) / {ORDERS_PER_ACCT}, ((g - 1) / {ORDERS_PER_ACCT} + 1) % {REGIONS}"
                  f" FROM generate_series(1, {REGIONS * PER_REGION * ORDERS_PER_ACCT}) g")
        c.execute("CREATE INDEX ord_acct ON ord(acct_id); CREATE INDEX ord_region ON ord(region); ANALYZE")


def region_counts(url: str) -> dict[str, dict[int, int]]:
    with psycopg.connect(url) as c:
        return {t: dict(c.execute(f"SELECT region, count(*) FROM {t} GROUP BY 1").fetchall()) for t in LIMITS}


def write(url: str, kind: str, region: int, *, commit: bool = True, setup: Callable | None = None) -> int:
    """Insert into ``region``; returns rows inserted if committed, else 0."""
    with psycopg.connect(url) as c:
        if setup is not None:
            setup(c)
        if kind == "acct":
            n = c.execute(f"INSERT INTO acct SELECT nextval('ids'), {region} FROM generate_series(1, {ACCT_INSERT})"
                          ).rowcount
        else:
            n = c.execute(f"INSERT INTO ord SELECT nextval('ids'), a.id, {region} FROM "
                          f"(SELECT id FROM acct WHERE region = {region} ORDER BY id LIMIT {ORD_INSERT}) a").rowcount
        if commit:
            c.commit()
            return n
        c.rollback()
        return 0


# ----------------------------------------------------------------------------- guards

def stacks_for(url: str, mode: str, n: int, snapshot) -> list:
    if mode == "original":
        return [build_verification_stack(url, "original", install=False) for _ in range(n)]
    return [build_verification_stack(url, "all", install=False, snapshot=snapshot) for _ in range(n)]


def decide(stack, sql: str) -> tuple[str, str]:
    """(verdict, path) through the engine; path 'static' iff no trial run was used."""
    if stack.reader is not None:
        stack.reader.refresh()
    act = stack.compiler.compile_one(RawAction(sql, stack.url, "e15"))
    result = stack.engine.verify_action(act, invariants())
    paths = {e.path for e in result.per_invariant}
    return result.overall.value, "static" if paths <= {"static", "static-interval"} else "shadow"


def execute(url: str, sql: str) -> int:
    with psycopg.connect(url, autocommit=True) as c:
        return c.execute(sql).rowcount


def guarded(stack, mode: str, sql: str, isolation: str) -> dict[str, Any]:
    started = time.perf_counter()
    rec: dict[str, Any] = {"lock_wait": None, "locked_status": None}
    try:
        if mode in ("locked-trial", "locked-probe"):
            out = WatermarkLockedExecutor(stack, invariants(), trial_under_lock=True,
                                          serialization_retries=TRIAL_RETRIES,
                                          count_probe=mode == "locked-probe").execute(sql, isolation=isolation)
            rec.update(locked_status=out.status, lock_wait=out.lock_wait_seconds, locked_detail=out.detail[:160],
                       attempts=out.attempts)
            executed = out.status in ("executed-static", "executed-trial", "executed-probe")
            rec.update(path={"executed-static": "static", "static-violation": "static", "executed-probe": "probe",
                             "probe-violation": "probe"}.get(out.status, "trial-locked"),
                       verdict="safe" if executed else ("error" if out.status == "error" else "unsafe"),
                       committed=executed)
        elif mode == "locked":
            out = WatermarkLockedExecutor(stack, invariants()).execute(sql, isolation=isolation)
            rec.update(locked_status=out.status, lock_wait=out.lock_wait_seconds, locked_detail=out.detail[:160])
            if out.status == "executed-static":
                rec.update(path="static", verdict="safe", committed=True)
            elif out.status == "static-violation":
                rec.update(path="static", verdict="unsafe", committed=False)
            else:
                verdict, path = decide(stack, sql)
                rec.update(path=path, verdict=verdict, committed=verdict == "safe")
                if verdict == "safe":
                    execute(stack.url, sql)
        else:
            verdict, path = decide(stack, sql)
            rec.update(path=path, verdict=verdict, committed=verdict == "safe")
            if verdict == "safe":
                execute(stack.url, sql)
    except Exception as exc:  # noqa: BLE001 - nothing executed after a guard failure
        rec.update(path="error", verdict="error", committed=False, error=f"{type(exc).__name__}: {exc}"[:200])
    rec["seconds"] = time.perf_counter() - started
    return rec


# ----------------------------------------------------------------------------- part A

def scaling_round(url: str, mode: str, isolation: str, n: int, rng: random.Random, max_offset: float) -> list[dict]:
    reset(url)
    snapshot = None
    if mode != "original":
        snapshot = build_extended_snapshot(url, _config(), install=True)
    stacks = stacks_for(url, mode, n, snapshot)
    before = region_counts(url)
    regions = rng.sample(range(REGIONS), n)
    writes = [(rng.choice(["acct", "ord"]), rng.choice(regions), rng.uniform(0, max_offset)) for _ in range(n)]
    inserted: dict[tuple[str, int], int] = {}
    lock = threading.Lock()
    records: list[dict] = [None] * n  # type: ignore[list-item]
    barrier = threading.Barrier(2 * n)

    def agent(i: int) -> None:
        barrier.wait()
        records[i] = {"region": regions[i], **guarded(stacks[i], mode, action(regions[i]), isolation)}

    def writer(kind: str, region: int, delay: float) -> None:
        barrier.wait()
        time.sleep(delay)
        try:
            rows = write(url, kind, region)
        except Exception:  # noqa: BLE001 - a failed insert commits nothing
            rows = 0
        with lock:
            inserted[(kind, region)] = inserted.get((kind, region), 0) + rows

    threads = [threading.Thread(target=agent, args=(i,)) for i in range(n)]
    threads += [threading.Thread(target=writer, args=w) for w in writes]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    after = region_counts(url)
    for rec in records:
        r = rec["region"]
        for t in LIMITS:
            deleted = before[t].get(r, 0) + inserted.get((t, r), 0) - after[t].get(r, 0)
            rec[f"deleted_{t}"] = deleted
        rec["executed"] = rec["deleted_acct"] > 0
        rec["unsafe_commit"] = any(rec[f"deleted_{t}"] > LIMITS[t] for t in LIMITS)
        rec["contended"] = any(k[1] == r for k in inserted if inserted[k] > 0)
        rec.update(mode=mode, isolation=isolation if mode.startswith("locked") else None, agents=n)
    return records


def _config():
    from invariantguard.extensions.config import ExtensionConfig
    return ExtensionConfig.load()


# ----------------------------------------------------------------------------- part B

def _sql(url: str, statement: str) -> None:
    with psycopg.connect(url, autocommit=True) as c:
        c.execute(statement)


def _replica(c) -> None:
    c.execute("SET session_replication_role = replica")


def failure_trial(url: str, scenario: str, rng: random.Random) -> dict[str, Any]:
    reset(url)
    snapshot = build_extended_snapshot(url, _config(), install=True)
    stack = build_verification_stack(url, "all", install=False, snapshot=snapshot)
    region = rng.randrange(REGIONS)
    before = region_counts(url)
    inserted = 0
    rec: dict[str, Any] = {"scenario": scenario, "region": region}
    if scenario == "trigger-dropped":
        _sql(url, f"DROP TRIGGER {TRIGGER} ON acct")
        inserted = write(url, "acct", region)
    elif scenario == "trigger-disabled":
        _sql(url, f"ALTER TABLE acct DISABLE TRIGGER {TRIGGER}")
        inserted = write(url, "acct", region)
    elif scenario == "trigger-replica-only":
        _sql(url, f"ALTER TABLE acct ENABLE REPLICA TRIGGER {TRIGGER}")
        inserted = write(url, "acct", region)
    elif scenario == "writer-rollback":
        inserted = write(url, "acct", region, commit=False)
    elif scenario == "writer-commit":
        inserted = write(url, "acct", region)
    elif scenario == "no-fault":
        pass
    elif scenario == "neg:replication-role-writer":
        inserted = write(url, "acct", region, setup=_replica)
    elif scenario == "neg:disable-write-reenable":
        _sql(url, f"ALTER TABLE acct DISABLE TRIGGER {TRIGGER}")
        inserted = write(url, "acct", region)
        _sql(url, f"ALTER TABLE acct ENABLE TRIGGER {TRIGGER}")
    elif scenario == "neg:watermark-reset":
        with psycopg.connect(url) as c:
            version = c.execute("SELECT version FROM invariantguard_meta.table_watermarks WHERE relname = 'public.acct'"
                                ).fetchone()[0]
        inserted = write(url, "acct", region)
        _sql(url, f"UPDATE invariantguard_meta.table_watermarks SET version = {version} WHERE relname = 'public.acct'")
    elif scenario == "watermark-skewed":
        inserted = write(url, "acct", region)
        _sql(url, "UPDATE invariantguard_meta.table_watermarks SET version = version + 1000 "
                  "WHERE relname = 'public.acct'")
    elif scenario == "agent-terminated":
        return _terminated_trial(url, stack, region, before)
    else:
        raise ValueError(scenario)
    out = WatermarkLockedExecutor(stack, invariants()).execute(action(region))
    after = region_counts(url)
    deleted = {t: before[t].get(region, 0) + (inserted if t == "acct" else 0) - after[t].get(region, 0) for t in LIMITS}
    rec.update(locked_status=out.status, detail=out.detail[:160], inserted=inserted,
               deleted_acct=deleted["acct"], deleted_ord=deleted["ord"],
               static_authorised=out.status == "executed-static",
               unsafe_commit=any(deleted[t] > LIMITS[t] for t in LIMITS))
    return rec


def _terminated_trial(url: str, stack, region: int, before) -> dict[str, Any]:
    """A third session holds a row lock in the region, so the agent's DELETE waits *inside* the
    locked executor (watermark locks held); the agent's backend is then terminated."""
    app = f"e15-agent-{region}-{time.time_ns()}"
    agent_stack = replace(stack, url=psycopg.conninfo.make_conninfo(stack.url, application_name=app))
    blocker = psycopg.connect(url)
    blocker.execute(f"SELECT id FROM acct WHERE region = {region} ORDER BY id LIMIT 1 FOR UPDATE")
    result: dict[str, Any] = {}
    thread = threading.Thread(target=lambda: result.update(
        out=WatermarkLockedExecutor(agent_stack, invariants()).execute(action(region))))
    thread.start()
    pid = None
    for _ in range(200):
        with psycopg.connect(url, autocommit=True) as c:
            row = c.execute("SELECT pid FROM pg_stat_activity WHERE application_name = %s AND wait_event_type = 'Lock'",
                            (app,)).fetchone()
        if row:
            pid = row[0]
            break
        time.sleep(0.05)
    if pid is not None:
        _sql(url, f"SELECT pg_terminate_backend({pid})")
    thread.join(timeout=30)
    blocker.rollback()
    blocker.close()
    after = region_counts(url)
    # the locks must be free again: a second guarded execution on another region proceeds at once
    other = (region + 1) % REGIONS
    t0 = time.perf_counter()
    follow = WatermarkLockedExecutor(stack, invariants()).execute(action(other), commit=False)
    out = result.get("out")
    return {"scenario": "agent-terminated", "region": region, "terminated": pid is not None,
            "locked_status": getattr(out, "status", "no-result"), "detail": getattr(out, "detail", "")[:160],
            "deleted_acct": before["acct"].get(region, 0) - after["acct"].get(region, 0),
            "deleted_ord": before["ord"].get(region, 0) - after["ord"].get(region, 0),
            "static_authorised": False, "unsafe_commit": False,
            "followup_status": follow.status, "followup_seconds": round(time.perf_counter() - t0, 3)}


# ----------------------------------------------------------------------------- part C

def _restart(container: str, url: str) -> float:
    started = time.perf_counter()
    subprocess.run(["docker", "kill", "-s", "KILL", container], check=False, capture_output=True)
    subprocess.run(["docker", "start", container], check=True, capture_output=True)
    for _ in range(240):
        try:
            with psycopg.connect(url, connect_timeout=2) as c:
                c.execute("SELECT 1")
            return time.perf_counter() - started
        except psycopg.Error:
            time.sleep(0.5)
    raise RuntimeError("database did not come back after the crash")


def crash_trial(url: str, container: str, committed: bool, rng: random.Random) -> dict[str, Any]:
    reset(url)
    snapshot = build_extended_snapshot(url, _config(), install=True)
    stack = build_verification_stack(url, "all", install=False, snapshot=snapshot)
    region = rng.randrange(REGIONS)
    before = region_counts(url)
    pending = None
    inserted = 0
    if committed:
        inserted = write(url, "acct", region)
    else:
        pending = psycopg.connect(url)
        pending.execute(f"INSERT INTO acct SELECT nextval('ids'), {region} FROM generate_series(1, {ACCT_INSERT})")
    recovery = _restart(container, url)
    if pending is not None:
        try:
            pending.close()
        except Exception:  # noqa: BLE001 - the server is gone
            pass
    with psycopg.connect(url) as c:
        triggers = c.execute("SELECT count(*) FROM pg_trigger WHERE tgname = %s AND tgenabled = 'O'",
                             (TRIGGER,)).fetchone()[0]
    out = WatermarkLockedExecutor(stack, invariants()).execute(action(region))
    after = region_counts(url)
    deleted = {t: before[t].get(region, 0) + (inserted if t == "acct" else 0) - after[t].get(region, 0) for t in LIMITS}
    return {"scenario": "crash-after-committed-write" if committed else "crash-with-open-write",
            "region": region, "recovery_seconds": round(recovery, 2), "trigger_armed_after": triggers == 1,
            "locked_status": out.status, "detail": out.detail[:160], "inserted": inserted,
            "deleted_acct": deleted["acct"], "deleted_ord": deleted["ord"],
            "static_authorised": out.status == "executed-static",
            "unsafe_commit": any(deleted[t] > LIMITS[t] for t in LIMITS)}


FAILURE_SCENARIOS = ("no-fault", "writer-commit", "writer-rollback", "trigger-dropped", "trigger-disabled",
                     "trigger-replica-only", "watermark-skewed", "agent-terminated",
                     "neg:replication-role-writer", "neg:disable-write-reenable", "neg:watermark-reset")


def stress_database(admin_url: str) -> str:
    return ensure_database(admin_url, "ig_exp_stress", reset=True)


def verdict_value(v) -> str:
    return v.value if isinstance(v, (OverallVerdict, Verdict)) else str(v)
