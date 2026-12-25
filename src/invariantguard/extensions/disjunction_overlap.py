"""Extension B (R7): disjunction bounds with certified overlap subtraction.

Original rule (kept when ``flags.r7_overlap`` is off)::

    U(p1 OR ... OR pk) = min(|T|, sum_i U(pi))

Extended rule (Hunter 1976 / Worsley 1982 spanning-tree bound)::

    U(OR) = min(|T|, sum_i U_i - max_{spanning trees T} sum_{(i,j) in T} L_ij)

where ``L_ij <= |S_i ∩ S_j|`` is a *certified lower bound* on the pairwise
intersection.  For two disjuncts this is exactly
``U1 + U2 - L(p1 AND p2)``.  Subtracting **all** pairwise overlaps is unsound
for three or more disjuncts (three identical one-row predicates: 3 - 3 = 0 < 1);
a spanning tree subtracts only ``k - 1`` overlaps and is sound for any tree.

``L_ij`` is produced by the conjunction routine (R6 machinery) applied to the
pair, which uses only exact premises: exact value frequencies, exact-count
histograms, exact joint frequencies, syntactic containment and the Fréchet
inequality ``|S_i ∩ S_j| >= L_i + L_j - |T|``.  A statistical estimate is never
subtracted.

Lower bound of the union (always sound, Bonferroni)::

    L(OR) = max( max_i L_i,  sum_i L_i - sum_{i<j} U_ij )
"""

from __future__ import annotations

from invariantguard.extensions.certificates import InconsistentCertificateError, Interval
from invariantguard.extensions.config import ExtensionFlags
from invariantguard.extensions.interval_certificates import BoundContext, PredicateBounder
from invariantguard.extensions.joint_predicate import implies
from invariantguard.extensions.predicates import And, Or, Pred, flatten_or


def maximum_spanning_tree_weight(weights: list[list[int]]) -> tuple[int, list[tuple[int, int]]]:
    """Prim's algorithm on a complete graph with non-negative weights."""
    k = len(weights)
    if k <= 1:
        return 0, []
    in_tree = [False] * k
    best = [-1] * k
    parent = [-1] * k
    best[0] = 0
    total = 0
    edges: list[tuple[int, int]] = []
    for _ in range(k):
        u = max((i for i in range(k) if not in_tree[i]), key=lambda i: best[i])
        in_tree[u] = True
        if parent[u] >= 0:
            total += weights[parent[u]][u]
            edges.append((parent[u], u))
        for v in range(k):
            if not in_tree[v] and weights[u][v] > best[v]:
                best[v] = weights[u][v]
                parent[v] = u
    return total, edges


def hunter_worsley_upper(uppers: list[int], pair_lowers: list[list[int]], rows: int) -> tuple[int, list[tuple[int, int]]]:
    """``min(|T|, sum U_i - weight of a maximum spanning tree of L_ij)``.

    Raises ``InconsistentCertificateError`` if some ``L_ij > min(U_i, U_j)``
    (that would mean contradictory premises; the caller must fail closed).
    """
    k = len(uppers)
    for i in range(k):
        for j in range(k):
            if i != j and pair_lowers[i][j] > min(uppers[i], uppers[j]):
                raise InconsistentCertificateError(
                    f"intersection lower bound {pair_lowers[i][j]} exceeds min(U_{i}, U_{j})"
                )
    weight, edges = maximum_spanning_tree_weight(pair_lowers)
    return min(rows, sum(uppers) - weight), edges


def disjunction(bounder: PredicateBounder, pred: Or) -> Interval:
    ctx: BoundContext = bounder.ctx
    rows = ctx.rows
    disjuncts = flatten_or(pred)
    children = [bounder.interval(child) for child in disjuncts]
    null_hi = min(rows, sum(child.null_hi for child in children))
    lower = max(child.lo for child in children)
    methods = ["predicate-or"]
    in_grammar = all(child.in_grammar for child in children)
    naive_upper = min(rows, sum(child.hi for child in children))
    k = len(children)
    if not ctx.flags.r7_overlap or k > ctx.max_disjuncts:
        return Interval(lower, naive_upper, null_hi, tuple(methods), False, in_grammar or naive_upper == rows)

    # Pairwise intersection intervals via the conjunction routine.  R7 needs
    # intersection *lower* bounds; it does not need R6 to be on (the lower
    # side of the conjunction routine is always computed from exact premises).
    pair_lowers = [[0] * k for _ in range(k)]
    pair_uppers = [[0] * k for _ in range(k)]
    pair_bounder = PredicateBounder(
        BoundContext(ctx.snapshot, ctx.table, _pair_flags(ctx.flags), rows, ctx.max_disjuncts)
    )
    for i in range(k):
        for j in range(i + 1, k):
            pair = pair_bounder.interval(And((disjuncts[i], disjuncts[j])))
            low = pair.lo
            if implies(ctx, disjuncts[i], disjuncts[j]):
                low = max(low, children[i].lo)
            if implies(ctx, disjuncts[j], disjuncts[i]):
                low = max(low, children[j].lo)
            pair_lowers[i][j] = pair_lowers[j][i] = low
            high = min(children[i].hi, children[j].hi, pair.hi)
            pair_uppers[i][j] = pair_uppers[j][i] = high
    upper, tree = hunter_worsley_upper([child.hi for child in children], pair_lowers, rows)
    if upper < naive_upper:
        methods.append(f"hunter-worsley-tree:{tree}")
    bonferroni = sum(child.lo for child in children) - sum(
        pair_uppers[i][j] for i in range(k) for j in range(i + 1, k)
    )
    if bonferroni > lower:
        methods.append("bonferroni-lower")
        lower = bonferroni
    # The union bound is in-grammar if every child is, or if the result is
    # produced from certified children only (opaque children carry U = |T|).
    return Interval(lower, max(upper, 0), null_hi, tuple(methods), False, in_grammar or upper == rows)


def _pair_flags(flags: ExtensionFlags) -> ExtensionFlags:
    """Pairwise intersections may use every exact premise for their *lower* side."""
    return ExtensionFlags(
        exact_atoms=flags.exact_atoms,
        r6_joint=True,
        r7_overlap=flags.r7_overlap,
        r8_cascade=flags.r8_cascade,
        interval=flags.interval,
    )


__all__ = ["disjunction", "hunter_worsley_upper", "maximum_spanning_tree_weight", "Pred"]
