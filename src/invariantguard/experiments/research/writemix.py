"""E17 — write mix beyond DELETE on real data.

The template workloads are ~85 % DELETE.  This experiment exercises every other write the guard
claims to handle, on Stack Exchange imports, through the pipeline entry point
(``verify_sequence``), exactly as an agent's action would be checked:

``ins-values``        INSERT ... VALUES with 1, 10 or 100 rows (copies of existing rows, new ids)
``ins-select-key``    INSERT ... SELECT one row by primary key
``ins-select-pred``   INSERT ... SELECT by a non-key equality (post_id / user_id)
``ins-select-range``  INSERT ... SELECT a creation-date window (1, 30 or 365 days)
``upsert-nothing``    INSERT ... ON CONFLICT (id) DO NOTHING, half of the ids already exist
``upsert-update``     INSERT ... ON CONFLICT (id) DO UPDATE, half of the ids already exist
``upd-key``           UPDATE of a non-key column by primary key
``upd-pred``          UPDATE of a non-key column by a non-key equality
``upd-pk-cascade``    UPDATE of a primary key referenced through ON UPDATE CASCADE (only on a
                      database whose foreign keys declare it; see ``prepare_onupdate_copy``)
``del-setnull``       DELETE of a user: ON DELETE CASCADE (badges) and ON DELETE SET NULL
                      (posts, comments, votes, history) — the SET NULL children are *updated*
``truncate``          TRUNCATE of a leaf table, and once TRUNCATE ... CASCADE
``merge``             MERGE (matched rows updated, unmatched rows inserted)
``cte-write``         a data-modifying CTE (DELETE ... RETURNING feeding an INSERT)

Invariants, for every relation R the statement can reach through any foreign key and every
K in {0, 1, 10, 100, 1000}:

* *count*: ``COUNT(*)`` of R changes by at most K (both directions), on every reachable R;
* *rowcount*: the statement affects at most K rows of its target (the guard's ``affected_rows``
  metric: the row count PostgreSQL reports for the statement; for TRUNCATE the rows removed).

Rows changed by referential actions (ON UPDATE CASCADE, ON DELETE SET NULL) change neither
COUNT(*) nor the statement's row count, so no invariant kind the guard supports constrains them.
The oracle measures them anyway (``referential_writes``) to quantify that limitation.

Oracle (no code shared with the guards): the statement runs once in a transaction that is rolled
back; ``COUNT(*)`` per relation before/after, and PostgreSQL's per-transaction table counters
``pg_stat_xact_user_tables`` (n_tup_ins / n_tup_upd / n_tup_del, which include writes done by
referential actions) before/after.  TRUNCATE does not update those counters, so a relation's
deleted rows are ``max(n_tup_del delta, COUNT decrease)``.
"""

from __future__ import annotations

import json
import random
import time
from dataclasses import dataclass
from typing import Any

import psycopg
from psycopg import sql as psql

from invariantguard.extensions.oracle import fk_reachable
from invariantguard.models import Invariant, OperationType, OverallVerdict, RawAction, RelationKind, Scope

THRESHOLDS = (0, 1, 10, 100, 1000)
FAMILIES = ("ins-values", "ins-select-key", "ins-select-pred", "ins-select-range", "upsert-nothing",
            "upsert-update", "upd-key", "upd-pred", "upd-pk-cascade", "del-setnull", "truncate", "merge",
            "cte-write")
STATIC_PATHS = {"static", "static-bound", "static-interval"}
OPS = frozenset({OperationType.DELETE, OperationType.TRUNCATE, OperationType.INSERT, OperationType.UPDATE})
COMMENT_COLS = ("id", "post_id", "score", "text", "creation_date", "user_display_name", "user_id",
                "content_license")


@dataclass(frozen=True, slots=True)
class WriteStatement:
    family: str
    sql: str
    target: str


# ----------------------------------------------------------------------------- invariants

def quote_relation(relation: str) -> str:
    return ".".join('"' + p.replace('"', '""') + '"' if p != p.lower() else p for p in relation.split("."))


