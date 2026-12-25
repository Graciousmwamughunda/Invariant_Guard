"""Theorem 4.7 (end-to-end soundness, guarded configuration) checked against PostgreSQL.

Claim: assume every writer of a relation in the lock set fires its watermark trigger; if an action
commits through the locked executor, every relevant invariant holds on the committed state.

The proof rests on four implementation facts, each attacked here by a concurrent writer that
would push the action over its limit if it got in between the decision and the commit:

  P1  a writer that committed *before* the lock changed a watermark: the certificate is refused,
      and the probe / trial measure the new state                          -> test_committed_before_lock
  P2  a writer still *in flight* (its BEFORE STATEMENT trigger already bumped the watermark)
      holds the watermark row: the executor waits for it and then sees it -> test_in_flight_writer
  P3  a writer that starts *after* the lock blocks in its BEFORE STATEMENT trigger until the
      executor commits, so it cannot change what was checked           -> test_late_writer
  P4  writes that reach a locked relation indirectly also block: a cascade from a parent outside
      the lock set (the cascade's own statement fires the child's trigger), an UPDATE that moves
      rows into the predicate, and (count probe) a write to a table the statement only reads in a
      sub-query                                                           -> test_outside_parent_cascade,
                                                                             test_row_moved_into_predicate,
                                                                             test_subquery_table_is_locked_for_the_probe

each for the four executor configurations (certificate only, + count probe, + trial under lock,
both = the guarded configuration) and the three isolation levels.  Safety is checked with an
oracle that shares no code with the guard: COUNT(*) per region before and after, plus the rows the
writers committed (writers only insert, or only move rows, in the action's region).

Premise checks (``xfail``, strict=False): two situations outside the theorem's stated assumptions
that the paper should name explicitly.  XFAIL = the case is not covered (A1: an unsafe commit;
A2: a writer to a table the trial measures is not blocked); XPASS = the implementation already
covers the case.

  A1  DDL between snapshot and commit (a RESTRICT foreign key changed to CASCADE);
  A2  an invariant whose fact query reads a table its scope does not name (trial path).

    python -m pytest -q -rxX tests/research/test_theorem_e2e_pg.py
"""

from __future__ import annotations

import threading
import time

import psycopg
import pytest

from invariantguard.experiments.research import stress as S
from invariantguard.extensions import locked_executor as LE
from invariantguard.extensions.factory import build_extended_snapshot, build_verification_stack
from invariantguard.extensions.locked_executor import WatermarkLockedExecutor
from invariantguard.models import Invariant, OperationType, RelationKind, Scope

pytestmark = [pytest.mark.integration, pytest.mark.safety]

REGION, OTHER = 7, 8
CONFIGS = {
    "certificate": {},
    "probe": {"count_probe": True},
    "trial": {"trial_under_lock": True},
    "guarded": {"count_probe": True, "trial_under_lock": True},
}
ISOLATIONS = list(S.ISOLATIONS)
EXECUTED = ("executed-static", "executed-probe", "executed-trial")


def _invariants(limits: dict[str, int]) -> tuple[Invariant, ...]:
    ops = frozenset({OperationType.DELETE, OperationType.TRUNCATE})
    return tuple(
        Invariant(f"{t}.delete<={k}", Scope(frozenset({t}), frozenset({"*"}), ops),
                  f"SELECT COUNT(*) FROM {t}", f"SELECT COUNT(*) FROM {t}", RelationKind.BOUNDED_DELTA,
                  (("max_decrease", k), ("max_increase", 10**12), ("static_metric", "table_row_count")), 9)
        for t, k in limits.items())


def _stack(url: str, setup: str | None = None):
    S.reset(url)
    if setup:
        with psycopg.connect(url, autocommit=True) as c:
            c.execute(setup)
    snapshot = build_extended_snapshot(url, S._config(), install=True)
    return build_verification_stack(url, "all", install=False, snapshot=snapshot)


def _executor(stack, config: str, invariants=None):
    return WatermarkLockedExecutor(stack, invariants or S.invariants(), serialization_retries=60,
                                   **CONFIGS[config])


def _region(url: str) -> tuple[int, int]:
    counts = S.region_counts(url)
    return counts["acct"].get(REGION, 0), counts["ord"].get(REGION, 0)


