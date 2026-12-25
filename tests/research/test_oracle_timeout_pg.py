"""The oracle's statement timeout bounds the statement under test only, not its own row counts."""

from __future__ import annotations

import psycopg

from invariantguard.extensions.oracle import run_oracle


def test_timeout_applies_to_statement_not_counts(scratch) -> None:
    scratch.run("CREATE TABLE t (x int primary key); INSERT INTO t VALUES (1), (2), (3);"
                # counting this view takes ~0.6 s (pg_sleep per row): longer than the timeout below
                "CREATE VIEW slow AS SELECT x FROM t WHERE pg_sleep(0.2) IS NOT NULL")
    connect = lambda: psycopg.connect(scratch.url)  # noqa: E731
    fast = run_oracle(connect, "DELETE FROM t WHERE x = 1", tables=["public.t", "public.slow"],
                      statement_timeout_ms=200)
    assert fast.success and fast.deleted["public.t"] == 1
    slow = run_oracle(connect, "DELETE FROM t WHERE pg_sleep(0.5) IS NOT NULL", tables=["public.t"],
                      statement_timeout_ms=200)
    assert not slow.success and "QueryCanceled" in slow.error
    # the timeout is reset with the rolled-back transaction: nothing was changed
    with scratch.connect() as c:
        assert c.execute("SELECT count(*) FROM t").fetchone()[0] == 3