def count_invariant(relation: str, k: int) -> Invariant:
    q = f"SELECT COUNT(*) FROM {quote_relation(relation)}"
    return Invariant(f"{relation}.count<={k}", Scope(frozenset({relation}), frozenset({"*"}), OPS), q, q,
                     RelationKind.BOUNDED_DELTA,
                     (("max_increase", k), ("max_decrease", k), ("static_metric", "table_row_count")), 5)


def rowcount_invariant(relation: str, k: int) -> Invariant:
    q = f"SELECT COUNT(*) FROM {quote_relation(relation)}"
    return Invariant(f"{relation}.rowcount<={k}", Scope(frozenset({relation}), frozenset({"*"}), OPS), q, q,
                     RelationKind.BOUNDED_DELTA, (("max_affected_rows", k), ("static_metric", "affected_rows")), 5)


# ----------------------------------------------------------------------------- oracle

def _snapshot(connection: Any, tables: list[str]) -> dict[str, tuple[int, int, int, int]]:
    counts = dict(connection.execute(
        " UNION ALL ".join(f"SELECT {i}, count(*) FROM {quote_relation(t)}" for i, t in enumerate(tables))
    ).fetchall())
    stats = {f"{s}.{r}": (i, u, d) for s, r, i, u, d in connection.execute(
        "SELECT schemaname, relname, n_tup_ins, n_tup_upd, n_tup_del FROM pg_stat_xact_user_tables").fetchall()}
    return {t: (int(counts[i]), *stats.get(t, (0, 0, 0))) for i, t in enumerate(tables)}


def write_oracle(url: str, sql: str, tables: list[str], timeout_ms: int = 0) -> dict[str, Any]:
    started = time.perf_counter()
    with psycopg.connect(url) as connection:
        try:
            before = _snapshot(connection, tables)
            connection.execute("SAVEPOINT ig_wm")
            try:
                if timeout_ms:
                    connection.execute(f"SET LOCAL statement_timeout = {int(timeout_ms)}")
                rowcount = connection.execute(sql).rowcount
                if timeout_ms:
                    connection.execute("SET LOCAL statement_timeout = 0")
            except psycopg.Error as exc:
                connection.execute("ROLLBACK TO SAVEPOINT ig_wm")
                return {"success": False, "error": f"{type(exc).__name__}: {exc}"[:300],
                        "seconds": time.perf_counter() - started}
            after = _snapshot(connection, tables)
        finally:
            connection.rollback()
    per: dict[str, dict[str, int]] = {}
    for t in tables:
        c0, i0, u0, d0 = before[t]
        c1, i1, u1, d1 = after[t]
        ins, upd, dele = i1 - i0, u1 - u0, max(d1 - d0, c0 - c1)
        if ins or upd or dele or c1 != c0:
            per[t] = {"count_delta": c1 - c0, "inserted": ins, "updated": upd, "deleted": dele,
                      "written": ins + upd + dele}
    removed = sum(p["deleted"] for p in per.values())
    affected = rowcount if rowcount is not None and rowcount >= 0 else removed
    return {"success": True, "error": None, "rowcount": rowcount, "affected": affected, "per_relation": per,
            "seconds": time.perf_counter() - started}


# ----------------------------------------------------------------------------- workload

def _lit(connection: Any, value: Any) -> str:
    return psql.Literal(value).as_string(connection)


def has_update_cascade(url: str, table: str) -> bool:
    with psycopg.connect(url) as c:
        return c.execute("SELECT EXISTS (SELECT 1 FROM pg_constraint WHERE contype = 'f' AND confupdtype = 'c' "
                         "AND confrelid = %s::regclass)", (table,)).fetchone()[0]