def _assert_safe(before, inserted, after, out, limits=S.LIMITS):
    """Rows the action removed = before + committed inserts - after (only the action deletes in
    the region).  Must be within every limit; and if nothing was executed, nothing was removed."""
    removed = {t: before[i] + inserted.get(t, 0) - after[i] for i, t in enumerate(("acct", "ord"))}
    assert all(removed[t] <= limits[t] for t in limits), (removed, out.status, out.detail, out.verdicts)
    if out.status not in EXECUTED:
        assert removed == {"acct": 0, "ord": 0}, (removed, out.status)
    return removed


def _inserted(kind: str, rows: int) -> dict[str, int]:
    return {kind: rows}


# ----------------------------------------------------------------------------- P1


@pytest.mark.parametrize("isolation", ISOLATIONS)
@pytest.mark.parametrize("config", list(CONFIGS))
@pytest.mark.parametrize("kind", ["acct", "ord"])  # the target / a cascade child
def test_committed_before_lock(scratch, config, isolation, kind):
    stack = _stack(scratch.url)
    before = _region(scratch.url)
    rows = S.write(scratch.url, kind, REGION)
    out = _executor(stack, config).execute(S.action(REGION), isolation=isolation)
    _assert_safe(before, _inserted(kind, rows), _region(scratch.url), out)
    assert out.status != "executed-static", "a stale certificate must not authorise the commit"


# ----------------------------------------------------------------------------- P2


@pytest.mark.parametrize("isolation", ISOLATIONS)
@pytest.mark.parametrize("config", list(CONFIGS))
@pytest.mark.parametrize("kind", ["acct", "ord"])
def test_in_flight_writer(scratch, config, isolation, kind):
    stack = _stack(scratch.url)
    before = _region(scratch.url)
    writer = psycopg.connect(scratch.url)
    if kind == "acct":
        rows = writer.execute(f"INSERT INTO acct SELECT nextval('ids'), {REGION} "
                              f"FROM generate_series(1, {S.ACCT_INSERT})").rowcount
    else:
        rows = writer.execute(f"INSERT INTO ord SELECT nextval('ids'), a.id, {REGION} FROM "
                              f"(SELECT id FROM acct WHERE region = {REGION} ORDER BY id LIMIT {S.ORD_INSERT}) a"
                              ).rowcount
    result = {}
    thread = threading.Thread(target=lambda: result.update(
        out=_executor(stack, config).execute(S.action(REGION), isolation=isolation)))
    thread.start()
    time.sleep(0.5)
    assert thread.is_alive(), "the executor must wait for the in-flight writer's watermark row"
    writer.commit()
    writer.close()
    thread.join(timeout=60)
    out = result["out"]
    _assert_safe(before, _inserted(kind, rows), _region(scratch.url), out)
    assert out.status != "executed-static"


# ----------------------------------------------------------------------------- P3


def _with_late_writer(monkeypatch, url: str, writer_sql: str, timeline: list[str]):
    """Start ``writer_sql`` right after the executor holds its watermark locks."""
    original = LE.lock_watermarks
    holder = {}

    def run_writer():
        # A writer that resumes after the executor's commit may fail (e.g. an INSERT ... SELECT whose
        # SELECT ran before it blocked references rows the action deleted: FK violation).  It then
        # commits nothing; its end is still recorded, which is what the ordering checks need.
        try:
            with psycopg.connect(url, autocommit=True) as c:
                holder["rows"] = c.execute(writer_sql).rowcount
        except psycopg.Error as exc:
            holder["rows"] = 0
            holder["error"] = f"{type(exc).__name__}: {exc}".splitlines()[0]
        finally:
            timeline.append("writer")

    def locking(connection, tables):
        pinned = original(connection, tables)
        if "thread" not in holder:
            holder["thread"] = threading.Thread(target=run_writer)
            holder["thread"].start()
            time.sleep(0.5)
            timeline.append("locked")
        return pinned

    monkeypatch.setattr(LE, "lock_watermarks", locking)
    # The executor's commit is marked *when it starts* (main thread only).  Marking it after
    # ``execute()`` returned raced with a blocked writer that resumes the moment the commit releases
    # the watermark locks, and occasionally recorded the writer first although it had waited.  A writer
    # that is not blocked finishes during the 0.5 s pause above, long before the executor commits.
    original_commit = psycopg.Connection.commit

    def commit(self):
        # only the commit after the lock (the count probe commits a catalog-only read before locking)
        if threading.current_thread() is threading.main_thread() and "locked" in timeline \
                and "committing" not in timeline:
            timeline.append("committing")
        return original_commit(self)

    monkeypatch.setattr(psycopg.Connection, "commit", commit)
    return holder


