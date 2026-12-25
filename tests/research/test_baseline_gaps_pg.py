"""Soundness gaps of the ORIGINAL provider, reproduced on PostgreSQL.

Each test asserts that the untouched original ``CertifiedBoundProvider``
returns a *certified* bound strictly below the exact oracle (documenting the
gap; the tests would fail if the original were silently changed) and that the
extended provider in every ablation configuration is sound for the same
action.  See ``docs/original_soundness_theorem.md`` (gaps G1-G11; G12 in ``test_write_effects_pg.py``).
"""

from __future__ import annotations

import pytest

from tests.research.conftest import ALL_EXTENDED

pytestmark = [pytest.mark.integration, pytest.mark.safety]


def _assert_gap_and_fix(scratch, sql: str, op: str) -> None:
    truth = scratch.oracle(sql)
    assert truth.success, truth.error
    actual = truth.total_affected(op)
    original = scratch.original()(sql)
    assert original.certified and original.value < actual, (
        f"expected the original provider to underestimate {sql!r}: bound {original.value} vs actual {actual}"
    )
    snapshot = scratch.snapshot()
    for ablation in ALL_EXTENDED:
        bound = scratch.extended(ablation, snapshot).bound_sql(sql)
        assert bound.certified
        assert bound.value >= actual, (ablation, bound.value, actual)
        assert bound.lower_value <= actual, (ablation, bound.lower_value, actual)


def test_self_referencing_cascade(scratch):
    scratch.run(
        "CREATE TABLE emp(id int PRIMARY KEY, mgr int REFERENCES emp(id) ON DELETE CASCADE);"
        "INSERT INTO emp SELECT g, CASE WHEN g = 1 THEN NULL ELSE g - 1 END FROM generate_series(1, 20) g;"
    )
    _assert_gap_and_fix(scratch, "DELETE FROM emp WHERE id = 1", "delete")


def test_composite_foreign_key_cascade(scratch):
    scratch.run(
        "CREATE TABLE p(a int, b int, PRIMARY KEY (a, b));"
        "CREATE TABLE c(id serial PRIMARY KEY, a int, b int, FOREIGN KEY (a, b) REFERENCES p ON DELETE CASCADE);"
        "INSERT INTO p SELECT g, g FROM generate_series(1, 10) g;"
        "INSERT INTO c(a, b) SELECT 1, 1 FROM generate_series(1, 50);"
    )
    _assert_gap_and_fix(scratch, "DELETE FROM p WHERE a = 1", "delete")


@pytest.mark.parametrize("sql,op", [
    ("UPDATE acct SET note = 'z' WHERE id = 7", "update"),
    ("DELETE FROM acct WHERE id = 7", "delete"),
])
def test_partial_unique_index_is_not_a_uniqueness_certificate(scratch, sql, op):
    scratch.run(
        "CREATE TABLE acct(id int, active bool, note text);"
        "CREATE UNIQUE INDEX acct_active_id ON acct(id) WHERE active;"
        "INSERT INTO acct SELECT 7, false, 'x' FROM generate_series(1, 30);"
        "INSERT INTO acct VALUES (7, true, 'y');"
    )
    _assert_gap_and_fix(scratch, sql, op)


def test_depth_cap_drops_deeper_descendants(scratch):
    statements = ["CREATE TABLE d0(id int PRIMARY KEY)", "INSERT INTO d0 VALUES (1)"]
    for i in range(1, 14):
        statements.append(f"CREATE TABLE d{i}(id int PRIMARY KEY, up int REFERENCES d{i-1}(id) ON DELETE CASCADE)")
        statements.append(f"INSERT INTO d{i} VALUES (1, 1)")
    scratch.run(";".join(statements))
    _assert_gap_and_fix(scratch, "DELETE FROM d0 WHERE id = 1", "delete")


def test_insert_select_is_not_bounded_by_target_cardinality(scratch):
    scratch.run(
        "CREATE TABLE small(id int);  INSERT INTO small VALUES (1), (2);"
        "CREATE TABLE big(id int);  INSERT INTO big SELECT generate_series(1, 500);"
    )
    sql = "INSERT INTO small SELECT id FROM big"
    truth = scratch.oracle(sql)
    original = scratch.original()(sql)
    assert original.certified and original.value < truth.total_affected("insert")
    for ablation in ALL_EXTENDED:
        bound = scratch.extended(ablation).bound_sql(sql)
        assert not bound.certified, "INSERT ... SELECT must fail closed"


def test_multi_table_truncate_bounds_only_the_first_table(scratch):
    scratch.run(
        "CREATE TABLE a_small(id int); INSERT INTO a_small VALUES (1);"
        "CREATE TABLE b_big(id int); INSERT INTO b_big SELECT generate_series(1, 300);"
    )
    _assert_gap_and_fix(scratch, "TRUNCATE a_small, b_big", "truncate")


def test_original_runner_watermark_reader_cannot_detect_staleness(scratch):
    """The original runner compares the snapshot with itself."""
    scratch.run("CREATE TABLE t(id int, k int); INSERT INTO t SELECT g, 1 FROM generate_series(1, 5) g;")
    bound_fn = scratch.original()
    before = bound_fn("DELETE FROM t WHERE k = 1")
    scratch.run("INSERT INTO t SELECT g, 1 FROM generate_series(6, 100) g")
    # Same original provider object state is rebuilt by scratch.original(); emulate the
    # runner: snapshot taken once, used after concurrent growth.
    from invariantguard.ir import IRCompiler
    from invariantguard.ir.postgres_metadata import PostgresSchemaLoader
    from invariantguard.models import RawAction
    from invariantguard.verifier.static_analyzer.bounds import CertifiedBoundProvider, SoundStatsSnapshot

    stale = SoundStatsSnapshot(
        table_rows={"public.t": 5}, max_frequencies={("public.t", "k"): 5},
        write_watermarks={"public.t": 1}, snapshot_epoch=1,
    )
    provider = CertifiedBoundProvider(stale, watermark_reader=lambda t, _s=stale: _s.write_watermarks.get(t))
    with scratch.connect() as c:
        schema = PostgresSchemaLoader().load(c)
    action = IRCompiler(schema).compile_one(RawAction("DELETE FROM t WHERE k = 1", "x", "y"))
    stale_bound = provider.affected_rows_upper(action, schema)
    truth = scratch.oracle("DELETE FROM t WHERE k = 1").total_affected("delete")
    assert before.value == 5
    assert stale_bound.certified and stale_bound.value < truth  # undetected staleness
    # The extended provider with real watermarks detects it.
    scratch.run("DELETE FROM t WHERE id > 5")
    provider_ext = scratch.extended("all")
    scratch.run("INSERT INTO t SELECT g, 1 FROM generate_series(6, 100) g")
    bound = provider_ext.bound_sql("DELETE FROM t WHERE k = 1")
    assert not bound.certified and bound.fail_kind == "stale"