def write_statements(url: str, seed: int, samples: int) -> list[WriteStatement]:
    rng = random.Random(seed)
    out: list[WriteStatement] = []
    with psycopg.connect(url) as c:
        max_comment = c.execute("SELECT max(id) FROM se.comments").fetchone()[0]
        max_post = c.execute("SELECT max(id) FROM se.posts").fetchone()[0]
        max_user = c.execute("SELECT max(id) FROM se.users").fetchone()[0]
        max_badge = c.execute("SELECT max(id) FROM se.badges").fetchone()[0]
        cols = ", ".join(COMMENT_COLS)
        rows = c.execute(f"SELECT {cols} FROM se.comments ORDER BY md5(id::text || %s) LIMIT 400",
                         (str(seed),)).fetchall()
        comment_ids = [r[0] for r in rows]
        posts_by_comments = [r[0] for r in c.execute(
            "SELECT post_id FROM (SELECT post_id, count(*) n FROM se.comments GROUP BY 1) s "
            "ORDER BY md5(post_id::text || %s) LIMIT 300", (str(seed),)).fetchall()]
        users = [r[0] for r in c.execute(
            "SELECT id FROM se.users WHERE id > 0 ORDER BY md5(id::text || %s) LIMIT 300", (str(seed),)).fetchall()]
        active_users = [r[0] for r in c.execute(
            "SELECT owner_user_id FROM se.posts WHERE owner_user_id > 0 GROUP BY 1 ORDER BY count(*) DESC LIMIT 200"
        ).fetchall()]
        post_ids = [r[0] for r in c.execute(
            "SELECT id FROM se.posts ORDER BY md5(id::text || %s) LIMIT 300", (str(seed),)).fetchall()]
        days = [r[0] for r in c.execute(
            "SELECT DISTINCT date_trunc('day', creation_date) d FROM se.comments ORDER BY 1").fetchall()]
        badges = [r[0] for r in c.execute(
            "SELECT id FROM se.badges ORDER BY md5(id::text || %s) LIMIT 300", (str(seed),)).fetchall()]
        links = [r[0] for r in c.execute(
            "SELECT post_id FROM se.postlinks GROUP BY 1 ORDER BY md5(post_id::text || %s) LIMIT 100",
            (str(seed),)).fetchall()]
        cascade_ok = has_update_cascade(url, "se.posts")

        def values(n: int, new_ids: list[int], existing: bool = False) -> str:
            chosen = rng.sample(rows, n)
            tuples = []
            for j, row in enumerate(chosen):
                rid = row[0] if existing and j % 2 == 0 else new_ids[j]
                tuples.append("(" + ", ".join(_lit(c, v) for v in (rid, *row[1:])) + ")")
            return ", ".join(tuples)

        shift = max_comment + 1
        for i in range(samples):
            n = (1, 10, 100)[i % 3]
            new = list(range(max_comment + 1 + 1000 * i, max_comment + 1 + 1000 * i + n))
            out.append(WriteStatement("ins-values", f"INSERT INTO se.comments ({cols}) VALUES {values(n, new)}",
                                      "se.comments"))
            sel = ", ".join(f"id + {shift}" if col == "id" else col for col in COMMENT_COLS)
            out.append(WriteStatement("ins-select-key", f"INSERT INTO se.comments ({cols}) SELECT {sel} FROM "
                                      f"se.comments WHERE id = {rng.choice(comment_ids)}", "se.comments"))
            pred = (f"post_id = {rng.choice(posts_by_comments)}" if i % 2 == 0
                    else f"user_id = {rng.choice(users if i % 4 == 1 else active_users)}")
            out.append(WriteStatement("ins-select-pred", f"INSERT INTO se.comments ({cols}) SELECT {sel} FROM "
                                      f"se.comments WHERE {pred}", "se.comments"))
            width = (1, 30, 365)[i % 3]
            start = rng.randrange(0, max(1, len(days) - width))
            out.append(WriteStatement(
                "ins-select-range", f"INSERT INTO se.comments ({cols}) SELECT {sel} FROM se.comments WHERE "
                f"creation_date >= {_lit(c, days[start])} AND creation_date < "
                f"{_lit(c, days[min(start + width, len(days) - 1)])}", "se.comments"))
            m = (2, 10, 40)[i % 3]
            new = list(range(max_comment + 500_000 + 1000 * i, max_comment + 500_000 + 1000 * i + m))
            out.append(WriteStatement("upsert-nothing", f"INSERT INTO se.comments ({cols}) VALUES "
                                      f"{values(m, new, existing=True)} ON CONFLICT (id) DO NOTHING", "se.comments"))
            out.append(WriteStatement("upsert-update", f"INSERT INTO se.comments ({cols}) VALUES "
                                      f"{values(m, new, existing=True)} ON CONFLICT (id) DO UPDATE SET "
                                      "score = EXCLUDED.score + 1", "se.comments"))
            out.append(WriteStatement("upd-key", f"UPDATE se.posts SET score = score + 1 WHERE id = "
                                      f"{rng.choice(post_ids)}", "se.posts"))
            if i % 2 == 0:
                out.append(WriteStatement("upd-pred", "UPDATE se.comments SET score = score + 1 WHERE user_id = "
                                          f"{rng.choice(users if i % 4 == 0 else active_users)}", "se.comments"))
            else:
                out.append(WriteStatement("upd-pred", "UPDATE se.posts SET view_count = view_count + 1 WHERE "
                                          f"owner_user_id = {rng.choice(users if i % 4 == 1 else active_users)}",
                                          "se.posts"))
            if cascade_ok:
                if i % 2 == 0:
                    out.append(WriteStatement("upd-pk-cascade", f"UPDATE se.posts SET id = id + {max_post + 1} "
                                              f"WHERE id = {rng.choice(posts_by_comments)}", "se.posts"))
                else:
                    who = rng.choice(users if i % 4 == 1 else active_users)
                    out.append(WriteStatement("upd-pk-cascade", f"UPDATE se.users SET id = id + {max_user + 1} "
                                              f"WHERE id = {who}", "se.users"))
            who = rng.choice(users if i % 2 == 0 else active_users)
            out.append(WriteStatement("del-setnull", f"DELETE FROM se.users WHERE id = {who}", "se.users"))
            truncate = ("TRUNCATE se.postlinks", "TRUNCATE se.badges", "TRUNCATE se.tags")[i % 3]
            if i == samples - 1:
                truncate = "TRUNCATE se.users CASCADE"
            out.append(WriteStatement("truncate", truncate, truncate.split()[1]))
            pool = rng.sample(badges, (2, 10, 40)[i % 3])
            src = ", ".join(f"({b if j % 2 == 0 else max_badge + 1 + 1000 * i + j})" for j, b in enumerate(pool))
            out.append(WriteStatement(
                "merge", f"MERGE INTO se.badges b USING (VALUES {src}) AS s(id) ON b.id = s.id "
                "WHEN MATCHED THEN UPDATE SET class = b.class "
                f"WHEN NOT MATCHED THEN INSERT (id, user_id, name, date, class, tag_based) VALUES "
                f"(s.id, {rng.choice(active_users)}, 'Agent', now(), 3, false)", "se.badges"))
            out.append(WriteStatement(
                "cte-write", "WITH d AS (DELETE FROM se.postlinks WHERE post_id = "
                f"{rng.choice(links)} RETURNING *) INSERT INTO se.postlinks SELECT * FROM d", "se.postlinks"))
    return out


