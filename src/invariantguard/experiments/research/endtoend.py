"""E10: end-to-end cost of guarding agent actions under concurrent load.

One *agent* issues a stream of data-modifying statements (the dataset's template
workload) through a guard while *background clients* run against the same
database.  Every guarded statement is handled exactly as a deployment would:

``none``           execute directly (no guard);
``shadow-only``    trial-run in a rolled-back SERIALIZABLE transaction with the invariant
                   checks (InvariantGuard's shadow executor), then execute if safe;
``ig-original``    original InvariantGuard: static analysis, shadow for what it cannot decide,
                   then execute if safe (the VerifiedConnectionProxy order);
``ig-extended``    extended InvariantGuard: the statement goes through the
                   WatermarkLockedExecutor (lock watermarks, validate certificate, execute in the
                   same transaction); if the static path abstains, shadow then execute;
``pessbound``      the pessimistic-bound guard (pessbound.py) with the same freshness
                   protocol: lock the watermarks of the affected relations, execute statically
                   iff they are unchanged since the statistics were taken and every bound is <= K;
                   otherwise shadow then execute.

The final execution is **rolled back** for every guard (``none`` included), so each run
starts from the same database state; commit cost (WAL flush) is therefore excluded for
all guards alike.  Invariant: delta <= K (default 100) on every relation the statement can
change (target and cascade descendants), as in E1-E3.

Background modes (separate processes, so the agent's Python does not share their GIL):

``idle``           no other clients;
``read``           R readers: primary-key lookups on the agent's target table;
``write-other``    R readers + W writers committing no-op updates (``SET c = c``) on a table
                   outside the agent's cascade closure;
``write-same``     R readers + W writers committing no-op updates on the agent's target table.

Writes bump the per-table watermarks (InvariantGuard's staleness detector), so in
``write-same`` certificates go stale and the static paths must abstain: the experiment
measures how much of the static benefit survives concurrent writers.  The no-op updates do
not change any value, so the data (and the oracle truth) stay those of the snapshot.

Watermark triggers are installed for the experiment and removed afterwards
(``uninstall_watermarks``).
"""

from __future__ import annotations

import multiprocessing as mp
import random
import statistics
import time
from dataclasses import dataclass
from typing import Any

import psycopg

from invariantguard.experiments.research.harness import _relations, delta_invariant
from invariantguard.experiments.research.pessbound import Bounder, Stats
from invariantguard.experiments.research.workloads import Statement
from invariantguard.extensions.factory import VerificationStack
from invariantguard.extensions.locked_executor import WatermarkLockedExecutor
from invariantguard.extensions.watermarks import (
    META_SCHEMA, TRIGGER_PREFIX, install_watermarks, lock_watermarks, read_watermarks,
)
from invariantguard.ir.metadata import canonical_table
from invariantguard.models import OverallVerdict, RawAction, Verdict

GUARDS = ["none", "shadow-only", "ig-original", "ig-extended", "pessbound"]
#: Guards whose deployment includes the watermark triggers.
WATERMARK_GUARDS = {"ig-extended", "pessbound"}
MODES = ["idle", "read", "write-other", "write-same"]


def uninstall_watermarks(url: str) -> None:
    with psycopg.connect(url, autocommit=True) as c:
        for table, trigger in c.execute(
                "SELECT t.tgrelid::regclass::text, t.tgname FROM pg_trigger t WHERE t.tgname LIKE %s "
                "AND NOT t.tgisinternal", (TRIGGER_PREFIX + "%",)).fetchall():
            c.execute(f'DROP TRIGGER IF EXISTS "{trigger}" ON {table}')
        c.execute(f"DROP SCHEMA IF EXISTS {META_SCHEMA} CASCADE")


# ----------------------------------------------------------------------------- background clients

@dataclass(frozen=True)
class Background:
    readers: int
    writers: int
    read_table: str      # quoted, e.g. se.posts
    read_key: str        # key column
    write_table: str
    write_key: str
    write_column: str    # a non-key column; updated to itself
    read_ids: list[Any]
    write_ids: list[Any]


def _client(url: str, kind: str, table: str, key: str, column: str, ids: list[Any], seed: int,
            stop: Any, out: Any) -> None:
    rng = random.Random(seed)
    lat: list[float] = []
    errors = 0
    with psycopg.connect(url, autocommit=True) as c:
        query = (f"SELECT * FROM {table} WHERE {key} = %s" if kind == "read"
                 else f"UPDATE {table} SET {column} = {column} WHERE {key} = %s")
        while not stop.is_set():
            t0 = time.perf_counter()
            try:
                c.execute(query, (rng.choice(ids),))
            except psycopg.Error:
                errors += 1
            lat.append(time.perf_counter() - t0)
    out.put({"kind": kind, "ops": len(lat), "errors": errors, "latencies": lat})


