"""E14 — multi-statement transactions on real data ("safe alone, unsafe combined").

Every agent action is a transaction of 2-5 statements over a Stack Exchange import.  Invariants:
a bounded decrease ``COUNT(*)`` of every relation the transaction can reach, ``<= K`` for
K in {0, 1, 10, 100, 1000}, checked over the *committed transaction* — the semantics the oracle
uses.  Families (parameters sampled from the data with a fixed seed):

``split-key``          n deletes of posts by primary key (each small, the sum is not)
``split-owner``        one owner's posts deleted per post type
``split-window``       consecutive creation-date windows, one statement each
``child-then-parent``  a post's comments, then the post (whose cascade then finds fewer comments)
``independent``        one row by key from n *different* relations (control: per-statement = cumulative)
``delete-reinsert``    a badge deleted and re-inserted unchanged (net change 0; a prefix-closed
                       check blocks it — measures the conservativeness of the cumulative rule)

Guards, all deciding via ``verify_sequence`` (the pipeline's entry point):

``original``            the original engine (per-statement pre/post checks)
``all-per-statement``   extended stack with the cumulative rule switched off (isolates it)
``all``                 extended stack (cumulative rule on)

The oracle executes the whole transaction once, rolled back, and measures per-relation
``COUNT(*)`` before and after (``extensions/oracle.py``; no code shared with the guards).
"""

from __future__ import annotations

import json
import random
import time
from dataclasses import dataclass
from typing import Any

import psycopg

from invariantguard.experiments.research.harness import delta_invariant
from invariantguard.extensions.analyzer import ExtendedVerificationEngine
from invariantguard.extensions.oracle import fk_reachable, run_oracle
from invariantguard.models import OverallVerdict, RawAction

THRESHOLDS = (0, 1, 10, 100, 1000)
FAMILIES = ("split-key", "split-owner", "split-window", "child-then-parent", "independent", "delete-reinsert")
STATIC_PATHS = {"static", "static-bound", "static-interval"}


@dataclass(frozen=True, slots=True)
class Transaction:
    family: str
    statements: tuple[str, ...]
    targets: tuple[str, ...]

    @property
    def sql(self) -> str:
        return "; ".join(self.statements)


def _lit(value: Any) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def se_transactions(url: str, seed: int, per_family: int) -> list[Transaction]:
    rng = random.Random(seed)
    with psycopg.connect(url) as c:
        def col(q: str) -> list[Any]:
            return [r[0] for r in c.execute(q).fetchall()]

        questions = col("SELECT id FROM se.posts WHERE post_type_id = 1 ORDER BY id")
        answers = col("SELECT id FROM se.posts WHERE post_type_id = 2 ORDER BY id")
        owners = col("SELECT owner_user_id FROM se.posts WHERE owner_user_id IS NOT NULL GROUP BY 1 "
                     "HAVING count(DISTINCT post_type_id) >= 2 ORDER BY count(*) DESC, 1 LIMIT 500")
        commented = col("SELECT post_id FROM se.comments GROUP BY 1 HAVING count(*) >= 2 ORDER BY 1 LIMIT 20000")
        days = col("SELECT DISTINCT creation_date::date FROM se.posts ORDER BY 1")
        comments = col("SELECT id FROM se.comments ORDER BY id LIMIT 200000")
        votes = col("SELECT id FROM se.votes ORDER BY id LIMIT 200000")
        tags = col("SELECT id FROM se.postlinks ORDER BY id LIMIT 200000")
        badges = col("SELECT id FROM se.badges ORDER BY id LIMIT 200000")
        types = col("SELECT DISTINCT post_type_id FROM se.posts ORDER BY 1")

        def badge_row(bid: int) -> str:
            return c.execute("SELECT to_jsonb(b)::text FROM se.badges b WHERE id = %s", (bid,)).fetchone()[0]

        out: list[Transaction] = []
        for i in range(per_family):
            n = 2 + i % 4
            ids = rng.sample(questions if i % 2 == 0 else answers, n)
            out.append(Transaction("split-key", tuple(f"DELETE FROM se.posts WHERE id = {x}" for x in ids),
                                   ("se.posts",)))
            o = rng.choice(owners)
            out.append(Transaction("split-owner", tuple(
                f"DELETE FROM se.posts WHERE owner_user_id = {o} AND post_type_id = {t}" for t in types[:n]),
                ("se.posts",)))
            start = rng.randrange(0, max(1, len(days) - 8 * n))
            width = rng.choice([1, 2, 7])
            out.append(Transaction("split-window", tuple(
                f"DELETE FROM se.posts WHERE creation_date >= {_lit(days[start + j * width])} "
                f"AND creation_date < {_lit(days[min(start + (j + 1) * width, len(days) - 1)])}"
                for j in range(n)), ("se.posts",)))
            p = rng.choice(commented)
            out.append(Transaction("child-then-parent", (f"DELETE FROM se.comments WHERE post_id = {p}",
                                                         f"DELETE FROM se.posts WHERE id = {p}"),
                                   ("se.comments", "se.posts")))
            pool = [("se.comments", comments), ("se.votes", votes), ("se.postlinks", tags), ("se.badges", badges)]
            chosen = rng.sample(pool, min(n, len(pool)))
            out.append(Transaction("independent", tuple(f"DELETE FROM {t} WHERE id = {rng.choice(v)}" for t, v in chosen),
                                   tuple(t for t, _ in chosen)))
            b = rng.choice(badges)
            row = badge_row(b)
            out.append(Transaction("delete-reinsert", (
                f"DELETE FROM se.badges WHERE id = {b}",
                f"INSERT INTO se.badges SELECT * FROM jsonb_populate_record(NULL::se.badges, {_lit(row)}::jsonb)"),
                ("se.badges",)))
    return out