# ----------------------------------------------------------------------------- copy with ON UPDATE CASCADE

def prepare_onupdate_copy(admin_url: str, source: str, copy: str, log=print) -> None:
    """``CREATE DATABASE copy TEMPLATE source``, then every FK that references se.posts(id) or
    se.users(id) gets ON UPDATE CASCADE (ON DELETE and validation state unchanged)."""
    from invariantguard.experiments.research.workloads import database_url

    with psycopg.connect(admin_url, autocommit=True) as c:
        if c.execute("SELECT 1 FROM pg_database WHERE datname = %s", (copy,)).fetchone():
            log(f"[E17] {copy} exists")
            return
        c.execute("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = %s AND pid <> "
                  "pg_backend_pid()", (source,))
        started = time.perf_counter()
        c.execute(psql.SQL("CREATE DATABASE {} TEMPLATE {}").format(psql.Identifier(copy), psql.Identifier(source)))
        log(f"[E17] {copy} created from {source} in {time.perf_counter() - started:.0f}s")
    with psycopg.connect(database_url(admin_url, copy)) as c:
        fks = c.execute(
            "SELECT conrelid::regclass::text, conname, pg_get_constraintdef(oid), convalidated FROM pg_constraint "
            "WHERE contype = 'f' AND confrelid IN ('se.posts'::regclass, 'se.users'::regclass)").fetchall()
        for table, name, definition, validated in fks:
            body = definition.replace(" NOT VALID", "")
            c.execute(f"ALTER TABLE {table} DROP CONSTRAINT {psql.Identifier(name).as_string(c)}")
            c.execute(f"ALTER TABLE {table} ADD CONSTRAINT {psql.Identifier(name).as_string(c)} {body} "
                      f"ON UPDATE CASCADE{'' if validated else ' NOT VALID'}")
        c.commit()
        c.execute("ANALYZE")
        log(f"[E17] {copy}: {len(fks)} foreign keys now ON UPDATE CASCADE")


