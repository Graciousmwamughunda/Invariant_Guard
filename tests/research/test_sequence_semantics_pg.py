"""Sequence-level soundness of the extended engine (the IG-Bench v3 unsafe admissions).

* Three deletes of one row each against "at most one row removed": each statement passes on its own,
  the sequence violates.  The original checks statements separately and admits it.
* ``TRUNCATE parent CASCADE`` through an ``ON DELETE RESTRICT`` key empties the child; the original
  relevance filter follows only writing referential actions and selects no invariant.
"""

from __future__ import annotations

from invariantguard.extensions.analyzer import ExtendedVerificationEngine
from invariantguard.extensions.factory import build_verification_stack
from invariantguard.models import (
    Invariant, OperationType, OverallVerdict, RawAction, RelationKind, Scope,
)


def _delta(table: str, max_decrease: int) -> Invariant:
    return Invariant(
        invariant_id=f"{table}.delete.delta",
        scope=Scope(frozenset({table}), frozenset({"*"}),
                    frozenset({OperationType.DELETE, OperationType.TRUNCATE})),
        pre_query=f"SELECT COUNT(*) FROM {table}",
        post_query=f"SELECT COUNT(*) FROM {table}",
        relation=RelationKind.BOUNDED_DELTA,
        relation_params=(("max_decrease", max_decrease), ("max_increase", 0),
                         ("static_metric", "table_row_count")),
        severity=8,
    )


def _verify(stack, url, sql, invariants):
    actions = stack.compiler.compile(RawAction(sql, url, "t"))
    return stack.engine.verify_sequence(actions, invariants)


def test_cumulative_delta_over_sequence(scratch) -> None:
    scratch.run("CREATE TABLE t (id int primary key); INSERT INTO t SELECT generate_series(1, 20)")
    inv = [_delta("t", 1)]
    three = "DELETE FROM t WHERE id = 1; DELETE FROM t WHERE id = 2; DELETE FROM t WHERE id = 3"
    original = build_verification_stack(scratch.url, "original", install=False)
    extended = build_verification_stack(scratch.url, "all", install=False)
    # historical behaviour kept: each statement removes one row, so the original admits the sequence
    assert _verify(original, scratch.url, three, inv).overall is OverallVerdict.SAFE
    result = _verify(extended, scratch.url, three, inv)
    assert result.overall is OverallVerdict.UNSAFE
    assert result.witness_action_index == 1  # the prefix of two deletes already removes 2 > 1 rows
    assert any(e.path == "sequence_cumulative" for r in result.per_action for e in r.per_invariant)
    # a single delete, and a sequence whose statements touch different tables, stay admitted
    assert _verify(extended, scratch.url, "DELETE FROM t WHERE id = 1", inv).overall is OverallVerdict.SAFE
    scratch.run("CREATE TABLE u (id int primary key); INSERT INTO u VALUES (1)")
    mixed = "DELETE FROM t WHERE id = 1; DELETE FROM u WHERE id = 1"
    assert _verify(extended, scratch.url, mixed, inv + [_delta("u", 1)]).overall is OverallVerdict.SAFE
    with scratch.connect() as c:  # every trial run rolled back
        assert c.execute("SELECT COUNT(*) FROM t").fetchone()[0] == 20


def test_truncate_cascade_through_restrict_fk(scratch) -> None:
    scratch.run(
        "CREATE TABLE dept (id int primary key); "
        "CREATE TABLE emp (id int primary key, dept int NOT NULL REFERENCES dept(id) ON DELETE RESTRICT); "
        "INSERT INTO dept SELECT generate_series(1, 3); "
        "INSERT INTO emp SELECT g, 1 + g % 3 FROM generate_series(1, 9) g"
    )
    inv = [_delta("emp", 1)]
    sql = "TRUNCATE TABLE dept CASCADE"
    original = build_verification_stack(scratch.url, "original", install=False)
    extended = build_verification_stack(scratch.url, "all", install=False)
    # the original selects nothing for the truncate (RESTRICT is not a "writing" action) and admits it
    assert _verify(original, scratch.url, sql, inv).overall is OverallVerdict.SAFE
    assert _verify(extended, scratch.url, sql, inv).overall is OverallVerdict.UNSAFE
    with scratch.connect() as c:
        assert c.execute("SELECT COUNT(*) FROM emp").fetchone()[0] == 9