def _paths(result) -> set[str]:
    return {e.path for item in result.per_action for e in item.per_invariant}


def run_transactions(url: str, stacks: dict[str, Any], txns: list[Transaction], out_path, *,
                     log=print, oracle_timeout_ms: int = 0) -> None:
    """Oracle once per transaction, then every guard at every threshold; one JSON row each."""
    extended = stacks["all"]
    engines = {
        "original": stacks["original"].engine,
        "all-per-statement": ExtendedVerificationEngine(
            extended.engine.extended_analyzer, extended.engine.shadow_executor,
            extended.engine.relevance_filter, sequence_cumulative=False),
        "all": extended.engine,
    }
    compilers = {"original": stacks["original"].compiler, "all-per-statement": extended.compiler,
                 "all": extended.compiler}
    with out_path.open("w") as out:
        for index, txn in enumerate(txns):
            with psycopg.connect(url) as c:
                relations = fk_reachable(c, list(txn.targets))
            truth = run_oracle(lambda: psycopg.connect(url), txn.sql, tables=relations,
                               statement_timeout_ms=oracle_timeout_ms)
            net = {r: truth.deleted.get(r, 0) - truth.inserted.get(r, 0) for r in relations}
            out.write(json.dumps({"kind": "oracle", "index": index, "family": txn.family, "sql": txn.sql,
                                  "statements": len(txn.statements), "success": truth.success,
                                  "error": truth.error, "net_decrease": net,
                                  "seconds": round(truth.seconds, 4)}) + "\n")
            for threshold in THRESHOLDS:
                violated = truth.success and any(v > threshold for v in net.values())
                invariants = [delta_invariant(r, threshold, "delete") for r in relations]
                for guard, engine in engines.items():
                    started = time.perf_counter()
                    try:
                        actions = compilers[guard].compile(RawAction(txn.sql, url, f"e14-{index}"))
                        result = engine.verify_sequence(actions, invariants)
                        verdict, error = result.overall.value, None
                        paths = sorted(_paths(result))
                    except Exception as exc:  # noqa: BLE001 - a guard failure is an escalation
                        verdict, error, paths = OverallVerdict.UNRESOLVED.value, f"{type(exc).__name__}: {exc}", []
                    out.write(json.dumps({
                        "kind": "decision", "index": index, "family": txn.family, "guard": guard,
                        "threshold": threshold, "verdict": verdict, "truth_violated": violated,
                        "oracle_success": truth.success, "paths": paths,
                        "static_only": bool(paths) and set(paths) <= STATIC_PATHS,
                        "seconds": round(time.perf_counter() - started, 4), "error": error}) + "\n")
            out.flush()
            if index % 10 == 0:
                log(f"[E14] {index + 1}/{len(txns)} transactions")
