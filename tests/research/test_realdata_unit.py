"""Unit tests for the real-data suite helpers (no database needed)."""

from invariantguard.datasets import imdb
from invariantguard.experiments.research import baselines as B

KEYS = {"se.posts": {"id"}, "imdb.title": {"id"}}


def test_lint_key_pinned():
    assert B.lint("DELETE FROM se.posts WHERE id = 5", KEYS, "se.posts") == {"where": "allow", "key": "allow"}
    assert B.lint("DELETE FROM se.posts WHERE id IN (1, 2) AND score < 0", KEYS, "se.posts")["key"] == "allow"
    assert B.lint("DELETE FROM se.posts WHERE id = 5 OR id = 6", KEYS, "se.posts")["key"] == "block"
    assert B.lint("DELETE FROM se.posts WHERE owner_user_id = 5", KEYS, "se.posts")["key"] == "block"
    assert B.lint("DELETE FROM se.posts", KEYS, "se.posts") == {"where": "block", "key": "block"}
    assert B.lint("TRUNCATE se.posts", KEYS, "se.posts")["where"] == "block"
    assert B.lint("INSERT INTO se.posts (id) VALUES (1)", KEYS, "se.posts")["key"] == "allow"
    assert B.lint("not sql at all", KEYS, "se.posts")["where"] == "block"


def test_baseline_decision_rows():
    base = {"workload": "w", "index": 0, "family": "f", "op": "delete", "target": "se.posts"}
    rows = [
        {"kind": "oracle", **base, "explain_rows": 1.0, "explain_seconds": 0.001,
         "lint": {"where": "allow", "key": "allow"}},
        *({"kind": "decision", **base, "ablation": "all", "relation": rel, "is_target": rel == "se.posts",
           "threshold": k, "truth_violated": truth, "oracle_success": True, "verdict": "undecidable"}
          for rel, k, truth in (("se.posts", 0, True), ("se.posts", 10, False), ("se.comments", 10, True))),
    ]
    out = B.decision_rows(rows)
    explain = {(r["relation"], r["threshold"]): r["verdict"] for r in out if r["ablation"] == "baseline-explain"}
    # estimate 1: violates K=0, satisfies K=10 on every relation (cascades ignored -> unsound on se.comments)
    assert explain == {("se.posts", 0): "violated", ("se.posts", 10): "satisfied", ("se.comments", 10): "satisfied"}
    assert {r["verdict"] for r in out if r["ablation"] == "baseline-shadow-only"} == {"undecidable"}
    assert {r["verdict"] for r in out if r["ablation"] == "baseline-lint-key"} == {"satisfied"}
    assert len(out) == 3 * len(B.BASELINES)


def test_imdb_conversion():
    assert imdb._convert("title.crew", ["tt0000005", "nm1,nm2,nm1", "\\N"]) == [
        ("title_director", ["5", "1"]), ("title_director", ["5", "2"])]
    (table, values), = imdb._convert("title.basics", ["tt0000001", "short", "A\\B", "x", "0", "1894", "\\N", "1", "Doc"])
    assert table == "title" and values[0] == "1" and values[2] == "A\\\\B" and values[4] == "f" and values[6] == "\\N"
    (_, values), = imdb._convert("title.episode", ["tt2", "tt1", "1", "x"])
    assert values == ["2", "1", "1", "\\N"]
