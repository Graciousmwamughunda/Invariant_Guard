"""The trial run enforces affected-rows limits on extended stacks (the original executor cannot:
an UPDATE leaves COUNT(*) unchanged, so an "update <= K rows" invariant always looked satisfied)."""

from __future__ import annotations

from invariantguard.experiments.research.harness import delta_invariant
from invariantguard.extensions.factory import build_verification_stack
from invariantguard.models import RawAction, Verdict


def _verdicts(stack, url, sql, invariants):
    action = stack.compiler.compile(RawAction(sql, url, "t"))[0]
    report = stack.engine.shadow_executor.execute_action(action, invariants)
    return [e.verdict for e in report.steps[0].evidence]


def test_update_row_limit_enforced_in_trial_run(scratch) -> None:
    scratch.run("CREATE TABLE t (id int primary key, v int); "
                "INSERT INTO t SELECT g, g FROM generate_series(1, 20) g")
    sql = "UPDATE t SET v = v + 1 WHERE id <= 5"
    tight, loose = delta_invariant("public.t", 2, "update"), delta_invariant("public.t", 10, "update")
    original = build_verification_stack(scratch.url, "original", install=False)
    extended = build_verification_stack(scratch.url, "all", install=False)
    # historical behaviour kept for the original stack: the violation is not seen
    assert _verdicts(original, scratch.url, sql, [tight]) == [Verdict.SATISFIED]
    assert _verdicts(extended, scratch.url, sql, [tight]) == [Verdict.VIOLATED]
    assert _verdicts(extended, scratch.url, sql, [loose]) == [Verdict.SATISFIED]
    # an affected-rows invariant on another relation cannot be measured from rowcount: fail closed
    scratch.run("CREATE TABLE u (id int primary key)")
    other = delta_invariant("public.u", 10, "update")
    assert _verdicts(extended, scratch.url, sql, [other]) == [Verdict.UNDECIDABLE_AFTER_SHADOW]
    # the trial run is rolled back
    with scratch.connect() as c:
        assert c.execute("SELECT sum(v) FROM t").fetchone()[0] == 210
