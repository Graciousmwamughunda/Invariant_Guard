"""Scenario tests required by the research assignment (R6, R7, R8, D).

Every test compares the original provider, the relevant extension and the
exact oracle.  "Improves" assertions document where an extension tightens a
bound; every bound is also checked for soundness.
"""

from __future__ import annotations

import pytest

from invariantguard.extensions.config import ExtensionConfig, SummaryConfig

pytestmark = [pytest.mark.integration]

CFG = ExtensionConfig(summaries=SummaryConfig(topk=50, histogram_buckets=16,
                                              joint_pairs=(("orders", "region", "city"),)))


def check(scratch, sql, op="delete", ablations=("fixed", "fixed+r6", "fixed+r7", "fixed+r8", "fixed+interval", "all"),
          snapshot=None, config=CFG):
    truth = scratch.oracle(sql)
    assert truth.success, truth.error
    actual = truth.total_affected(op)
    snap = snapshot or scratch.snapshot(config)
    out = {"actual": actual, "original": scratch.original()(sql)}
    for name in ablations:
        bound = scratch.extended(name, snap, config).bound_sql(sql)
        assert bound.certified, (name, bound.fail_reasons)
        assert bound.value >= actual, (name, sql, bound.value, actual)
        assert bound.lower_value <= actual, (name, sql, bound.lower_value, actual)
        out[name] = bound
    return out


@pytest.fixture
def orders(scratch):
    scratch.run(
        """
        CREATE TABLE orders(id int PRIMARY KEY, region int NOT NULL, city int, tier int, status text,
                            tenant int NOT NULL, seq int NOT NULL, UNIQUE (tenant, seq));
        INSERT INTO orders
        SELECT g, g % 10, (g % 10) * 10 + (g % 3),
               CASE WHEN g % 50 = 0 THEN NULL ELSE least(40, (1000 / (1 + g % 97))) END,
               CASE WHEN g % 7 = 0 THEN NULL WHEN g % 5 = 0 THEN 'open' ELSE 'closed' END,
               g % 40, g / 40
        FROM generate_series(1, 4000) g;
        """
    )
    return scratch


# ------------------------------------------------------------------------ R6

def test_r6_correlated_predicates_tighten_with_joint_summary(orders):
    out = check(orders, "DELETE FROM orders WHERE region = 3 AND city = 31")
    assert out["fixed+r6"].value < out["fixed"].value
    assert out["fixed+r6"].value == out["actual"]  # exact joint frequency


def test_r6_mutually_exclusive_predicates_are_zero(orders):
    out = check(orders, "DELETE FROM orders WHERE region = 3 AND region = 4")
    assert out["fixed+r6"].value == 0 and out["fixed"].value > 0


def test_r6_independent_predicates_are_sound(orders):
    check(orders, "DELETE FROM orders WHERE region = 3 AND tenant = 7")


def test_r6_composite_unique_key(orders):
    out = check(orders, "DELETE FROM orders WHERE tenant = 7 AND seq = 2")
    assert out["fixed+r6"].value == 1 and out["fixed"].value > 1


def test_r6_null_containing_column(orders):
    out = check(orders, "DELETE FROM orders WHERE status = 'open' AND tier IS NULL")
    assert out["fixed+r6"].value <= out["fixed"].value


def test_r6_skewed_distribution_and_range_fusion(orders):
    out = check(orders, "UPDATE orders SET status = status WHERE tier >= 30 AND tier <= 40 AND region < 5", op="update")
    assert out["fixed+r6"].value <= out["fixed"].value


def test_r6_missing_statistics_fall_back(orders):
    cfg = ExtensionConfig(summaries=SummaryConfig(topk=0, histogram_buckets=0, joint_pairs_from_indexes=False))
    out = check(orders, "DELETE FROM orders WHERE region = 3 AND city = 31", config=cfg)
    assert out["fixed+r6"].value >= out["actual"]


def test_r6_stale_certificate_fails_closed(orders):
    provider = orders.extended("fixed+r6", orders.snapshot(CFG), CFG)
    orders.run("INSERT INTO orders SELECT g, 3, 31, 1, 'x', 1, g FROM generate_series(5000, 5100) g")
    bound = provider.bound_sql("DELETE FROM orders WHERE region = 3 AND city = 31")
    assert not bound.certified and bound.fail_kind == "stale"