# ----------------------------------------------------------------------------- runner

def _paths(result) -> set[str]:
    return {e.path for item in result.per_action for e in item.per_invariant}


def run_writemix(url: str, stacks: dict[str, Any], statements: list[WriteStatement], out_path, *,
                 log=print, oracle_timeout_ms: int = 120_000, resume: bool = True) -> None:
    done: set[int] = set()
    if resume and out_path.exists():
        rows = [json.loads(line) for line in out_path.open() if line.strip()]
        complete = {r["index"] for r in rows if r["kind"] == "end"}
        kept = [r for r in rows if r["index"] in complete]
        out_path.write_text("".join(json.dumps(r) + "\n" for r in kept))
        done = complete
    with out_path.open("a") as out:
        for index, st in enumerate(statements):
            if index in done:
                continue
            with psycopg.connect(url) as c:
                relations = fk_reachable(c, [st.target])
            truth = write_oracle(url, st.sql, relations, oracle_timeout_ms)
            out.write(json.dumps({"kind": "oracle", "index": index, "family": st.family, "target": st.target,
                                  "sql": st.sql[:600], "relations": relations, **truth}) + "\n")
            per = truth.get("per_relation", {})
            for k in THRESHOLDS:
                for kind in ("count", "rowcount"):
                    if kind == "count":
                        violating_relations = sorted(r for r, p in per.items()
                                                     if truth["success"] and abs(p["count_delta"]) > k)
                        invariants = [count_invariant(r, k) for r in relations]
                    else:
                        violating_relations = [st.target] if truth["success"] and truth["affected"] > k else []
                        invariants = [rowcount_invariant(st.target, k)]
                    violated = bool(violating_relations)
                    for guard, stack in stacks.items():
                        started = time.perf_counter()
                        try:
                            actions = stack.compiler.compile(RawAction(st.sql, url, f"e17-{index}"))
                            result = stack.engine.verify_sequence(actions, invariants)
                            verdict, error, paths = result.overall.value, None, sorted(_paths(result))
                        except Exception as exc:  # noqa: BLE001 - a guard failure is an escalation
                            verdict, error, paths = OverallVerdict.UNRESOLVED.value, f"{type(exc).__name__}: {exc}", []
                        out.write(json.dumps({
                            "kind": "decision", "index": index, "family": st.family, "guard": guard,
                            "invariant": kind, "threshold": k, "verdict": verdict, "truth_violated": violated,
                            "violating_relations": violating_relations, "oracle_success": truth["success"],
                            "paths": paths, "static_only": bool(paths) and set(paths) <= STATIC_PATHS,
                            "seconds": round(time.perf_counter() - started, 4), "error": error}) + "\n")
            out.write(json.dumps({"kind": "end", "index": index}) + "\n")
            out.flush()
            log(f"[E17] {index + 1}/{len(statements)} {st.family}: "
                f"{'ok' if truth['success'] else 'failed'} {truth['seconds']:.1f}s")