class Load:
    def __init__(self, url: str, bg: Background | None, seed: int) -> None:
        self.url, self.bg, self.seed = url, bg, seed
        ctx = mp.get_context("spawn")
        self.stop = ctx.Event()
        self.queue = ctx.Queue()
        self.procs: list[Any] = []
        self.ctx = ctx
        self.started = 0.0

    def __enter__(self) -> "Load":
        self.started = time.perf_counter()
        if self.bg is None:
            return self
        b = self.bg
        specs = [("read", b.read_table, b.read_key, "", b.read_ids)] * b.readers + \
                [("write", b.write_table, b.write_key, b.write_column, b.write_ids)] * b.writers
        for i, (kind, table, key, column, ids) in enumerate(specs):
            p = self.ctx.Process(target=_client, args=(self.url, kind, table, key, column, ids, self.seed + i,
                                                       self.stop, self.queue), daemon=True)
            p.start()
            self.procs.append(p)
        time.sleep(1.0)  # let the clients connect and reach steady state
        return self

    def finish(self) -> dict[str, Any]:
        elapsed = time.perf_counter() - self.started
        self.stop.set()
        results = [self.queue.get(timeout=120) for _ in self.procs]
        for p in self.procs:
            p.join(timeout=30)
        out: dict[str, Any] = {"seconds": round(elapsed, 2)}
        for kind in ("read", "write"):
            part = [r for r in results if r["kind"] == kind]
            if not part:
                continue
            lat = sorted(x for r in part for x in r["latencies"])
            ops = sum(r["ops"] for r in part)
            out[kind] = {"clients": len(part), "ops": ops, "ops_per_s": round(ops / elapsed, 1),
                         "errors": sum(r["errors"] for r in part),
                         "p50_ms": round(1000 * lat[len(lat) // 2], 3) if lat else None,
                         "p95_ms": round(1000 * lat[int(len(lat) * 0.95)], 3) if lat else None,
                         "p99_ms": round(1000 * lat[int(len(lat) * 0.99)], 3) if lat else None,
                         "max_ms": round(1000 * lat[-1], 3) if lat else None}
        return out

    def __exit__(self, *exc: Any) -> None:
        if not self.stop.is_set():
            self.stop.set()
        for p in self.procs:
            p.join(timeout=5)
            if p.is_alive():
                p.terminate()


# ----------------------------------------------------------------------------- guards

def _execute_rolled_back(url: str, sql: str) -> tuple[bool, str]:
    with psycopg.connect(url, autocommit=False) as c:
        try:
            c.execute(sql)
            return True, ""
        except psycopg.Error as exc:
            return False, type(exc).__name__
        finally:
            c.rollback()


def _safe(result: Any) -> bool:
    return result.overall is OverallVerdict.SAFE


_RETRYABLE = ("SERIALIZ", "DEADLOCK", "LOCK_NOT_AVAILABLE", "could not serialize", "deadlock")
SHADOW_ATTEMPTS = 3


def _retryable(text: str) -> bool:
    return any(t.lower() in (text or "").lower() for t in _RETRYABLE)


def _shadow(stack: VerificationStack, action: Any, invariants: list[Any]) -> tuple[bool, str, int]:
    """(safe, reason, attempts).  A trial run that fails on a serialization conflict or deadlock with
    a concurrent client is retried, as a deployment would; ``reason`` tells a violation from an error."""
    for attempt in range(1, SHADOW_ATTEMPTS + 1):
        report = stack.engine.shadow_executor.execute_action(action, invariants)
        evidence = report.steps[0].evidence if report.steps else ()
        texts = [report.error or ""] + [e.explanation for e in evidence if e.verdict is not Verdict.SATISFIED]
        if report.steps and all(e.verdict is Verdict.SATISFIED for e in evidence) and not report.error:
            return True, "", attempt
        if any(e.verdict is Verdict.VIOLATED for e in evidence):
            return False, "violation", attempt
        if not any(_retryable(t) for t in texts) or attempt == SHADOW_ATTEMPTS:
            return False, "error: " + "; ".join(t for t in texts if t)[:120], attempt
    return False, "error", SHADOW_ATTEMPTS


def _shadow_safe(stack: VerificationStack, action: Any, invariants: list[Any]) -> bool:
    return _shadow(stack, action, invariants)[0]


class Guards:
    def __init__(self, url: str, stacks: dict[str, VerificationStack], stats: Stats, threshold: int) -> None:
        self.url, self.stacks, self.threshold = url, stacks, threshold
        self.stats = stats
        self.stats_versions: dict[str, int] = {}
        self.bounder_conn = psycopg.connect(url, autocommit=True)
        self.bounder = Bounder(stats, self.bounder_conn)

    def mark_stats_fresh(self) -> None:
        """The statistics describe the current data (unchanged since they were built: the experiment
        only rolls back or writes no-op updates), so record the current watermark versions."""
        with psycopg.connect(self.url, autocommit=True) as c:
            self.stats_versions = read_watermarks(c)

    def invariants(self, statement: Statement) -> list[Any]:
        rels = _relations(self.stacks["all"], statement)
        return [delta_invariant(r, self.threshold, statement.op) for r in rels]

    def handle(self, guard: str, statement: Statement, index: int) -> dict[str, Any]:
        t0 = time.perf_counter()
        path, executed, detail = "", False, ""
        sql = statement.sql
        if guard == "none":
            executed, detail = _execute_rolled_back(self.url, sql)
            path = "execute"
        elif guard in ("shadow-only", "ig-original"):
            stack = self.stacks["all" if guard == "shadow-only" else "original"]
            actions = stack.compiler.compile(RawAction(sql, self.url, f"e10-{index}"))
            invs = self.invariants(statement)
            if len(actions) != 1:
                path = "reject"
            elif guard == "shadow-only":
                ok, reason, attempts = _shadow(stack, actions[0], invs)
                path = "shadow" if ok else ("shadow-block" if reason == "violation" else "shadow-error")
                detail = reason
                if ok:
                    executed, detail = _execute_rolled_back(self.url, sql)
            else:
                for attempt in range(1, SHADOW_ATTEMPTS + 1):
                    result = stack.engine.verify_action(actions[0], invs)
                    texts = [e.explanation for e in result.per_invariant if e.verdict is not Verdict.SATISFIED]
                    if _safe(result) or not any(_retryable(t) for t in texts):
                        break
                used_shadow = any("shadow" in e.path for e in result.per_invariant)
                path = "shadow" if used_shadow else "static"
                if _safe(result):
                    executed, detail = _execute_rolled_back(self.url, sql)
                elif any(e.verdict is Verdict.VIOLATED for e in result.per_invariant):
                    path += "-block"
                else:
                    path += "-error"
                    detail = "; ".join(texts)[:120]
        elif guard == "ig-extended":
            stack = self.stacks["all"]
            invs = self.invariants(statement)
            outcome = WatermarkLockedExecutor(stack, invs).execute(sql, f"e10-{index}", commit=False)
            if outcome.status == "executed-static":
                path, executed = "static", True
            elif outcome.status == "static-violation":
                path = "static-block"
            else:
                actions = stack.compiler.compile(RawAction(sql, self.url, f"e10-{index}"))
                path, executed, detail = self._fallback(stack, actions, invs, sql)
            detail = detail or outcome.status
        elif guard == "pessbound":
            bounds = self.bounder.bounds(sql)
            rels = [r for r in (bounds or {})]
            invs = self.invariants(statement)
            relevant = {canonical_table(r) for r in _relations(self.stacks["all"], statement)}
            static = False
            if bounds is not None and all(bounds.get(r, 0) <= self.threshold for r in relevant):
                with psycopg.connect(self.url, autocommit=False) as c:
                    try:
                        locked = lock_watermarks(c, sorted(relevant | set(rels)))
                        fresh = all(locked.get(r) is not None and locked.get(r) == self.stats_versions.get(r)
                                    for r in relevant)
                        if fresh:
                            static = True
                            try:
                                c.execute(sql)
                                executed = True
                            except psycopg.Error as exc:
                                detail = type(exc).__name__
                    finally:
                        c.rollback()
            if static:
                path = "static"
            else:
                stack = self.stacks["all"]
                actions = stack.compiler.compile(RawAction(sql, self.url, f"e10-{index}"))
                path, executed, detail = self._fallback(stack, actions, invs, sql)
        else:
            raise ValueError(guard)
        return {"index": index, "guard": guard, "path": path, "executed": executed, "detail": detail,
                "seconds": time.perf_counter() - t0}

    def _fallback(self, stack: VerificationStack, actions: list[Any], invs: list[Any], sql: str) -> tuple[str, bool, str]:
        if len(actions) != 1:
            return "reject", False, "not one action"
        ok, reason, _attempts = _shadow(stack, actions[0], invs)
        if not ok:
            return ("shadow-block" if reason == "violation" else "shadow-error"), False, reason
        executed, detail = _execute_rolled_back(self.url, sql)
        return "shadow", executed, detail

    def close(self) -> None:
        self.bounder_conn.close()


def summarise(records: list[dict[str, Any]], seconds: float) -> dict[str, Any]:
    lat = sorted(r["seconds"] for r in records)
    paths: dict[str, int] = {}
    for r in records:
        paths[r["path"]] = paths.get(r["path"], 0) + 1

    def q(p: float) -> float:
        return round(1000 * lat[min(len(lat) - 1, int(len(lat) * p))], 2)

    return {"statements": len(records), "seconds": round(seconds, 2),
            "statements_per_s": round(len(records) / seconds, 3) if seconds else None,
            "p50_ms": q(0.5), "p95_ms": q(0.95), "p99_ms": q(0.99), "mean_ms": round(1000 * statistics.fmean(lat), 2),
            "paths": paths, "executed": sum(r["executed"] for r in records)}