# ------------------------------------------------------------------------ R7

def test_r7_disjoint_predicates_keep_sum(orders):
    out = check(orders, "DELETE FROM orders WHERE region = 1 OR region = 2")
    assert out["fixed+r7"].value >= out["actual"]


def test_r7_identical_disjuncts_subtract_overlap(orders):
    out = check(orders, "DELETE FROM orders WHERE region = 1 OR region = 1")
    assert out["fixed+r7"].value == out["actual"] < out["fixed"].value


def test_r7_nested_predicates(orders):
    out = check(orders, "DELETE FROM orders WHERE region = 1 OR (region = 1 AND city = 11)")
    assert out["fixed+r7"].value < out["fixed"].value


def test_r7_partially_overlapping_ranges(orders):
    out = check(orders, "DELETE FROM orders WHERE (id < 3000) OR (id > 1000)",
                ablations=("fixed+atoms", "all"))
    assert out["all"].value <= out["fixed+atoms"].value


def test_r7_three_disjuncts_use_spanning_tree(orders):
    out = check(orders, "DELETE FROM orders WHERE region = 2 OR region = 2 OR region = 2")
    assert out["fixed+r7"].value == out["actual"]  # sum 3U minus tree (2 edges of U) = U


def test_r7_null_semantics(orders):
    check(orders, "DELETE FROM orders WHERE status IN ('open', NULL) OR tier = NULL OR status IS NULL")


def test_r7_adversarial_heavy_overlap(orders):
    check(orders, "DELETE FROM orders WHERE region IN (1,2,3) OR region IN (2,3,4) OR region IN (3,4,5)")


# ------------------------------------------------------------------------ R8

@pytest.fixture
def diamond(scratch):
    scratch.run(
        """
        CREATE TABLE customer(id int PRIMARY KEY);
        CREATE TABLE account(id int PRIMARY KEY, cust int NOT NULL REFERENCES customer ON DELETE CASCADE);
        CREATE TABLE profile(id int PRIMARY KEY, cust int NOT NULL REFERENCES customer ON DELETE CASCADE);
        CREATE TABLE trade(id int PRIMARY KEY,
            acct int NOT NULL REFERENCES account ON DELETE CASCADE,
            prof int NOT NULL REFERENCES profile ON DELETE CASCADE);
        INSERT INTO customer SELECT generate_series(1, 50);
        INSERT INTO account SELECT g, g FROM generate_series(1, 50) g;
        INSERT INTO profile SELECT g, g FROM generate_series(1, 50) g;
        INSERT INTO trade SELECT g, 1 + g % 50, 1 + g % 50 FROM generate_series(1, 2000) g;
        """
    )
    return scratch


def test_r8_diamond_commutation_certificate(diamond):
    snap = diamond.snapshot(CFG)
    assert any(r.method == "diamond-commutation" for r in snap.residuals)
    out = check(diamond, "DELETE FROM customer WHERE id = 3", snapshot=snap)
    assert out["fixed+r8"].value < out["fixed"].value
    assert out["fixed+r8"].relation_upper("public.trade") == 40  # exact, not 80


def test_r8_commutation_refuted_by_data(diamond):
    diamond.run("UPDATE trade SET prof = 1 + (prof % 50) WHERE id = 7")
    snap = diamond.snapshot(CFG)
    assert not any(r.method == "diamond-commutation" for r in snap.residuals)
    check(diamond, "DELETE FROM customer WHERE id = 3", snapshot=snap)


def test_r8_dominance_and_duplicate_fk(scratch):
    scratch.run(
        """
        CREATE TABLE parent(id int PRIMARY KEY, v int, UNIQUE (id, v));
        CREATE TABLE child(id int PRIMARY KEY, pid int, pv int,
            FOREIGN KEY (pid) REFERENCES parent(id) ON DELETE CASCADE,
            FOREIGN KEY (pid, pv) REFERENCES parent(id, v) ON DELETE CASCADE);
        INSERT INTO parent SELECT g, g FROM generate_series(1, 20) g;
        INSERT INTO child SELECT g, 1 + g % 20, 1 + g % 20 FROM generate_series(1, 400) g;
        """
    )
    out = check(scratch, "DELETE FROM parent WHERE id = 4")
    assert out["fixed+r8"].relation_upper("public.child") == 20
    assert out["fixed"].relation_upper("public.child") == 40


