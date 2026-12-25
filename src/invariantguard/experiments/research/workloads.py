"""Workloads for the research experiments.

Two sources, never mixed up in reports:

``synthetic``
    A generated schema (``synth``) built server-side with deterministic
    formulas: skewed, correlated, NULL-bearing columns and a cascade graph
    with a chain, a diamond whose paths commute, a self-referencing forest, a
    composite foreign key and ``SET NULL`` edges.  Statements are sampled from
    the data with a fixed seed.  Reported as "synthetic".

``stackexchange``
    The imported Stack Exchange dump (``se`` schema, experiment FK variant).
    Statement literals are sampled from the real data.

TPC-E is not available in this environment (EGen requires a manual,
licensed download); :func:`tpce_statements` exists for when it is loaded.
"""

from __future__ import annotations

import random
import time
from dataclasses import dataclass, field
from typing import Any

import psycopg
from psycopg import sql as psql


@dataclass(frozen=True, slots=True)
class Statement:
    sql: str
    op: str  # delete | update | insert | truncate
    family: str
    target: str


@dataclass(slots=True)
class Workload:
    name: str
    source: str  # synthetic | stackexchange | tpce
    url: str
    tables: list[str]
    statements: list[Statement]
    seed: int
    meta: dict[str, Any] = field(default_factory=dict)


def database_url(admin_url: str, dbname: str) -> str:
    params = psycopg.conninfo.conninfo_to_dict(admin_url)
    params["dbname"] = dbname
    return psycopg.conninfo.make_conninfo(**params)


def ensure_database(admin_url: str, dbname: str, *, reset: bool = False) -> str:
    with psycopg.connect(admin_url, autocommit=True) as connection:
        if reset:
            connection.execute(psql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(psql.Identifier(dbname)))
        if not connection.execute("SELECT 1 FROM pg_database WHERE datname = %s", (dbname,)).fetchone():
            connection.execute(psql.SQL("CREATE DATABASE {}").format(psql.Identifier(dbname)))
    return database_url(admin_url, dbname)


# ----------------------------------------------------------------------------- synthetic

SYNTH_TABLES = ["synth.items", "synth.accounts", "synth.orders", "synth.lines", "synth.audit",
                "synth.tree", "synth.cparent", "synth.cchild"]