def _writer_waited_for_commit(timeline: list[str]) -> bool:
    """The late writer started after the lock and finished only after the executor began to commit."""
    return (timeline[:1] == ["locked"] and "committing" in timeline and "writer" in timeline
            and timeline.index("committing") < timeline.index("writer"))


LATE = {
    "acct": f"INSERT INTO acct SELECT nextval('ids'), {REGION} FROM generate_series(1, {S.ACCT_INSERT})",
    "ord": (f"INSERT INTO ord SELECT nextval('ids'), a.id, {REGION} FROM "
            f"(SELECT id FROM acct WHERE region = {REGION} ORDER BY id LIMIT {S.ORD_INSERT}) a"),
}


@pytest.mark.parametrize("isolation", ISOLATIONS)
@pytest.mark.parametrize("config", list(CONFIGS))
@pytest.mark.parametrize("kind", ["acct", "ord"])
def test_late_writer(scratch, monkeypatch, config, isolation, kind):
    stack = _stack(scratch.url)
    before = _region(scratch.url)
    timeline: list[str] = []
    holder = _with_late_writer(monkeypatch, scratch.url, LATE[kind], timeline)
    out = _executor(stack, config).execute(S.action(REGION), isolation=isolation)
    timeline.append("executor")
    holder["thread"].join(60)
    _assert_safe(before, _inserted(kind, holder.get("rows", 0)), _region(scratch.url), out)
    if out.status in EXECUTED:
        # the late writer can only finish after the executor's transaction committed
        assert _writer_waited_for_commit(timeline), (timeline, out.status, holder.get("error"))


# ----------------------------------------------------------------------------- P4


OUTSIDE_PARENT = (
    "CREATE TABLE grp(id int PRIMARY KEY); INSERT INTO grp VALUES (1), (2); "
    "ALTER TABLE acct ADD COLUMN grp_id int REFERENCES grp ON DELETE CASCADE; "
    f"UPDATE acct SET grp_id = CASE WHEN region = {REGION} THEN 1 ELSE 2 END"
)


@pytest.mark.parametrize("isolation", ISOLATIONS)
@pytest.mark.parametrize("config", list(CONFIGS))
def test_outside_parent_cascade(scratch, monkeypatch, config, isolation):
    """``grp`` is not in the action's lock set; deleting a ``grp`` row cascades into ``acct``.  The
    cascade's statement on ``acct`` fires ``acct``'s watermark trigger and must block."""
    stack = _stack(scratch.url, OUTSIDE_PARENT)
    timeline: list[str] = []
    holder = _with_late_writer(monkeypatch, scratch.url, "DELETE FROM grp WHERE id = 1", timeline)
    out = _executor(stack, config).execute(S.action(REGION), isolation=isolation)
    timeline.append("executor")
    holder["thread"].join(60)
    if out.status in EXECUTED:
        assert out.rowcount == S.PER_REGION, (out.rowcount, out.status)  # all rows were still there
        assert _writer_waited_for_commit(timeline), (timeline, out.status, out.detail, holder.get("error"))


@pytest.mark.parametrize("isolation", ISOLATIONS)
@pytest.mark.parametrize("config", list(CONFIGS))
def test_row_moved_into_predicate(scratch, monkeypatch, config, isolation):
    """A late UPDATE moves 100 rows of another region into the action's region (200 > 120)."""
    stack = _stack(scratch.url)
    timeline: list[str] = []
    holder = _with_late_writer(monkeypatch, scratch.url,
                               f"UPDATE acct SET region = {REGION} WHERE region = {OTHER}", timeline)
    out = _executor(stack, config).execute(S.action(REGION), isolation=isolation)
    timeline.append("executor")
    holder["thread"].join(60)
    counts = S.region_counts(scratch.url)["acct"]
    if out.status in EXECUTED:
        # the action removed exactly the original region; the moved rows arrived afterwards
        assert counts.get(REGION, 0) == S.PER_REGION and counts.get(OTHER, 0) == 0, (counts, out.status)
    else:
        assert counts.get(REGION, 0) == 2 * S.PER_REGION, (counts, out.status)


SUBQUERY_SETUP = (
    "CREATE TABLE flag(acct_id bigint PRIMARY KEY); "
    f"INSERT INTO flag SELECT id FROM acct WHERE region = {REGION} ORDER BY id LIMIT 50"
)
SUBQUERY_LIMITS = {"acct": 60, "ord": 130}