def test_r8_set_null_and_set_default_are_modifications(scratch):
    scratch.run(
        """
        CREATE TABLE p(id int PRIMARY KEY);
        CREATE TABLE c_null(id int PRIMARY KEY, pid int REFERENCES p ON DELETE SET NULL);
        CREATE TABLE c_def(id int PRIMARY KEY, pid int DEFAULT 1 REFERENCES p ON DELETE SET DEFAULT);
        INSERT INTO p SELECT generate_series(1, 10);
        INSERT INTO c_null SELECT g, 1 + g % 10 FROM generate_series(1, 100) g;
        INSERT INTO c_def SELECT g, 1 + g % 10 FROM generate_series(1, 100) g;
        """
    )
    out = check(scratch, "DELETE FROM p WHERE id = 5")
    for name in ("fixed", "fixed+r8", "all"):
        assert out[name].value == 1  # SET NULL/DEFAULT rows are not deleted
        assert dict(out[name].modified_upper)["public.c_null"] >= 10


def test_r8_cycles_and_multiple_paths(scratch):
    scratch.run(
        """
        CREATE TABLE node(id int PRIMARY KEY, parent int REFERENCES node ON DELETE CASCADE,
                          other int REFERENCES node ON DELETE CASCADE);
        INSERT INTO node SELECT g, CASE WHEN g > 1 THEN g / 2 END, CASE WHEN g > 3 THEN g - 2 END
        FROM generate_series(1, 200) g;
        """
    )
    out = check(scratch, "DELETE FROM node WHERE id = 100")
    assert out["fixed+r8"].value >= out["actual"]


def test_r8_depth_cap_irrelevant_for_fixpoint(scratch):
    statements = ["CREATE TABLE d0(id int PRIMARY KEY)", "INSERT INTO d0 SELECT generate_series(1, 5)"]
    for i in range(1, 12):
        statements.append(f"CREATE TABLE d{i}(id int PRIMARY KEY, up int REFERENCES d{i-1}(id) ON DELETE CASCADE)")
        statements.append(f"INSERT INTO d{i} SELECT g, g FROM generate_series(1, 5) g")
    scratch.run(";".join(statements))
    out = check(scratch, "DELETE FROM d0 WHERE id = 2")
    assert out["fixed+r8"].value == out["actual"] == 12
    assert out["all"].lower_value == 12  # interval is exact (min-children = 1 on every edge)


def test_r8_composite_fk_converging_paths(scratch):
    scratch.run(
        """
        CREATE TABLE a(id int, g int, PRIMARY KEY (id, g));
        CREATE TABLE b(id int PRIMARY KEY, ai int, ag int, ai2 int, ag2 int,
          FOREIGN KEY (ai, ag) REFERENCES a ON DELETE CASCADE,
          FOREIGN KEY (ai2, ag2) REFERENCES a ON DELETE CASCADE);
        INSERT INTO a SELECT g, g % 2 FROM generate_series(1, 30) g;
        INSERT INTO b SELECT g, 1 + g % 30, (1 + g % 30) % 2, 1 + (g * 7) % 30, (1 + (g * 7) % 30) % 2
        FROM generate_series(1, 300) g;
        """
    )
    check(scratch, "DELETE FROM a WHERE id <= 3")


# ------------------------------------------------------------------------ D

def test_interval_exact_for_exact_frequencies(orders):
    out = check(orders, "DELETE FROM orders WHERE region = 3")
    assert out["all"].lower_value == out["all"].value == out["actual"]


def test_interval_lower_never_from_unsupported(orders):
    out = check(orders, "DELETE FROM orders WHERE id IN (SELECT id FROM orders WHERE region = 3)")
    assert out["all"].lower_value == 0


def test_interval_lower_on_unconditional(orders):
    out = check(orders, "UPDATE orders SET tier = tier", op="update")
    assert out["all"].lower_value == out["all"].value == 4000


# ------------------------------------------------------------------ R8 self-reference certificate

