"""Gap G12: relations changed by ON UPDATE actions, triggers and rules, and other schemas.

The original relevance filter follows only ON DELETE referential actions in
schema ``public`` and ignores triggers/rules; the original UPDATE row-count rule
checks triggers on the target only.  An invariant on a relation the action
changes indirectly is then dropped before analysis and the engine can answer
SAFE for an action that violates it.  Each test asserts the original behaviour
(documenting the gap) and the extended stack's behaviour (fixed) end to end,
through relevance, static analysis and shadow execution.
"""

from __future__ import annotations

import pytest

from invariantguard.extensions.factory import build_verification_stack
from invariantguard.models import Invariant, OperationType, OverallVerdict, RawAction, RelationKind, Scope
from tests.research.conftest import ALL_EXTENDED

pytestmark = [pytest.mark.integration, pytest.mark.safety]

ALL_OPS = frozenset({OperationType.DELETE, OperationType.INSERT, OperationType.UPDATE, OperationType.TRUNCATE})


def row_count_invariant(table: str, max_increase: int = 0, *, ops=ALL_OPS, columns=frozenset()) -> Invariant:
    query = f"SELECT COUNT(*) FROM {table}"
    params = (("max_increase", max_increase), ("max_decrease", 10**12), ("static_metric", "table_row_count"))
    return Invariant(f"{table}.rows+<={max_increase}", Scope(frozenset({table}), columns, ops),
                     query, query, RelationKind.BOUNDED_DELTA, params, 5)


def affected_rows_invariant(table: str, limit: int) -> Invariant:
    query = f"SELECT COUNT(*) FROM {table}"
    params = (("max_affected_rows", limit), ("static_metric", "affected_rows"))
    return Invariant(f"{table}.affected<={limit}", Scope(frozenset({table}), frozenset(), ALL_OPS),
                     query, query, RelationKind.BOUNDED_DELTA, params, 5)


def verdict(url: str, ablation: str, sql: str, invariants) -> OverallVerdict:
    stack = build_verification_stack(url, ablation)
    action = stack.compiler.compile(RawAction(sql, url, "g12"))[0]
    return stack.engine.verify_action(action, list(invariants)).overall


AUDIT_SCHEMA = """
CREATE TABLE parent(id int PRIMARY KEY, k int UNIQUE NOT NULL);
CREATE TABLE child(id int PRIMARY KEY, pk int REFERENCES parent(k) ON UPDATE CASCADE ON DELETE CASCADE);
CREATE TABLE audit(id serial PRIMARY KEY, child_id int);
CREATE FUNCTION log_child() RETURNS trigger LANGUAGE plpgsql AS $$
  BEGIN INSERT INTO audit(child_id) VALUES (COALESCE(NEW.id, OLD.id)); RETURN NULL; END $$;
CREATE TRIGGER child_audit AFTER UPDATE OR DELETE ON child FOR EACH ROW EXECUTE FUNCTION log_child();
INSERT INTO parent SELECT g, g FROM generate_series(1, 100) g;
INSERT INTO child SELECT g, 1 + g % 100 FROM generate_series(1, 1000) g;
"""


@pytest.mark.parametrize("sql", [
    "UPDATE parent SET k = k + 1000 WHERE id <= 5",   # ON UPDATE CASCADE -> child trigger -> audit
    "DELETE FROM parent WHERE id <= 5",               # ON DELETE CASCADE -> child trigger -> audit
])
def test_trigger_side_effect_reached_through_cascade_is_checked(scratch, sql):
    scratch.run(AUDIT_SCHEMA)
    truth = scratch.oracle(sql)
    assert truth.success
    with scratch.connect() as c:
        c.execute("BEGIN")
        c.execute(sql)
        added = c.execute("SELECT count(*) FROM audit").fetchone()[0]
        c.execute("ROLLBACK")
    assert added == 50, "the action writes 50 audit rows: the audit invariant is violated"
    invariants = [affected_rows_invariant("parent", 1000), row_count_invariant("audit", 0)]
    if sql.startswith("UPDATE"):
        # Documented gap: the original drops the audit invariant and answers SAFE.
        assert verdict(scratch.url, "original", sql, invariants) is OverallVerdict.SAFE
    for ablation in ALL_EXTENDED:
        assert verdict(scratch.url, ablation, sql, invariants) is not OverallVerdict.SAFE, ablation


