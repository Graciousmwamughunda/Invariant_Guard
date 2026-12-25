"""Extension C (R8): foreign-key cascade bounds.

Two procedures share this module.

``path_sum_bounds`` (the *fixed baseline*, used when ``flags.r8_cascade`` is
off) keeps the original per-path summation but closes three soundness gaps of
the original implementation, all reproduced on PostgreSQL 16.4:

* self-referencing / cyclic cascades were skipped by the ``seen`` set;
* composite foreign keys were ignored (``array_length(conkey,1)=1``);
* at the depth cap the original returned the parent's row count and dropped
  every deeper descendant.

When the cascade closure contains a cycle, exceeds the depth cap or has more
than ``max_paths`` paths, every relation of the closure is bounded by its row
count (always sound).

``fixpoint_bounds`` (Extension R8) replaces path enumeration by a
relation-level least fixpoint::

    U_R = min(|R|, base_R + Σ_{e: P -> R} contribution_e)

where incoming edges are ordered and each later edge contributes
``min(U_P · f_e, min_{e' earlier} K(e | e'))`` for every *residual certificate*
``|E_e \\ E_e'| <= K``.  Residual certificates come from

* ``fk-dominance`` (catalog-proven, ``K = 0``): FK ``e'`` uses a subset of
  ``e``'s columns mapped to the same unique key of the same parent;
* ``diamond-commutation`` (data-verified at snapshot): the two ancestors of
  every child row reach the same root key.

The fixpoint is computed by Kleene iteration with widening to ``|R|``; it
handles cycles and needs no depth cap.  See
``docs/extension_soundness_theorems.md`` §R8 for the theorem and proof.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from itertools import permutations
from typing import Callable

from invariantguard.extensions.snapshot import ExtendedSnapshot, FKEdge, ResidualCertificate
from invariantguard.ir.metadata import canonical_table

MAX_PERMUTATION_EDGES = 6


@dataclass(slots=True)
class CascadeResult:
    per_relation_upper: dict[str, int]
    per_relation_lower: dict[str, int]
    modified_upper: dict[str, int]
    certified: bool
    reasons: list[str] = field(default_factory=list)
    methods: list[str] = field(default_factory=list)
    iterations: int = 0

    @property
    def total_upper(self) -> int:
        return sum(self.per_relation_upper.values())

    @property
    def total_lower(self) -> int:
        return sum(self.per_relation_lower.values())


def cascade_closure(snapshot: ExtendedSnapshot, target: str) -> tuple[set[str], list[FKEdge], list[FKEdge]]:
    """Relations reachable by ON DELETE CASCADE, the cascade edges, and modify edges."""
    target = canonical_table(target)
    closure = {target}
    frontier = [target]
    while frontier:
        parent = frontier.pop()
        for edge in snapshot.outgoing(parent):
            if edge.on_delete == "CASCADE" and edge.child not in closure:
                closure.add(edge.child)
                frontier.append(edge.child)
    cascade_edges = [e for e in snapshot.foreign_keys if e.on_delete == "CASCADE" and e.parent in closure]
    modify_edges = [
        e for e in snapshot.foreign_keys if e.parent in closure and e.on_delete.startswith("SET ")
    ]
    return closure, cascade_edges, modify_edges


def validate_closure(
    snapshot: ExtendedSnapshot,
    closure: set[str],
    cascade_edges: list[FKEdge],
    modify_edges: list[FKEdge],
    is_valid: Callable[[str], bool],
) -> list[str]:
    """Premises every cascade certificate needs; any failure -> fail closed."""
    reasons: list[str] = []
    touched = closure | {e.child for e in modify_edges}
    for relation in sorted(touched):
        if relation in snapshot.unmodelled:
            reasons.append(f"{relation}: {', '.join(snapshot.unmodelled[relation])}")
        if not is_valid(relation):
            reasons.append(f"{relation}: stale or missing watermark")
    for edge in cascade_edges + modify_edges:
        if edge.deferrable:
            reasons.append(f"{edge.name}: deferrable foreign key (cascade may run at commit)")
        if "(column list)" in edge.on_delete:
            reasons.append(f"{edge.name}: ON DELETE SET ... (column list) is not modelled")
    for modify in modify_edges:
        for other in snapshot.incoming(modify.child):
            if other is modify or other.on_delete != "CASCADE":
                continue
            if set(other.child_columns) & set(modify.child_columns):
                reasons.append(
                    f"{modify.child}: SET NULL/DEFAULT edge {modify.name} overlaps cascade edge "
                    f"{other.name}; deletion outcome would depend on trigger order"
                )
    return reasons


# ----------------------------------------------------------------- fixed baseline


def path_sum_bounds(
    snapshot: ExtendedSnapshot,
    target: str,
    direct_upper: int,
    *,
    is_valid: Callable[[str], bool],
    depth_cap: int,
    max_paths: int,
) -> CascadeResult:
    target = canonical_table(target)
    closure, cascade_edges, modify_edges = cascade_closure(snapshot, target)
    reasons = validate_closure(snapshot, closure, cascade_edges, modify_edges, is_valid)
    per: dict[str, int] = {r: 0 for r in closure}
    per[target] = direct_upper
    methods = ["path-sum"]
    saturate = False
    paths = 0

    def dfs(node: str, bound: int, depth: int, on_path: frozenset[str]) -> None:
        nonlocal saturate, paths
        if saturate:
            return
        for edge in snapshot.outgoing(node):
            if edge.on_delete != "CASCADE":
                continue
            if edge.child in on_path or depth + 1 > depth_cap:
                saturate = True
                return
            paths += 1
            if paths > max_paths:
                saturate = True
                return
            child_rows = snapshot.rows(edge.child) or 0
            child_bound = min(child_rows, bound * edge.max_children)
            per[edge.child] += child_bound
            dfs(edge.child, child_bound, depth + 1, on_path | {edge.child})

    dfs(target, direct_upper, 0, frozenset({target}))
    if saturate:
        methods = ["saturated-closure(|R| per relation)"]
        per = {r: snapshot.rows(r) or 0 for r in closure}
        per[target] = max(direct_upper, snapshot.rows(target) or 0) if _target_in_cycle(snapshot, target, closure) else direct_upper
    modified = _modified(snapshot, per, modify_edges)
    return CascadeResult(per, {r: 0 for r in closure}, modified, not reasons, reasons, methods, 0)


def _target_in_cycle(snapshot: ExtendedSnapshot, target: str, closure: set[str]) -> bool:
    return any(e.on_delete == "CASCADE" and e.child == target and e.parent in closure for e in snapshot.foreign_keys)


def _modified(snapshot: ExtendedSnapshot, per: dict[str, int], modify_edges: list[FKEdge]) -> dict[str, int]:
    modified: dict[str, int] = {}
    for edge in modify_edges:
        child_rows = snapshot.rows(edge.child) or 0
        modified[edge.child] = min(
            child_rows, modified.get(edge.child, 0) + per.get(edge.parent, 0) * edge.max_children
        )
    return modified


# ----------------------------------------------------------------- R8 fixpoint


def _residual_index(
    snapshot: ExtendedSnapshot, target: str, is_valid: Callable[[str], bool]
) -> dict[tuple[str, str], ResidualCertificate]:
    index: dict[tuple[str, str], ResidualCertificate] = {}
    for cert in snapshot.residuals:
        if target in cert.excluded_targets:
            continue
        if not all(is_valid(rel) for rel in cert.depends_on):
            continue
        key = (cert.edge_new, cert.edge_prior)
        if key not in index or cert.bound < index[key].bound:
            index[key] = cert
    return index


def _union_of_incoming(
    terms: dict[str, int], residuals: dict[tuple[str, str], ResidualCertificate]
) -> tuple[int, list[str]]:
    """Minimise ``Σ_k min(term_k, min_{l<k} K(k|l))`` over edge orders."""
    names = sorted(terms)
    if len(names) <= 1:
        return sum(terms.values()), []

    def cost(order: tuple[str, ...]) -> tuple[int, list[str]]:
        total = 0
        used: list[str] = []
        for position, name in enumerate(order):
            contribution = terms[name]
            for prior in order[:position]:
                cert = residuals.get((name, prior))
                if cert is not None and cert.bound < contribution:
                    contribution = cert.bound
                    used = used + [f"{cert.method}:{name}|{prior}"]
            total += contribution
        return total, used

    if len(names) <= MAX_PERMUTATION_EDGES:
        return min((cost(order) for order in permutations(names)), key=lambda item: item[0])
    ordered = tuple(sorted(names, key=lambda n: -terms[n]))
    return cost(ordered)


def fixpoint_bounds(
    snapshot: ExtendedSnapshot,
    target: str,
    direct_upper: int,
    direct_lower: int,
    *,
    is_valid: Callable[[str], bool],
    widening_iterations: int,
    use_residuals: bool = True,
    compute_lower: bool = True,
) -> CascadeResult:
    target = canonical_table(target)
    closure, cascade_edges, modify_edges = cascade_closure(snapshot, target)
    reasons = validate_closure(snapshot, closure, cascade_edges, modify_edges, is_valid)
    rows = {r: snapshot.rows(r) or 0 for r in closure}
    residuals = _residual_index(snapshot, target, is_valid) if use_residuals else {}
    incoming: dict[str, list[FKEdge]] = {r: [] for r in closure}
    for edge in cascade_edges:
        incoming[edge.child].append(edge)

    # Self-referencing cascades with a valid subtree certificate are handled
    # in closed form: |closure(S)| <= |S| * max_subtree, so the self-loop is
    # removed from the iteration instead of being widened to |R|.
    self_cert = {
        r: snapshot.self_closures[r] for r in closure
        if r in snapshot.self_closures and is_valid(r)
        and set(snapshot.self_closures[r].edges) == {e.name for e in incoming[r] if e.parent == r}
    }
    for relation in self_cert:
        incoming[relation] = [e for e in incoming[relation] if e.parent != relation]

    upper = {r: 0 for r in closure}
    upper[target] = min(direct_upper, rows[target])
    seed: dict[str, int] = {}  # pre-closure seed of relations with a self-closure certificate
    used_methods: set[str] = set()
    iterations = 0
    since_widen = 0
    widened: set[str] = set()
    while True:
        iterations += 1
        since_widen += 1
        new: dict[str, int] = {}
        seed_before = dict(seed)
        for relation in closure:
            if relation in widened:
                new[relation] = rows[relation]
                seed.pop(relation, None)  # a widened relation has no usable seed
                continue
            terms = {}
            for edge in incoming[relation]:
                term = upper[edge.parent] * edge.max_children
                cert = self_cert.get(edge.parent)
                if cert is not None and edge.parent != relation:
                    per_subtree = dict(cert.subtree_children).get(edge.name)
                    if per_subtree is not None and seed.get(edge.parent) is not None:
                        # Children of closure(S) <= |S| * max children of one subtree.
                        if seed[edge.parent] * per_subtree < term:
                            term = seed[edge.parent] * per_subtree
                            used_methods.add("subtree-children-certificate")
                terms[edge.name] = min(rows[relation], term)
            union, used = _union_of_incoming(terms, residuals)
            used_methods.update(used)
            base = direct_upper if relation == target else 0
            if relation in self_cert:
                used_methods.add("self-closure-certificate")
                seed[relation] = min(rows[relation], base + union)
                new[relation] = min(rows[relation], (base + union) * self_cert[relation].max_subtree)
            else:
                new[relation] = min(rows[relation], base + union)
        changed = [r for r in closure if new[r] != upper[r]]
        # A seed change must trigger another round even if U_P is capped at |P|.
        changed += [r for r in closure if seed.get(r) != seed_before.get(r) and r not in changed]
        # Monotone: the iterate never decreases (guards against a bug).
        upper = {r: max(upper[r], new[r]) for r in closure}
        if not changed:
            break
        if since_widen >= widening_iterations:
            widened.update(changed)
            used_methods.add("widening")
            since_widen = 0

    lower = {r: 0 for r in closure}
    if compute_lower:
        lower[target] = min(direct_lower, upper[target])
        for _ in range(len(closure) + 1):
            changed_any = False
            for edge in cascade_edges:
                candidate = lower[edge.parent] * edge.min_children
                if candidate > lower[edge.child]:
                    lower[edge.child] = min(candidate, upper[edge.child])
                    changed_any = True
            if not changed_any:
                break
        for relation in closure:
            if lower[relation] > upper[relation]:
                reasons.append(f"{relation}: inconsistent cascade interval")
    methods = ["relation-fixpoint"] + sorted(used_methods)
    modified = _modified(snapshot, upper, modify_edges)
    return CascadeResult(upper, lower, modified, not reasons, reasons, methods, iterations)