def test_self_reference_subtree_certificate_is_tight_and_sound(scratch):
    scratch.run(
        "CREATE TABLE node(id int PRIMARY KEY, parent int REFERENCES node ON DELETE CASCADE);"
        "INSERT INTO node SELECT g, NULL FROM generate_series(1, 10) g;"            # 10 roots
        "INSERT INTO node SELECT 100 + g, 1 + g % 10 FROM generate_series(1, 40) g;"  # 4 children each
        "INSERT INTO node SELECT 1000 + g, 101 + g % 40 FROM generate_series(1, 80) g;"
    )
    snapshot = scratch.snapshot()
    certificate = snapshot.self_closures["public.node"]
    assert certificate.max_subtree == 1 + 4 + 8 and certificate.height == 2
    sql = "DELETE FROM node WHERE id = 3"
    truth = scratch.oracle(sql).deleted["public.node"]
    bound = scratch.extended("all", snapshot).bound_sql(sql)
    assert bound.certified and truth <= bound.relation_upper("public.node") == 13
    fixed = scratch.extended("fixed", snapshot).bound_sql(sql)
    assert fixed.value > 13  # the path-sum baseline saturates on the cycle in the schema graph


def test_cyclic_self_reference_data_gets_no_certificate(scratch):
    scratch.run(
        "CREATE TABLE node(id int PRIMARY KEY, parent int REFERENCES node ON DELETE CASCADE);"
        "INSERT INTO node VALUES (1, NULL), (2, 1), (3, 2); UPDATE node SET parent = 3 WHERE id = 1;"
    )
    snapshot = scratch.snapshot()
    assert "public.node" not in snapshot.self_closures
    sql = "DELETE FROM node WHERE id = 1"
    truth = scratch.oracle(sql).deleted["public.node"]
    bound = scratch.extended("all", snapshot).bound_sql(sql)
    assert truth == 3 and bound.certified and bound.relation_upper("public.node") >= 3


def test_self_reference_certificate_invalidated_by_write(scratch):
    scratch.run(
        "CREATE TABLE node(id int PRIMARY KEY, parent int REFERENCES node ON DELETE CASCADE);"
        "INSERT INTO node SELECT g, NULL FROM generate_series(1, 5) g;"
    )
    snapshot = scratch.snapshot()
    assert snapshot.self_closures["public.node"].max_subtree == 1
    provider = scratch.extended("all", snapshot)
    scratch.run("INSERT INTO node SELECT 10 + g, 1 FROM generate_series(1, 50) g")  # subtree of 1 grows
    bound = provider.bound_sql("DELETE FROM node WHERE id = 1")
    assert not bound.certified  # stale watermark: fail closed


def test_subtree_children_certificate(scratch):
    scratch.run(
        "CREATE TABLE post(id int PRIMARY KEY, parent int REFERENCES post ON DELETE CASCADE);"
        "CREATE TABLE vote(id int PRIMARY KEY, post int NOT NULL REFERENCES post ON DELETE CASCADE);"
        "INSERT INTO post SELECT g, NULL FROM generate_series(1, 20) g;"                 # questions
        "INSERT INTO post SELECT 100 + g, 1 + g % 20 FROM generate_series(1, 60) g;"     # 3 answers each
        "INSERT INTO vote SELECT g, 101 FROM generate_series(1, 50) g;"                  # one hot answer
        "INSERT INTO vote SELECT 1000 + g, 1 + g % 20 FROM generate_series(1, 40) g;"
    )
    snapshot = scratch.snapshot()
    certificate = snapshot.self_closures["public.post"]
    per_subtree = dict(certificate.subtree_children)
    assert certificate.max_subtree == 4 and max(per_subtree.values()) == 52  # question 2: 2 + 50 votes
    for sql in ("DELETE FROM post WHERE id = 2", "DELETE FROM post WHERE id = 7", "DELETE FROM post WHERE id <= 5"):
        truth = scratch.oracle(sql)
        bound = scratch.extended("all", snapshot).bound_sql(sql)
        assert bound.certified
        for relation, deleted in truth.deleted.items():
            assert bound.relation_upper(relation) >= deleted
    single = scratch.extended("all", snapshot).bound_sql("DELETE FROM post WHERE id = 7")
    assert single.relation_upper("public.vote") == 52  # not 4 * 50 = 200