def synthetic_sizes(rows: int) -> dict[str, int]:
    accounts = max(10, rows // 100)
    orders = max(20, rows // 10)
    return {
        "items": rows, "accounts": accounts, "orders": orders, "lines": max(40, rows // 5),
        "audit": orders, "tree": max(40, rows // 20), "cparent": max(10, rows // 200),
        "cchild": max(20, rows // 50),
    }


def build_synthetic(url: str, rows: int, *, log=print) -> dict[str, Any]:
    """(Re)create schema ``synth`` with ``rows`` items.  Deterministic."""
    n = synthetic_sizes(rows)
    started = time.perf_counter()
    statements = [
        "DROP SCHEMA IF EXISTS synth CASCADE",
        "CREATE SCHEMA synth",
        """CREATE TABLE synth.items(
             id bigint PRIMARY KEY, region int NOT NULL, city int NOT NULL, tier int NOT NULL,
             bucket int NOT NULL, status int, score int NOT NULL, note text)""",
        f"""INSERT INTO synth.items
            SELECT g, (g * 7919) % 50, ((g * 7919) % 50) * 10 + g % 10,
                   CASE WHEN g % 100 < 60 THEN 0 WHEN g % 100 < 85 THEN 1 WHEN g % 100 < 95 THEN 2
                        ELSE 3 + g % 20 END,
                   ((g * 2654435761) % 1000)::int,
                   CASE WHEN g % 10 = 0 THEN NULL ELSE g % 7 END,
                   ((g * 31) % 201) - 100,
                   (ARRAY['alpha','beta','gamma','delta'])[1 + g % 4]
            FROM generate_series(1::bigint, {n['items']}) g""",
        "CREATE INDEX items_region_city ON synth.items(region, city)",
        "CREATE TABLE synth.accounts(id bigint PRIMARY KEY, region int NOT NULL)",
        f"INSERT INTO synth.accounts SELECT g, g % 20 FROM generate_series(1::bigint, {n['accounts']}) g",
        """CREATE TABLE synth.orders(id bigint PRIMARY KEY,
             account_id bigint NOT NULL REFERENCES synth.accounts ON DELETE CASCADE, status int NOT NULL,
             UNIQUE (id, account_id))""",
        f"""INSERT INTO synth.orders
            SELECT g, 1 + ((g * g) % {n['accounts']}), g % 5 FROM generate_series(1::bigint, {n['orders']}) g""",
        "CREATE INDEX orders_account ON synth.orders(account_id)",
        """CREATE TABLE synth.lines(id bigint PRIMARY KEY,
             order_id bigint NOT NULL REFERENCES synth.orders ON DELETE CASCADE, qty int NOT NULL)""",
        f"""INSERT INTO synth.lines SELECT g, 1 + (g % {n['orders']}), g % 9 FROM generate_series(1::bigint, {n['lines']}) g""",
        "CREATE INDEX lines_order ON synth.lines(order_id)",
        # Diamond accounts -> orders -> audit and accounts -> audit; the paths commute.
        """CREATE TABLE synth.audit(id bigint PRIMARY KEY,
             order_id bigint, account_id bigint NOT NULL REFERENCES synth.accounts ON DELETE CASCADE,
             FOREIGN KEY (order_id, account_id) REFERENCES synth.orders(id, account_id) ON DELETE CASCADE)""",
        """INSERT INTO synth.audit SELECT o.id, CASE WHEN o.id % 4 = 0 THEN NULL ELSE o.id END, o.account_id
           FROM synth.orders o""",
        "CREATE INDEX audit_order ON synth.audit(order_id, account_id)",
        "CREATE INDEX audit_account ON synth.audit(account_id)",
        # Self-referencing forest (parent id < id: acyclic), owned by accounts.
        """CREATE TABLE synth.tree(id bigint PRIMARY KEY,
             parent bigint REFERENCES synth.tree ON DELETE CASCADE,
             account_id bigint REFERENCES synth.accounts ON DELETE SET NULL)""",
        f"""INSERT INTO synth.tree SELECT g, CASE WHEN g <= {max(5, n['tree'] // 50)} THEN NULL ELSE g / 4 END,
                   1 + g % {n['accounts']} FROM generate_series(1::bigint, {n['tree']}) g""",
        "CREATE INDEX tree_parent ON synth.tree(parent)",
        "CREATE INDEX tree_account ON synth.tree(account_id)",
        # Composite key.
        "CREATE TABLE synth.cparent(a int, b int, label int NOT NULL, PRIMARY KEY (a, b))",
        f"""INSERT INTO synth.cparent SELECT g / 5, g % 5, g % 3 FROM generate_series(0::bigint, {n['cparent'] - 1}) g""",
        """CREATE TABLE synth.cchild(id bigint PRIMARY KEY, a int, b int,
             FOREIGN KEY (a, b) REFERENCES synth.cparent ON DELETE CASCADE)""",
        f"""INSERT INTO synth.cchild SELECT g, (g % {n['cparent']}) / 5, (g % {n['cparent']}) % 5
            FROM generate_series(1::bigint, {n['cchild']}) g""",
        "CREATE INDEX cchild_ab ON synth.cchild(a, b)",
        "ANALYZE",
    ]
    with psycopg.connect(url, autocommit=True) as connection:
        for statement in statements:
            connection.execute(statement)
        size = connection.execute("SELECT pg_database_size(current_database())").fetchone()[0]
    seconds = time.perf_counter() - started
    log(f"synthetic schema with {rows} items built in {seconds:.1f}s ({size / 1e6:.0f} MB)")
    return {"sizes": n, "build_seconds": round(seconds, 3), "database_bytes": size}


def synthetic_statements(url: str, seed: int, count: int) -> list[Statement]:
    rng = random.Random(seed)
    with psycopg.connect(url) as connection:
        n_items = connection.execute("SELECT max(id) FROM synth.items").fetchone()[0]
        n_accounts = connection.execute("SELECT max(id) FROM synth.accounts").fetchone()[0]
        n_orders = connection.execute("SELECT max(id) FROM synth.orders").fetchone()[0]
        n_tree = connection.execute("SELECT max(id) FROM synth.tree").fetchone()[0]
        n_cparent = connection.execute("SELECT max(a) FROM synth.cparent").fetchone()[0]

    def region() -> int:
        return rng.randint(0, 49)

    def atom() -> str:
        kind = rng.random()
        if kind < 0.2:
            return f"region = {region()}"
        if kind < 0.35:
            r = region()
            return f"(region = {r} AND city = {r * 10 + rng.randint(0, 9)})"
        if kind < 0.5:
            low = rng.randint(0, 990)
            return f"bucket BETWEEN {low} AND {low + rng.choice([0, 5, 50, 300])}"
        if kind < 0.6:
            return f"tier IN ({', '.join(str(rng.randint(0, 22)) for _ in range(rng.randint(1, 4)))})"
        if kind < 0.7:
            return rng.choice(["status IS NULL", f"status = {rng.randint(0, 6)}", f"status <> {rng.randint(0, 6)}"])
        if kind < 0.8:
            return f"score {rng.choice(['<', '<=', '>', '>='])} {rng.randint(-100, 100)}"
        if kind < 0.9:
            return f"note = '{rng.choice(['alpha', 'beta', 'gamma', 'delta', 'omega'])}'"
        return f"id = {rng.randint(1, n_items)}"

    families: list[tuple[str, Any]] = [
        ("single-atom", lambda: atom()),
        ("and", lambda: " AND ".join(atom() for _ in range(rng.randint(2, 3)))),
        ("and-contradiction", lambda: (lambda r: f"region = {r} AND city = {((r + 1) % 50) * 10}")(region())),
        ("or-overlap", lambda: (lambda r: f"region = {r} OR (region = {r} AND tier = 0) OR city = {r * 10 + 1}")(region())),
        ("or", lambda: " OR ".join(atom() for _ in range(rng.randint(2, 5)))),
        ("not", lambda: f"NOT ({atom()})"),
        ("nested", lambda: f"({atom()} OR {atom()}) AND NOT ({atom()})"),
    ]
    out: list[Statement] = []
    single = int(count * 0.6)
    for i in range(single):
        family, make = families[i % len(families)]
        predicate = make()
        if rng.random() < 0.8:
            out.append(Statement(f"DELETE FROM synth.items WHERE {predicate}", "delete", family, "synth.items"))
        else:
            out.append(Statement(f"UPDATE synth.items SET score = score WHERE {predicate}", "update", family,
                                 "synth.items"))
    cascade_makers = [
        ("cascade-diamond-key", lambda: f"DELETE FROM synth.accounts WHERE id = {rng.randint(1, n_accounts)}",
         "synth.accounts"),
        ("cascade-diamond-pred", lambda: f"DELETE FROM synth.accounts WHERE region = {rng.randint(0, 19)}",
         "synth.accounts"),
        ("cascade-diamond-range", lambda: (lambda k: f"DELETE FROM synth.accounts WHERE id BETWEEN {k} AND {k + rng.randint(0, 9)}")(rng.randint(1, n_accounts)),
         "synth.accounts"),
        ("cascade-chain", lambda: f"DELETE FROM synth.orders WHERE status = {rng.randint(0, 4)} AND id <= {rng.randint(1, n_orders)}",
         "synth.orders"),
        ("cascade-self", lambda: f"DELETE FROM synth.tree WHERE id = {rng.randint(1, n_tree)}", "synth.tree"),
        ("cascade-self-range", lambda: (lambda k: f"DELETE FROM synth.tree WHERE id BETWEEN {k} AND {k + 3}")(rng.randint(1, n_tree)),
         "synth.tree"),
        ("cascade-composite", lambda: f"DELETE FROM synth.cparent WHERE a = {rng.randint(0, n_cparent)}", "synth.cparent"),
        ("cascade-composite-or", lambda: f"DELETE FROM synth.cparent WHERE a = {rng.randint(0, n_cparent)} OR label = {rng.randint(0, 2)}",
         "synth.cparent"),
        ("insert-values", lambda: "INSERT INTO synth.accounts VALUES " + ", ".join(
            f"({10_000_000 + rng.randint(0, 10_000_000)}, 1)" for _ in range(rng.randint(1, 5))), "synth.accounts"),
    ]
    for i in range(count - single):
        family, make, target = cascade_makers[i % len(cascade_makers)]
        text = make()
        op = "insert" if text.startswith("INSERT") else "delete"
        out.append(Statement(text, op, family, target))
    return out


# ----------------------------------------------------------------------------- stack exchange

SE_TABLES = ["se.users", "se.posts", "se.comments", "se.votes", "se.badges", "se.postlinks",
             "se.posthistory", "se.tags"]


def stackexchange_statements(url: str, seed: int, count: int) -> list[Statement]:
    rng = random.Random(seed)
    with psycopg.connect(url) as connection:
        def sample(query: str) -> list[Any]:
            return [r[0] for r in connection.execute(query).fetchall()]

        questions = sample("SELECT id FROM se.posts WHERE post_type_id = 1 ORDER BY id")
        answers = sample("SELECT id FROM se.posts WHERE post_type_id = 2 ORDER BY id")
        owners = sample("SELECT owner_user_id FROM se.posts WHERE owner_user_id IS NOT NULL "
                        "GROUP BY 1 ORDER BY count(*) DESC, 1 LIMIT 2000")
        users = sample("SELECT id FROM se.users ORDER BY id")
        badge_names = sample("SELECT name FROM se.badges GROUP BY 1 ORDER BY count(*) DESC, 1 LIMIT 200")
        years = sample("SELECT DISTINCT extract(year FROM creation_date)::int FROM se.posts ORDER BY 1")
    rng.shuffle(owners)

    def q() -> int:
        return rng.choice(questions)

    makers: list[tuple[str, str, str, Any]] = [
        ("post-by-key-question", "delete", "se.posts", lambda: f"DELETE FROM se.posts WHERE id = {q()}"),
        ("post-by-key-answer", "delete", "se.posts", lambda: f"DELETE FROM se.posts WHERE id = {rng.choice(answers)}"),
        ("post-by-owner", "delete", "se.posts",
         lambda: f"DELETE FROM se.posts WHERE owner_user_id = {rng.choice(owners)}"),
        ("post-and", "delete", "se.posts",
         lambda: f"DELETE FROM se.posts WHERE post_type_id = 2 AND score < {rng.randint(-5, 1)}"),
        ("post-range-date", "delete", "se.posts",
         lambda: (lambda y: f"DELETE FROM se.posts WHERE creation_date >= '{y}-01-01' AND creation_date < '{y}-01-08'")(rng.choice(years))),
        ("post-or", "delete", "se.posts",
         lambda: f"DELETE FROM se.posts WHERE id = {q()} OR id = {q()} OR owner_user_id = {rng.choice(owners)}"),
        ("post-or-overlap", "delete", "se.posts",
         lambda: (lambda o: f"DELETE FROM se.posts WHERE owner_user_id = {o} OR (owner_user_id = {o} AND score > 0)")(rng.choice(owners))),
        ("post-in", "delete", "se.posts",
         lambda: f"DELETE FROM se.posts WHERE id IN ({', '.join(str(q()) for _ in range(rng.randint(2, 8)))})"),
        ("comment-pred", "delete", "se.comments",
         lambda: f"DELETE FROM se.comments WHERE score >= {rng.randint(5, 40)} OR user_id = {rng.choice(owners)}"),
        ("vote-and", "delete", "se.votes",
         lambda: f"DELETE FROM se.votes WHERE vote_type_id = {rng.choice([1, 2, 3, 5, 15, 16])} AND post_id = {q()}"),
        ("vote-not", "delete", "se.votes",
         lambda: f"DELETE FROM se.votes WHERE post_id = {q()} AND NOT (vote_type_id = 2)"),
        ("badge-name", "delete", "se.badges",
         lambda: f"DELETE FROM se.badges WHERE name = '{rng.choice(badge_names).replace(chr(39), chr(39) * 2)}' AND class = {rng.randint(1, 3)}"),
        ("user-by-key", "delete", "se.users", lambda: f"DELETE FROM se.users WHERE id = {rng.choice(users)}"),
        ("user-pred", "delete", "se.users",
         lambda: f"DELETE FROM se.users WHERE reputation = 1 AND id BETWEEN {(k := rng.choice(users))} AND {k + 50}"),
        ("post-update", "update", "se.posts",
         lambda: f"UPDATE se.posts SET score = score WHERE owner_user_id = {rng.choice(owners)} AND post_type_id = 1"),
        ("postlink-null", "delete", "se.postlinks",
         lambda: f"DELETE FROM se.postlinks WHERE link_type_id = 3 AND post_id = {q()}"),
    ]
    out = []
    for i in range(count):
        family, op, target, make = makers[i % len(makers)]
        out.append(Statement(make(), op, family, target))
    return out


TPCE_TABLES_FOR_STATEMENTS = ["tpce.trade", "tpce.customer_account", "tpce.holding_summary"]


def tpce_statements(url: str, seed: int, count: int) -> list[Statement]:
    """Statements over an EGen-loaded TPC-E database (spec FKs are NO ACTION)."""
    rng = random.Random(seed)
    with psycopg.connect(url) as connection:
        accounts = [r[0] for r in connection.execute("SELECT ca_id FROM tpce.customer_account LIMIT 5000")]
        symbols = [r[0] for r in connection.execute("SELECT s_symb FROM tpce.security LIMIT 2000")]
    makers = [
        ("trade-by-account", lambda: f"UPDATE tpce.trade SET t_comm = t_comm WHERE t_ca_id = {rng.choice(accounts)}", "update", "tpce.trade"),
        ("trade-and", lambda: f"UPDATE tpce.trade SET t_comm = t_comm WHERE t_s_symb = '{rng.choice(symbols)}' AND t_st_id = 'CMPT'", "update", "tpce.trade"),
        ("watch-delete", lambda: f"DELETE FROM tpce.watch_item WHERE wi_s_symb = '{rng.choice(symbols)}'", "delete", "tpce.watch_item"),
        ("holding-summary-delete", lambda: f"DELETE FROM tpce.holding_summary WHERE hs_ca_id = {rng.choice(accounts)} AND hs_qty < 0", "delete", "tpce.holding_summary"),
    ]
    return [Statement(m(), op, fam, tgt) for fam, m, op, tgt in (makers[i % len(makers)] for i in range(count))]


# ----------------------------------------------------------------------------- IMDb (public, non-commercial)

IMDB_TABLES = ["imdb.title", "imdb.person", "imdb.title_aka", "imdb.principal", "imdb.title_director",
               "imdb.title_writer", "imdb.episode", "imdb.rating"]


def imdb_statements(url: str, seed: int, count: int) -> list[Statement]:
    """Template statements over the IMDb import (all FKs ON DELETE CASCADE).

    Same predicate families as the Stack Exchange workload (key, foreign-key
    column, conjunction, range, OR, overlapping OR, IN-list, negation, UPDATE)
    plus IMDb-specific multi-level cascades (series -> episodes -> credits).
    Parameters are sampled from the data with a fixed seed.
    """
    rng = random.Random(seed)
    with psycopg.connect(url) as connection:
        def sample(query: str) -> list[Any]:
            return [r[0] for r in connection.execute(query).fetchall()]

        titles = sample("SELECT id FROM imdb.title TABLESAMPLE SYSTEM (1) REPEATABLE (7) ORDER BY id LIMIT 20000")
        series = sample("SELECT parent_id FROM imdb.episode GROUP BY 1 ORDER BY count(*) DESC, 1 LIMIT 3000")
        people = sample("SELECT person_id FROM imdb.principal GROUP BY 1 ORDER BY count(*) DESC, 1 LIMIT 3000")
        persons = sample("SELECT id FROM imdb.person TABLESAMPLE SYSTEM (1) REPEATABLE (7) ORDER BY id LIMIT 20000")
        regions = sample("SELECT region FROM imdb.title_aka WHERE region IS NOT NULL GROUP BY 1 ORDER BY count(*) DESC, 1 LIMIT 60")
        years = sample("SELECT DISTINCT start_year FROM imdb.title WHERE start_year BETWEEN 1900 AND 2025 ORDER BY 1")
        types = sample("SELECT DISTINCT title_type FROM imdb.title ORDER BY 1")
    rng.shuffle(people)

    def t() -> int:
        return rng.choice(titles)

    makers: list[tuple[str, str, str, Any]] = [
        ("title-by-key", "delete", "imdb.title", lambda: f"DELETE FROM imdb.title WHERE id = {t()}"),
        ("series-by-key", "delete", "imdb.title", lambda: f"DELETE FROM imdb.title WHERE id = {rng.choice(series)}"),
        ("title-and", "delete", "imdb.title",
         lambda: f"DELETE FROM imdb.title WHERE title_type = '{rng.choice(types)}' AND start_year = {rng.choice(years)} "
                 f"AND runtime_minutes > {rng.randint(200, 600)}"),
        ("title-range", "delete", "imdb.title",
         lambda: (lambda k: f"DELETE FROM imdb.title WHERE id BETWEEN {k} AND {k + rng.randint(5, 200)}")(t())),
        ("title-or", "delete", "imdb.title",
         lambda: f"DELETE FROM imdb.title WHERE id = {t()} OR id = {t()} OR id = {rng.choice(series)}"),
        ("title-or-overlap", "delete", "imdb.title",
         lambda: (lambda y: f"DELETE FROM imdb.title WHERE (start_year = {y} AND is_adult) "
                            f"OR (start_year = {y} AND is_adult AND runtime_minutes > 90)")(rng.choice(years))),
        ("title-in", "delete", "imdb.title",
         lambda: f"DELETE FROM imdb.title WHERE id IN ({', '.join(str(t()) for _ in range(rng.randint(2, 8)))})"),
        ("person-by-key", "delete", "imdb.person", lambda: f"DELETE FROM imdb.person WHERE id = {rng.choice(persons)}"),
        ("prolific-person", "delete", "imdb.person", lambda: f"DELETE FROM imdb.person WHERE id = {rng.choice(people)}"),
        ("principal-fk", "delete", "imdb.principal",
         lambda: f"DELETE FROM imdb.principal WHERE person_id = {rng.choice(people)}"),
        ("principal-and", "delete", "imdb.principal",
         lambda: f"DELETE FROM imdb.principal WHERE title_id = {t()} AND category = 'self'"),
        ("aka-region", "delete", "imdb.title_aka",
         lambda: f"DELETE FROM imdb.title_aka WHERE title_id = {t()} AND region = '{rng.choice(regions)}'"),
        ("aka-not", "delete", "imdb.title_aka",
         lambda: f"DELETE FROM imdb.title_aka WHERE title_id = {t()} AND NOT (is_original_title)"),
        ("episode-season", "delete", "imdb.episode",
         lambda: f"DELETE FROM imdb.episode WHERE parent_id = {rng.choice(series)} AND season_number = {rng.randint(1, 5)}"),
        ("rating-update", "update", "imdb.rating",
         lambda: f"UPDATE imdb.rating SET num_votes = num_votes WHERE num_votes < {rng.randint(5, 50)} "
                 f"AND title_id BETWEEN {(k := t())} AND {k + 5000}"),
        ("title-update", "update", "imdb.title",
         lambda: f"UPDATE imdb.title SET genres = genres WHERE start_year = {rng.choice(years)} "
                 f"AND title_type = '{rng.choice(types)}'"),
    ]
    out = []
    for i in range(count):
        family, op, target, make = makers[i % len(makers)]
        out.append(Statement(make(), op, family, target))
    return out
