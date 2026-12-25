"""Commit-time protocol for statically certified actions.

``VerifiedConnectionProxy`` (original) decides and then executes in a separate
transaction; a concurrent writer can change the data between the two steps.
For the *static* path that window matters: a certificate validated at
decision time may be stale at execution time.

``WatermarkLockedExecutor`` closes the window for static decisions:

1. ``BEGIN`` (READ COMMITTED) on the executing connection;
2. ``SELECT ... FROM invariantguard_meta.table_watermarks WHERE relname = ANY(...)
   ORDER BY relname FOR UPDATE`` for every relation the certificate depends on
   (targets, cascade closure, SET NULL/DEFAULT children).  Writers bump these
   rows in a BEFORE STATEMENT trigger, so from now on no other transaction can
   *start* modifying those relations, and any writer that already modified
   them has committed (we waited for its row lock) and is visible to us;
3. the certificate is validated against the locked versions;
4. if the static path proves every relevant invariant, the action is executed
   in the same transaction and committed, releasing the locks;
5. otherwise the transaction is rolled back (locks released) and the action is
   handed to the ordinary path (shadow execution) — the static path never
   authorises an action whose certificate could not be validated under lock.

With ``trial_under_lock=True`` (PO-E2), step 5 changes: instead of handing the
action back, the executor runs the trial run *inside the same locked
transaction*.  The lock set is extended with every table the relevant
invariants read (their scope), so no writer that goes through the watermark
triggers can change any relation the trial run measures between the
measurement and the commit.  The action is executed under a savepoint, every
relevant invariant is evaluated on the result exactly as the shadow executor
does (pre/post queries, plus the affected-rows limit), and the transaction
commits only if every invariant is SATISFIED; the checked execution is the
execution.  It fails closed (nothing committed) when the trial run shows a
violation or cannot decide, when an invariant does not name the tables it reads,
or when a table of the extended lock set has no armed watermark trigger (its
writers would not be blocked).  The claim rests on the same deployment
assumption as the static path (PO-W1: every writer fires the watermark trigger).

With ``count_probe=True`` (tier 2), a statement the certificate leaves open is
first counted, read-only, under the same locks (``extensions/count_probe.py``):
the lock set is extended with every relation the statement reads, and the probe
counts, per relation, the rows the statement would change (cascades included,
capped at ``probe_cap``).  If the counts prove every relevant invariant the
statement is executed in the same transaction and committed (``executed-probe``);
if they prove a violation nothing is executed (``probe-violation``).  No write
runs before the decision.  The counts stay exact until the commit because every
relation they depend on is locked and armed (PO-W1); a relation without an armed
trigger, an invariant of another shape, a statement the probe cannot count
exactly, or a probe over its time budget falls through to the trial run (or to
``needs-shadow``).

The executor never bypasses the verification pipeline; it is an alternative
*execution* step for the same decision.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Sequence

import psycopg
import psycopg.sql

from invariantguard.extensions.cascade_overlap import cascade_closure
from invariantguard.extensions.factory import VerificationStack
from invariantguard.extensions.provider import ExtendedCertifiedBoundProvider
from invariantguard.extensions.watermarks import lock_watermarks
from invariantguard.ir.metadata import canonical_table
from invariantguard.models import Invariant, OverallVerdict, RawAction, Verdict


@dataclass(slots=True)
class LockedOutcome:
    # executed-static | static-violation | needs-shadow | error, and with trial_under_lock:
    # executed-trial | trial-violation | trial-undecided | refused-unprotected, and with count_probe:
    # executed-probe | probe-violation
    status: str
    rowcount: int | None = None
    lock_wait_seconds: float = 0.0
    total_seconds: float = 0.0
    detail: str = ""
    verdicts: list[str] = field(default_factory=list)
    attempts: int = 1


class WatermarkLockedExecutor:
    def __init__(self, stack: VerificationStack, invariants: Sequence[Invariant], *,
                 trial_under_lock: bool = False, serialization_retries: int = 0,
                 count_probe: bool = False, probe_budget_ms: float = 50.0, probe_cap: int = 1001) -> None:
        if not isinstance(stack.provider, ExtendedCertifiedBoundProvider):
            raise TypeError("the locked executor requires the extended provider")
        self.stack = stack
        self.trial_under_lock = trial_under_lock
        self.count_probe = count_probe
        self.probe_budget_ms = probe_budget_ms
        self.probe_cap = probe_cap
        # Under REPEATABLE READ / SERIALIZABLE the snapshot is taken by the lock statement, before
        # the lock is granted; a competing executor that commits while we wait makes our transaction
        # fail with a serialization error (nothing executed).  Retrying the whole locked transaction
        # takes a fresh snapshot; every attempt is a complete lock-validate-execute cycle, so the
        # retry changes no safety argument.  0 keeps the earlier behaviour (no retry).
        self.serialization_retries = serialization_retries
        self.invariants = tuple(invariants)
        self.provider: ExtendedCertifiedBoundProvider = stack.provider

    def _lock_set(self, actions) -> list[str]:
        tables: set[str] = set()
        for action in actions:
            for table in action.write_tables:
                canonical = canonical_table(table)
                closure, _, modify = cascade_closure(self.provider.snapshot, canonical)
                tables |= closure | {edge.child for edge in modify}
        return sorted(tables)

    def _invariant_tables(self, actions) -> set[str] | None:
        """Tables read by the invariants relevant to ``actions`` (their declared scope), or None if
        some relevant invariant does not name its tables, so they cannot be locked."""
        tables: set[str] = set()
        for action in actions:
            for invariant in self.stack.engine.relevance_filter(action, self.invariants):
                scope = set(invariant.scope.tables)
                if not scope or any(t in ("*", "") for t in scope):
                    return None
                tables |= {canonical_table(t) for t in scope}
        return tables

    _RETRYABLE = ("SerializationFailure", "DeadlockDetected")

    def execute(self, sql: str, trace_id: str = "locked", *, commit: bool = True,
                isolation: str = "read committed") -> LockedOutcome:
        """Run :meth:`execute_once`, retrying it up to ``serialization_retries`` times after a
        serialization failure or deadlock (see ``__init__``)."""
        started = time.perf_counter()
        attempt = 0
        while True:
            attempt += 1
            out = self.execute_once(sql, trace_id, commit=commit, isolation=isolation)
            if out.status != "error" or attempt > self.serialization_retries \
                    or not out.detail.startswith(self._RETRYABLE):
                out.attempts = attempt
                out.total_seconds = time.perf_counter() - started
                return out

    def execute_once(self, sql: str, trace_id: str = "locked", *, commit: bool = True,
                     isolation: str = "read committed") -> LockedOutcome:
        """``commit=False`` rolls the executed action back at the end (the end-to-end experiment
        uses it to keep the database unchanged); locking, validation and execution are identical.

        ``isolation`` is the executing transaction's level.  READ COMMITTED (default) is the
        protocol of the module docstring.  Under REPEATABLE READ / SERIALIZABLE the snapshot is
        taken by the lock statement itself; if a writer committed a bump of a locked row after it,
        PostgreSQL raises a serialization failure, which ends here as ``error`` (nothing executed:
        fail closed)."""
        if isolation not in ("read committed", "repeatable read", "serializable"):
            raise ValueError(f"unsupported isolation level {isolation!r}")
        started = time.perf_counter()
        actions = self.stack.compiler.compile(RawAction(sql, self.stack.url, trace_id))
        tables = self._lock_set(actions)
        invariant_tables: set[str] | None = set()
        if self.trial_under_lock:
            # lock what the trial run will measure as well as what the action writes
            invariant_tables = self._invariant_tables(actions)
            tables = sorted(set(tables) | (invariant_tables or set()))
        connection = psycopg.connect(self.stack.url, autocommit=False)
        reader = self.provider.watermark_reader
        probe = None
        try:
            if self.count_probe and len(actions) == 1:
                from invariantguard.extensions.count_probe import CountProbe

                # catalog reads only, in their own transaction, so that the locked transaction below
                # still takes its RR/SER snapshot with the lock statement
                probe = CountProbe(connection, cap=self.probe_cap, budget_ms=self.probe_budget_ms)
                referenced = probe.referenced_relations(sql)
                connection.commit()
                if referenced is None:
                    probe = None
                else:
                    tables = sorted(set(tables) | referenced)
            connection.execute(f"SET TRANSACTION ISOLATION LEVEL {isolation.upper()}")
            lock_started = time.perf_counter()
            pinned = lock_watermarks(connection, tables)
            lock_wait = time.perf_counter() - lock_started
            # Validate against the locked versions *only*.  A table of the lock set whose trigger is
            # not armed is absent from ``pinned`` and must stay absent, so its certificate fails
            # closed.  (Merging with the reader's earlier values, as before 2026-12-09, let the
            # version read while the trigger was still armed stand in for it: a dropped, disabled
            # or replica-only trigger then authorised a stale certificate — found by E15.)
            if hasattr(reader, "values"):
                reader.values = dict(pinned)
            elif hasattr(reader, "pinned"):
                reader.pinned = dict(pinned)
            else:
                connection.rollback()
                return LockedOutcome("needs-shadow", None, lock_wait, time.perf_counter() - started,
                                     "watermark reader cannot be pinned to the locked versions")
            # Static decision only: the engine's static analyzer, not shadow.
            analyzer = self.stack.engine.static_analyzer
            if hasattr(analyzer, "begin_sequence"):
                analyzer.begin_sequence(list(actions))
            verdicts: list[str] = []
            static: list[tuple[Any, Invariant, Verdict]] = []
            all_safe = True
            for action in actions:
                relevant = self.stack.engine.relevance_filter(action, self.invariants)
                if not relevant:
                    all_safe = False
                    verdicts.append("no-invariant")
                for invariant in relevant:
                    evidence = analyzer.analyze(action, invariant)
                    verdicts.append(evidence.verdict.value)
                    static.append((action, invariant, evidence.verdict))
                    if evidence.verdict is Verdict.VIOLATED:
                        connection.rollback()
                        return LockedOutcome("static-violation", None, lock_wait,
                                             time.perf_counter() - started, evidence.explanation, verdicts)
                    if evidence.verdict is not Verdict.SATISFIED:
                        all_safe = False
            if not all_safe and probe is not None and static:
                decided = self._probe_under_lock(connection, probe, sql, tables, pinned, static, commit,
                                                 lock_wait, started, verdicts)
                if isinstance(decided, LockedOutcome):
                    return decided
                verdicts = verdicts + [f"probe:{decided}"]
            if not all_safe and self.trial_under_lock:
                return self._trial_under_lock(connection, actions, tables, pinned, invariant_tables,
                                              commit, lock_wait, started, verdicts)
            if not all_safe:
                connection.rollback()
                return LockedOutcome("needs-shadow", None, lock_wait, time.perf_counter() - started,
                                     "static path could not certify every invariant", verdicts)
            cursor = connection.execute(sql)
            rowcount = cursor.rowcount
            if commit:
                connection.commit()
            else:
                connection.rollback()
            return LockedOutcome("executed-static", rowcount, lock_wait, time.perf_counter() - started, "", verdicts)
        except Exception as exc:  # noqa: BLE001 - any failure leaves nothing committed
            try:
                connection.rollback()
            except psycopg.Error:
                pass  # the connection is gone (backend terminated, server crash): the server rolled back
            return LockedOutcome("error", None, 0.0, time.perf_counter() - started, f"{type(exc).__name__}: {exc}")
        finally:
            connection.close()

    def _probe_under_lock(self, connection, probe, sql, tables, pinned, static, commit, lock_wait, started,
                          verdicts) -> "LockedOutcome | str":
        """Tier 2 (see the module docstring).  Returns the outcome if the probe decides, otherwise a
        short reason, with the transaction still usable (the probe's queries run under savepoints)."""
        from invariantguard.extensions.count_probe import invariant_verdict

        unarmed = sorted(set(tables) - set(pinned))
        if unarmed:
            return "unprotected " + ",".join(unarmed)
        result = probe.probe(sql)
        if result.status != "exact":
            return f"{result.status} ({result.reason[:120]})"
        if not set(result.counts) <= set(pinned):  # counted a relation outside the armed lock set
            return "counted an unlocked relation"
        outcome: list[str] = []
        for action, invariant, verdict in static:
            if verdict is Verdict.SATISFIED:
                outcome.append("satisfied")
                continue
            outcome.append(invariant_verdict(result, invariant, action.op_type.value))
        trail = verdicts + [f"probe:{v}" for v in outcome]
        if "violated" in outcome:
            connection.rollback()
            bad = next(inv for (_, inv, _), v in zip(static, outcome) if v == "violated")
            return LockedOutcome("probe-violation", None, lock_wait, time.perf_counter() - started,
                                 f"{bad.invariant_id}: probe counts {result.counts}", trail)
        if any(v != "satisfied" for v in outcome):
            return "undecided"
        cursor = connection.execute(sql)
        rowcount = cursor.rowcount
        if commit:
            connection.commit()
        else:
            connection.rollback()
        return LockedOutcome("executed-probe", rowcount, lock_wait, time.perf_counter() - started,
                             f"probe {result.seconds * 1000:.1f} ms", trail)

    def _trial_under_lock(self, connection, actions, tables, pinned, invariant_tables, commit,
                          lock_wait, started, verdicts) -> LockedOutcome:
        """PO-E2: checked execution inside the locked transaction (see the module docstring).
        The caller's ``except`` rolls back on any exception (fail closed)."""
        def refuse(status: str, detail: str) -> LockedOutcome:
            connection.rollback()
            return LockedOutcome(status, None, lock_wait, time.perf_counter() - started, detail, verdicts)

        if invariant_tables is None:
            return refuse("refused-unprotected", "a relevant invariant does not name the tables it reads; "
                                                 "they cannot be locked (fail closed)")
        unarmed = sorted(set(tables) - set(pinned))
        if unarmed:
            return refuse("refused-unprotected", "no armed watermark trigger on " + ", ".join(unarmed)
                          + ": writers to it would not be blocked (fail closed)")
        shadow = self.stack.engine.shadow_executor
        relevant = [self.stack.engine.relevance_filter(action, self.invariants) for action in actions]
        if any(not r for r in relevant):
            return refuse("trial-undecided", "an action matches no declared invariant (nothing to check)")
        connection.execute(
            psycopg.sql.SQL("SET LOCAL statement_timeout = {}").format(
                psycopg.sql.Literal(f"{shadow.statement_timeout_ms}ms")))
        connection.execute("SAVEPOINT ig_trial")
        reports = shadow.run_steps(connection, list(actions), relevant, [])
        evidence = [e for report in reports for e in report.evidence]
        verdicts = verdicts + [f"trial:{e.verdict.value}" for e in evidence]
        if any(e.verdict is Verdict.VIOLATED for e in evidence):
            bad = next(e for e in evidence if e.verdict is Verdict.VIOLATED)
            return refuse("trial-violation", f"{bad.invariant_id}: {bad.explanation}")
        expected = sum(len(r) for r in relevant)
        if len(reports) != len(actions) or len(evidence) != expected or \
                any(e.verdict is not Verdict.SATISFIED for e in evidence):
            return refuse("trial-undecided", "the trial run could not show every invariant satisfied (fail closed)")
        connection.execute("RELEASE SAVEPOINT ig_trial")
        rowcount = reports[-1].affected_rows if reports else None
        if commit:
            connection.commit()
        else:
            connection.rollback()
        return LockedOutcome("executed-trial", rowcount, lock_wait, time.perf_counter() - started, "", verdicts)


def overall_is_safe(result) -> bool:
    return result.overall is OverallVerdict.SAFE