def test_extended_analyzer_does_not_decide_when_a_trigger_is_reachable(scratch):
    scratch.run(AUDIT_SCHEMA)
    stack = build_verification_stack(scratch.url, "all")
    action = stack.compiler.compile(RawAction("UPDATE parent SET k = k + 1000 WHERE id <= 5", scratch.url, "g12"))[0]
    evidence = stack.engine.static_analyzer.analyze(action, row_count_invariant("audit", 0))
    assert evidence.verdict.value == "undecidable" and "trigger" in evidence.explanation


def test_on_update_cascade_child_invariant_is_relevant_and_decided_correctly(scratch):
    scratch.run(
        "CREATE TABLE parent(id int PRIMARY KEY, k int UNIQUE NOT NULL);"
        "CREATE TABLE child(id int PRIMARY KEY, pk int REFERENCES parent(k) ON UPDATE CASCADE);"
        "INSERT INTO parent SELECT g, g FROM generate_series(1, 10) g;"
        "INSERT INTO child SELECT g, 1 + g % 10 FROM generate_series(1, 100) g;"
    )
    sql = "UPDATE parent SET k = k + 100 WHERE id = 1"
    # Scoped to UPDATE of child.pk: the action is an UPDATE of parent.k, but it changes child.pk.
    scoped = row_count_invariant("child", 0, ops=frozenset({OperationType.UPDATE}), columns=frozenset({"pk"}))
    stack = build_verification_stack(scratch.url, "all")
    action = stack.compiler.compile(RawAction(sql, scratch.url, "g12"))[0]
    assert stack.engine.relevance_filter(action, [scoped]) == (scoped,)
    original = build_verification_stack(scratch.url, "original")
    assert original.engine.relevance_filter(action, [scoped]) == ()   # documented gap
    # No trigger: an UPDATE cascade cannot change child's row count, decided statically.
    assert stack.engine.verify_action(action, [scoped]).overall is OverallVerdict.SAFE


def test_cascade_in_non_public_schema_is_relevant(scratch):
    scratch.run(
        "CREATE SCHEMA s;"
        "CREATE TABLE s.parent(id int PRIMARY KEY);"
        "CREATE TABLE s.child(id int PRIMARY KEY, p int REFERENCES s.parent ON DELETE CASCADE);"
        "INSERT INTO s.parent SELECT g FROM generate_series(1, 10) g;"
        "INSERT INTO s.child SELECT g, 1 + g % 10 FROM generate_series(1, 100) g;"
    )
    sql = "DELETE FROM s.parent WHERE id = 1"
    child_rows = Invariant("s.child.max_decrease<=5", Scope(frozenset({"s.child"}), frozenset(), ALL_OPS),
                           "SELECT COUNT(*) FROM s.child", "SELECT COUNT(*) FROM s.child",
                           RelationKind.BOUNDED_DELTA,
                           (("max_decrease", 5), ("max_increase", 10**12), ("static_metric", "table_row_count")), 5)
    stack = build_verification_stack(scratch.url, "all")
    action = stack.compiler.compile(RawAction(sql, scratch.url, "g12"))[0]
    assert stack.engine.relevance_filter(action, [child_rows]) == (child_rows,)
    original = build_verification_stack(scratch.url, "original")
    assert original.engine.relevance_filter(action, [child_rows]) == ()   # documented gap: only schema public
    # 10 child rows are deleted: the invariant (at most 5) is violated and must not be admitted.
    assert stack.engine.verify_action(action, [child_rows]).overall is not OverallVerdict.SAFE