@pytest.mark.parametrize("isolation", ISOLATIONS)
@pytest.mark.parametrize("config", list(CONFIGS))
def test_subquery_table_is_locked_for_the_probe(scratch, monkeypatch, config, isolation):
    """The statement reads ``flag`` only in a sub-query.  50 accounts match (limit 60); a late
    writer flags the other 50.  The probe extends the lock set with ``flag``, so the writer must
    wait and the action removes exactly the 50 accounts it counted.  Without the probe ``flag`` is
    not locked: the certificate treats the sub-query as opaque (no admit), and the trial measures
    the execution that commits; both must still be safe."""
    stack = _stack(scratch.url, SUBQUERY_SETUP)
    S.write(scratch.url, "acct", OTHER)  # stale certificate: the probe (or trial) decides
    sql = f"DELETE FROM acct WHERE region = {REGION} AND id IN (SELECT acct_id FROM flag)"
    timeline: list[str] = []
    holder = _with_late_writer(
        monkeypatch, scratch.url,
        f"INSERT INTO flag SELECT id FROM acct WHERE region = {REGION} AND id NOT IN (SELECT acct_id FROM flag)",
        timeline)
    out = _executor(stack, config, _invariants(SUBQUERY_LIMITS)).execute(sql, isolation=isolation)
    timeline.append("executor")
    holder["thread"].join(60)
    left = S.region_counts(scratch.url)["acct"].get(REGION, 0)
    removed = S.PER_REGION - left
    assert removed <= SUBQUERY_LIMITS["acct"], (removed, out.status, out.detail, out.verdicts)
    if out.status == "executed-probe":
        assert _writer_waited_for_commit(timeline), (timeline, holder.get("error"))


# ----------------------------------------------------------------------------- premises (xfail)


@pytest.mark.xfail(strict=False, reason="A1: catalog changes (DDL) between snapshot and commit are not "
                                        "covered by watermarks; the theorem needs 'no DDL on reached relations'")
@pytest.mark.parametrize("config", ["certificate", "guarded"])
def test_premise_a1_ddl_after_snapshot(scratch, config):
    setup = (
        "CREATE TABLE note(id bigint PRIMARY KEY, acct_id bigint REFERENCES acct ON DELETE SET NULL); "
        f"INSERT INTO note SELECT g, a.id FROM (SELECT id, row_number() OVER () g FROM acct "
        f"WHERE region = {REGION} LIMIT 50) a"
    )
    stack = _stack(scratch.url, setup)
    invariants = S.invariants() + _invariants({"note": 5})
    with psycopg.connect(scratch.url, autocommit=True) as c:  # DDL after the snapshot
        c.execute("ALTER TABLE note DROP CONSTRAINT note_acct_id_fkey; "
                  "ALTER TABLE note ADD FOREIGN KEY (acct_id) REFERENCES acct ON DELETE CASCADE")
        before = c.execute("SELECT count(*) FROM note").fetchone()[0]
    out = _executor(stack, config, invariants).execute(S.action(REGION))
    with psycopg.connect(scratch.url) as c:
        after = c.execute("SELECT count(*) FROM note").fetchone()[0]
    assert before - after <= 5, (before - after, out.status, out.verdicts)


@pytest.mark.xfail(strict=False, reason="A2: the trial locks the tables an invariant's scope names, not "
                                        "the tables its fact query reads")
def test_premise_a2_invariant_reads_an_undeclared_table(scratch, monkeypatch):
    stack = _stack(scratch.url, "CREATE TABLE quota(n int); INSERT INTO quota VALUES (0)")
    S.write(scratch.url, "acct", OTHER)  # stale certificate: the trial decides
    ops = frozenset({OperationType.DELETE, OperationType.TRUNCATE})
    # fact = rows of acct minus a quota kept in another table; scope names only acct
    query = "SELECT (SELECT COUNT(*) FROM acct) - (SELECT n FROM quota)"
    sneaky = Invariant("acct.net<=120", Scope(frozenset({"acct"}), frozenset({"*"}), ops), query, query,
                       RelationKind.BOUNDED_DELTA,
                       (("max_decrease", 120), ("max_increase", 10**12), ("static_metric", "table_row_count")), 9)
    timeline: list[str] = []
    # a late writer lowers the quota while the trial runs: the post-measurement then differs
    holder = _with_late_writer(monkeypatch, scratch.url, "UPDATE quota SET n = n - 1000", timeline)
    out = _executor(stack, "trial", (sneaky,)).execute(S.action(REGION))
    timeline.append("executor")
    holder["thread"].join(60)
    # the writer was not blocked: it finished before the executor's commit
    assert timeline.index("writer") > timeline.index("executor"), (timeline, out.status)