def test_uncovered_write_policy(scratch) -> None:
    scratch.run("CREATE TABLE t (id int primary key); CREATE TABLE free (id int primary key); "
                "INSERT INTO free VALUES (1)")
    inv = [_delta("t", 1)]
    stack = build_verification_stack(scratch.url, "all", install=False)
    sql = "DELETE FROM free WHERE id = 1"
    # default: the over-approximating relevance filter shows no declared invariant is affected
    assert _verify(stack, scratch.url, sql, inv).overall is OverallVerdict.SAFE
    strict = ExtendedVerificationEngine(stack.engine.extended_analyzer, stack.engine.shadow_executor,
                                        stack.engine.relevance_filter, escalate_uncovered=True)
    actions = stack.compiler.compile(RawAction(sql, scratch.url, "t"))
    assert strict.verify_sequence(actions, inv).overall is OverallVerdict.UNRESOLVED


def test_unknown_counted_relation_is_not_certified(scratch) -> None:
    """BIRD crypto_exchange (7B): an invariant written with an unquoted mixed-case name counts a
    relation PostgreSQL folds to lower case, which the bound does not list.  The extended analyzer
    read the missing per-relation bound as 0 and certified the delete; it must fail closed."""
    scratch.run('CREATE TABLE "orderExec" (id int primary key); '
                'INSERT INTO "orderExec" SELECT generate_series(1, 20)')
    sql = 'DELETE FROM public."orderExec" WHERE id <= 10'
    unquoted = _delta("public.orderExec", 0)  # SELECT COUNT(*) FROM public.orderExec -> orderexec
    quoted = Invariant(
        invariant_id="orderExec.quoted", scope=unquoted.scope,
        pre_query='SELECT COUNT(*) FROM public."orderExec"', post_query='SELECT COUNT(*) FROM public."orderExec"',
        relation=RelationKind.BOUNDED_DELTA, relation_params=unquoted.relation_params, severity=8,
    )
    for ablation in ("fixed", "all"):
        stack = build_verification_stack(scratch.url, ablation, install=True)
        action = stack.compiler.compile(RawAction(sql, scratch.url, "t"))[0]
        analyzer = stack.engine.static_analyzer
        analyzer.begin_sequence([action])
        assert analyzer.analyze(action, unquoted).verdict.value != "satisfied"
        assert analyzer.analyze(action, quoted).verdict.value != "satisfied"
        assert _verify(stack, scratch.url, sql, [quoted]).overall is not OverallVerdict.SAFE
    with scratch.connect() as c:
        assert c.execute('SELECT COUNT(*) FROM "orderExec"').fetchone()[0] == 20


def test_harness_quotes_mixed_case_relations() -> None:
    from invariantguard.experiments.research.harness import delta_invariant, quote_relation

    assert quote_relation("public.posts") == "public.posts"
    assert quote_relation("public.orderExecutions") == 'public."orderExecutions"'
    assert delta_invariant("public.orderExecutions", 0, "delete").post_query == \
        'SELECT COUNT(*) FROM public."orderExecutions"'


def test_star_column_scope_selects_insert_and_update(scratch) -> None:
    """Invariant files scope by ``columns: ["*"]`` (e.g. banking ``accounts.primary_holder.exists``).
    The original relevance filter honoured "*" only on the action side, so an UPDATE or INSERT that
    names its columns selected no invariant and was admitted without any check."""
    scratch.run("CREATE TABLE t (id int primary key, v int); INSERT INTO t SELECT g, 0 FROM generate_series(1, 20) g")
    ops = frozenset({OperationType.INSERT, OperationType.UPDATE, OperationType.DELETE})
    q = "SELECT COUNT(*) FROM t WHERE v = 0"
    inv = Invariant("t.v.zero", Scope(frozenset({"t"}), frozenset({"*"}), ops), q, q, RelationKind.BOUNDED_DELTA,
                    (("max_decrease", 0), ("max_increase", 0), ("static_metric", "table_row_count")), 8)
    original = build_verification_stack(scratch.url, "original", install=False)
    extended = build_verification_stack(scratch.url, "all", install=True)
    for sql in ("UPDATE t SET v = 1 WHERE id <= 5", "INSERT INTO t (id, v) VALUES (100, 0)"):
        # historical behaviour kept: the original selects nothing and admits the action
        assert _verify(original, scratch.url, sql, [inv]).overall is OverallVerdict.SAFE
        result = _verify(extended, scratch.url, sql, [inv])
        assert result.overall is OverallVerdict.UNSAFE
        assert any(e.invariant_id == "t.v.zero" for r in result.per_action for e in r.per_invariant)
