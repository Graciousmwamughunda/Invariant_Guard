# Soundness of the research extensions (R6, R7, R8, interval certificates)

Code: `src/invariantguard/extensions/`.  Tests that exercise each statement
against an exact PostgreSQL oracle are cited in brackets.  Open or partially
discharged obligations are collected in `docs/proof_obligations.md`.

## 0. Setting

**State and snapshot.** A *snapshot* `Σ` is computed by
`SnapshotBuilder.build` inside one `REPEATABLE READ READ ONLY` transaction
from full scans (never from `pg_statistic`/`pg_stats`).  It records, for
every relation `R` in scope, the watermark `w_Σ(R)` read in the same
transaction.  Watermarks are maintained by `BEFORE … FOR EACH STATEMENT`
triggers (`invariantguard_meta.bump_watermark`) on `INSERT/UPDATE/DELETE/
TRUNCATE`; a transaction that modifies `R` increments `w(R)` and the increment
becomes visible exactly when the transaction commits.

**Assumption W (watermark completeness).** Every committed change to the rows
of `R` was made by a statement that fired `R`'s statement trigger.  This holds
for DML and `TRUNCATE`.  It does *not* hold for `ALTER TABLE … DISABLE
TRIGGER`, `session_replication_role = replica`, `COPY` with triggers disabled
by superusers, or physical restores; these are outside the model
(`proof_obligations.md` PO-W1).

**Lemma 0 (validity).** If the state `S` satisfies `w_S(R) = w_Σ(R)` for every
relation `R` a certificate depends on, then under Assumption W the rows of
those relations in `S` equal their rows in `Σ`.
*Proof.* Any committed modification of `R` after `Σ` incremented `w(R)`
(trigger fired, increment committed with the modification); increments never
decrease.  Equal watermarks therefore imply no committed modification. ∎

Every certificate below is a statement about `Σ`; by Lemma 0 it transfers to
`S` whenever the provider's validity check (`is_valid`) passes for the
relations it depends on.  The provider fails closed otherwise
(`FailReason.STALE`) [`test_stale_child_watermark_fails_closed`,
`test_self_reference_certificate_invalidated_by_write`].

**Three-valued logic.** For a predicate `p` over target `T`, let
`TRUE(p)`, `FALSE(p)`, `NULL(p)` partition `T`.  A `DELETE/UPDATE … WHERE p`
affects exactly `TRUE(p)`.

**Interval certificate.** `C(p) = ⟨L, U, N, certified, provenance⟩` with the
claim `L ≤ |TRUE(p)| ≤ U` and `|NULL(p)| ≤ N`.  `certified` refers to the
upper side; `lower_certified` is a separate flag.  The implementation
represents it as `certificates.Interval(lo, hi, null_hi, …)`; constructing an
interval with `lo > hi` raises `InconsistentCertificateError` and the
provider fails closed [`test_interval_rejects_inverted_endpoints`,
`test_inconsistent_summary_fails_closed`].

**Exact premises** available in `Σ` (each computed by a full scan):

| premise | definition |
|---|---|
| `|T|` | `count(*)` |
| `F_c(v)` | exact frequency of value `v` in column `c` for the top-k values; `complete` flag if *all* values are listed; `residual_max` = max frequency of any unlisted value |
| `nonnull_c`, `null_c` | exact counts |
| histogram `H_c` | integer columns: bucket boundaries and *exact* row count per bucket |
| unique keys | valid, ready, immediate, non-partial, expression-free unique indexes/constraints |
| `F_{a,b}(u,v)` | exact joint frequencies (top-k pairs) + residual max |
| FK edge `e: P(k) ← C(x)` | catalog action, deferrability, `validated`; `maxc(e)` = exact max number of `C` rows referencing one `P` key, `minc(e)` = exact min over all `P` rows |
| residual certificates | §R8 |
| self-closure certificates | §R8 |

**Literal comparability (`exact_key`).** Frequencies are looked up by the
Python value of a literal only when Python equality provably coincides with
PostgreSQL equality: integer columns with integer literals (a non-integral
decimal literal is `NOMATCH`, matching no row), text columns with a
deterministic collation and string literals, booleans.  Otherwise the lookup
is `UNSUPPORTED` and only `max` frequencies are used.  (`PO-C1`)

---

## D. Interval certificates (Extension D)

**Atom rules.** For atom `a` on column `c`:

| atom | `U` | `L` | `N` |
|---|---|---|---|
| `c = v`, `v` comparable | `min(F_c(v) or residual_max, maxfreq)`; `1` if `c` unique | `F_c(v)` if listed, else 0 | `null_c` |
| `c = v` not comparable | `max_nonnull` (or 1 if unique) | 0 | `null_c` |
| `c = NULL` (any op with NULL literal) | 0 | 0 | `|T|` |
| `c <> v` | `nonnull_c − L(c = v)` | `nonnull_c − U(c = v)` | `null_c` |
| integer range `c op v` | Σ counts of buckets *intersecting* the range | Σ counts of buckets *contained* in the range | `null_c` |
| `c IN (v1..vm)` | `Σ_{distinct v_i} U(c = v_i)` (≤ `m·maxfreq`) | `Σ_{distinct} L(c = v_i)` | `null_c`, or `|T|` if a `NULL` element is present |
| `c NOT IN (…, NULL, …)` | 0 | 0 | `|T|` |
| `c NOT IN (v1..vm)` | `nonnull_c − L(IN)` | `nonnull_c − U(IN)` | as `IN` |
| `c IS [NOT] NULL` | exact | exact | 0 |
| `NOT p` | `|T| − L(p)` | `|T| − U(p) − N(p)` | `N(p)` |
| opaque / unsupported | `|T|` (uncertified grammar) | 0 | `|T|` |

**Theorem D1 (atom soundness).** For every atom rule, `L ≤ |TRUE(a)| ≤ U` and
`|NULL(a)| ≤ N`.

*Proof.* Equality: `TRUE(c = v)` is the set of rows with `c = v` (non-null), of
size `F_c(v)` if listed; if unlisted and the summary is complete it is 0, else
at most `residual_max`; with a unique key it is ≤ 1.  `NULL(c = v)` is the set
of rows with `c IS NULL`.  `<>`: `TRUE(c <> v) = nonnull_c − TRUE(c = v)`, so
substituting the bounds of the subtrahend in reverse gives the interval.
Range: an exact-count histogram partitions the non-null values into buckets;
every row satisfying the range lies in a bucket that intersects it, and every
row of a bucket contained in it satisfies it.  `IN`: `TRUE` is the disjoint
union over distinct listed values (duplicates in the list are removed before
summing; the *original* rule `m·maxfreq` counts duplicates and remains an
upper bound).  A `NULL` element makes the predicate `NULL` instead of `FALSE`
on non-matching rows, hence `N = |T|` — this case was found by the
property-based test (`NOT (b IN (NULL))` produced `L = 1` against a true 0
before the fix).  `NOT IN` with a `NULL` element is never `TRUE`.
`NOT p`: `TRUE(¬p) = FALSE(p) = T − TRUE(p) − NULL(p)`, so
`|TRUE(¬p)| ≤ |T| − L(p)` and `≥ |T| − U(p) − N(p)`. ∎

**Theorem D2 (decision rule).** Let the invariant require `A ≤ K`
(bounded delta `max_decrease`, `max_increase`, `max_abs_delta`,
`max_affected_rows`).  With a valid certificate:

* `U ≤ K` ⇒ every execution in the snapshot state satisfies the invariant
  (`CERTIFIED_SAFE`, static `SATISFIED`);
* `L > K` *and the lower side is certified* ⇒ if the action commits, it
  violates the invariant (`CERTIFIED_VIOLATION`, static `VIOLATED`, path
  `static-interval`);
* otherwise `UNDECIDABLE` → shadow execution / fail closed.

*Proof.* Immediate from `L ≤ A ≤ U`.  The limit used is the minimum of all
applicable parameters (the original analyzer ignored `max_abs_delta`, gap
G9). ∎

**Boundary — semantics of lower bounds.** A lower bound is a statement about
*successful* executions: if the statement fails (constraint violation,
`RESTRICT`, serialization failure) nothing commits.  `VIOLATED` therefore means
"would violate if committed"; blocking such an action is safe.  `E1` counts a
static violation as incorrect only when the oracle executes successfully and
the invariant holds.

**Boundary — INSERT.** `INSERT … VALUES` with `n` rows: `U = n`; `L = n` only
without `ON CONFLICT` (the original took `L = n` with `ON CONFLICT DO NOTHING`
too, over-blocking).  `INSERT … SELECT` fails closed (gap G5).

---

## A. R6 — conjunction with joint certificates

For `p = p1 ∧ … ∧ pk` with child intervals `[Li, Ui]`:

```
U(p) = min( min_i Ui , J_U )
L(p) = max( Σ_i Li − (k−1)|T| ,  max_{i: pi ⇒ pj ∀j} Li ,  J_L )
N(p) ≤ min(|T|, Σ_i Ni)
```

`J_U`, `J_L` come from joint certificates over the conjuncts:

1. **contradiction** (`J_U = 0`): two equalities on one column with different
   comparable keys; empty intersection of integer ranges; a key outside an IN
   list on the same column; `IS NULL` together with any comparison on the same
   column;
2. **fused range**: all integer range atoms on one column are intersected and
   bounded with the histogram (`U` and `L` of the fused range);
3. **composite unique key**: equality/IN atoms with non-null comparable
   literals on all columns of a certified unique key ⇒ `J_U = Π |list_i|`;
4. **exact joint frequency** `F_{a,b}` for listed pairs (`J_U = J_L` = count),
   residual max for unlisted pairs;
5. **joint maximum frequency** when literals are not comparable.

**Theorem R6.** `L(p) ≤ |TRUE(p)| ≤ U(p)` and `|NULL(p)| ≤ N(p)`.

*Proof.* `TRUE(p) = ∩ TRUE(pi)` ⇒ `|TRUE(p)| ≤ Ui` for all `i`.  Each joint
certificate bounds `TRUE` of a sub-conjunction `q` with `TRUE(p) ⊆ TRUE(q)`,
hence bounds `|TRUE(p)|` from above: (1) the sub-conjunction is unsatisfiable
on non-null values and a comparison is never `TRUE` on `NULL`; (2) the fused
range is the exact constraint on `c` implied by the range atoms; (3) a unique
key admits at most one row per key tuple, and the IN-lists enumerate at most
`Π |list_i|` tuples; (4)/(5) as in D1 on the pair column.
Lower side: Fréchet/Bonferroni `|∩ Ai| ≥ Σ|Ai| − (k−1)|T|`; containment: if
`pi ⇒ pj` for all `j` (checked by the sound syntactic `implies`, which only
answers *yes* for identical atoms, equality inside an IN list, narrower integer
ranges and `IS NOT NULL` implied by a comparison), then `TRUE(p) = TRUE(pi)`;
`J_L` is an exact count for the pair.  `NULL(p)`: a conjunction is `NULL` only
if some conjunct is `NULL`. ∎

**Counterexample guarded against.** Treating the optimizer's correlation or
`n_distinct` as a joint certificate would yield bounds below the truth on
correlated data; no rule reads `pg_stats`.  Statistical estimates are never
marked certified.

**Complexity.** `O(k²)` implication checks and `O(k)` lookups per
conjunction; snapshot cost one `GROUP BY` per declared/indexed column pair.

---

## B. R7 — disjunction with certified overlap subtraction

For `p = p1 ∨ … ∨ pk`, let `Ui` be certified upper bounds and
`Lij ≤ |TRUE(pi) ∩ TRUE(pj)|` certified *lower* bounds on pairwise
intersections, computed by the R6 machinery on `pi ∧ pj` (exact premises
only, never an estimate).

```
U(p) = min( |T| , Σ_i Ui − w(T*) )        T* = a maximum-weight spanning tree of K_k with weights Lij
L(p) = max( max_i Li , Σ_i Li − Σ_{i<j} U(pi ∧ pj) )
N(p) ≤ min(|T|, Σ Ni)
```

**Theorem R7 (Hunter–Worsley bound with certified overlaps).** If
`|TRUE(pi)| ≤ Ui` and `Lij ≤ |TRUE(pi) ∩ TRUE(pj)|`, then for **every**
spanning tree `T` of the complete graph on `{1..k}`:
`|∪ TRUE(pi)| ≤ Σ Ui − Σ_{(i,j)∈T} Lij`.

*Proof.* Hunter (1976) / Worsley (1982): for any spanning tree,
`|∪ Ai| ≤ Σ|Ai| − Σ_{(i,j)∈T} |Ai ∩ Aj|`.  (Induction on `k`: remove a leaf
`ℓ` attached to `m`; `|∪_{i} Ai| ≤ |∪_{i≠ℓ} Ai| + |Aℓ| − |Aℓ ∩ Am|` because
`Aℓ ∩ Am ⊆ Aℓ ∩ ∪_{i≠ℓ} Ai`.)  Replacing `|Ai|` by larger `Ui` and
`|Ai ∩ Aj|` by smaller `Lij` only increases the right-hand side. ∎
The maximum spanning tree (Prim, `O(k²)`) gives the tightest such bound.
For `k = 2` it is exactly `U1 + U2 − L(p1 ∧ p2)`.

**Counterexample — why not all pairs.** Three identical one-row predicates:
`Σ Ui − Σ_{i<j} |Ai ∩ Aj| = 3 − 3 = 0 < 1 = |∪ Ai|`.  Subtracting every
pairwise overlap (inclusion–exclusion truncated after the second term) is a
*lower* bound (Bonferroni), not an upper bound
[`test_pairwise_subtraction_counterexample_and_tree_is_sound`; 300 random set
families in `test_hunter_worsley_is_sound_on_random_set_families`].

**Consistency check.** If some `Lij > min(Ui, Uj)` the premises contradict
each other; `hunter_worsley_upper` raises `InconsistentCertificateError` and
the bound fails closed [`test_inconsistent_overlap_fails`].

**Lower side.** `|∪ Ai| ≥ max |Ai|` and Bonferroni
`|∪ Ai| ≥ Σ|Ai| − Σ_{i<j}|Ai ∩ Aj|`, with certified `Li` and pair *upper*
bounds.

**Scope limit.** At most `max_disjuncts_for_overlap` (16) disjuncts get
pairwise certificates (`O(k²)` conjunction evaluations); beyond that the
original sum rule is used (sound, looser).

---

## C. R8 — cascade propagation

### C.1 Model

`DELETE` on target `T₀` with direct interval `[L₀, U₀]`.  Cascade graph: edges
`e: P → C` for `ON DELETE CASCADE` FKs; modify edges for `SET NULL`/`SET
DEFAULT`.  The *closure* is the set of relations reachable from `T₀` through
cascade edges (cycles allowed).  `D_R` = set of rows of `R` deleted by the
statement.  PostgreSQL semantics used: a child row is deleted iff it
references (all FK columns non-null, `MATCH SIMPLE`) a deleted parent row;
cascades are applied until no more rows qualify; `RESTRICT/NO ACTION`
children make the statement fail (no rows deleted — lower bounds are
conditional on success, upper bounds hold trivially).

**Premises checked (fail closed otherwise, `validate_closure`)**: every
closure relation and every modify child has a valid watermark; no unmodelled
user trigger, rewrite rule, RLS policy, inheritance or partitioning on any
of them; no deferrable cascade; `SET NULL/DEFAULT (column list)` and
`SET NULL/DEFAULT` edges whose columns overlap cascade FK columns (which could
change cascade membership) are rejected [`test_unmodelled_trigger_fails_closed`].

### C.2 Relation-level fixpoint

For each relation `R` in the closure, with incoming cascade edges
`e1..em` (parents `Pi`), define the monotone operator

```
Φ(U)_R = min( |R| , base_R + UNION_R(U) )
base_R = U₀ if R = T₀ else 0
UNION_R(U) = min over orderings π of Σ_k min( U_{P_πk}·maxc(e_πk) ,  min_{l<k} K(e_πk | e_πl) )
```

where `K(e | e')` is a *residual certificate*: `|E_e \ E_e'| ≤ K` with
`E_e` = child rows matched through `e` to deleted parent rows.

**Theorem R8.1.** Let `U*` be any post-fixpoint (`Φ(U*) ≤ U*`) reached from
`U⁰ = (U₀ at T₀, 0 elsewhere)` by Kleene iteration, possibly widened (any
component replaced by `|R|`).  Then `|D_R| ≤ U*_R` for every `R`.

*Proof.* Let `D⁽ⁿ⁾_R` be the rows deleted within cascade "round" `n`
(rows of `T₀` matching the predicate in round 0; rows referencing a row
deleted in rounds `< n` in round `n`).  PostgreSQL's final deleted set is
`D_R = ∪_n D⁽ⁿ⁾_R` (finite since rows are finite).  Induction on `n` shows
`|∪_{m≤n} D⁽ᵐ⁾_R| ≤ Φⁿ(U⁰)_R`: a child row deleted by round `n` is in some
`E_e` for an incoming edge `e` whose parent row was deleted by round `n−1`;
`|E_e| ≤ |D_P|·maxc(e)` because each deleted parent key is referenced by at
most `maxc(e)` child rows; the union over incoming edges in any order is at
most `Σ_k |E_{πk} \ ∪_{l<k} E_{πl}| ≤ Σ_k min(|E_πk|, min_{l<k} K(e_πk|e_πl))`.
`Φ` is monotone, so the iterates increase and are dominated by any
post-fixpoint; widening replaces values by `|R|`, a trivially valid bound, and
the iteration then stabilises in at most `|closure|` further rounds per widened
relation.  Cycles need no special case and no depth cap is required. ∎

**Residual certificates (`K`).**

* **fk-dominance** (`K = 0`, catalog-proven): two cascade FKs of `C` to the
  same parent where the columns of `e'` are a sub-key of `e` mapped to the same
  unique key.  Then `E_e ⊆ E_e'`.  Requires both constraints `validated`
  (a `NOT VALID` FK may have rows that violate it).
* **fk-shortcut-dominance** (`K = 0`, catalog-proven): shortcut diamond
  `R → P → C`, `R → C` where every column `x` of the direct FK `C(x) → R(k)`
  also appears in the FK `C → P`, mapped to a `P` column that the FK
  `f: P → R` maps to the same `k`.  A `C` row matched through `C → P` to a `P`
  row deleted *through f* carries in `x` the key of a deleted `R` row, so it is
  in `E_direct`.  Conditions: `f` is `P`'s only incoming action edge and `P` is
  not the action target (otherwise `P` rows could be deleted without their `R`
  parent); all three FKs validated.
* **diamond-commutation** (data-verified at snapshot time): two parents
  `A, B` of `C`, each with a single cascade parent, the same root, and the scan
  verified that for every `C` row both ancestors reach the same root key;
  `K` = number of `C` rows with `e'` columns null and `e` columns non-null.
  Depends on the watermarks of `A, B, C` and the root.

**Self-closure certificate** (data-verified).  For a relation `R` whose
self-referencing cascade edges `E_self` (single column, one referenced key)
form an acyclic forest of height `< self_reference_max_depth` (verified by a
depth-capped recursive scan; a reference cycle or a deeper chain yields no
certificate): `M_R = max_r |sub(r)|` and, for each outgoing cascade edge
`e: R → C` from that key, `M_e = max_r |{c ∈ C : c references sub(r) via e}|`.

**Theorem R8.2.** With a valid self-closure certificate for `R` and seed
`S_R` = rows of `R` deleted *not* through `E_self` (bounded by
`σ_R = base_R + UNION over non-self edges`):
`|D_R| ≤ σ_R · M_R` and, for `e: R → C`, `|E_e| ≤ σ_R · M_e`.

*Proof.* `D_R = ∪_{s∈S_R} sub(s)` (closure under `E_self`); each `sub(s)` has
at most `M_R` rows and at most `M_e` `C`-rows reference it. ∎
The implementation removes `E_self` from the iteration (`R`'s value no longer
depends on itself), records the seed and re-iterates whenever a seed changes
(even if `U_R` is capped at `|R|`), and drops the seed of a widened relation
[`test_self_reference_subtree_certificate_is_tight_and_sound`,
`test_cyclic_self_reference_data_gets_no_certificate`,
`test_subtree_children_certificate`].

**Lower bounds.** `L_R = max(L₀ at T₀, max_{e: P→R} L_P · minc(e))` iterated
over the closure (`minc(e)` = exact minimum number of children over *all*
parent rows; each deleted parent has at least `minc(e)` distinct children and
distinct parents have disjoint children *per edge*).  Valid only for
successful executions.  If any `L_R > U_R` the provider fails closed.

**SET NULL / SET DEFAULT.** Rows modified in `C` through modify edge `e`:
`≤ U_P · maxc(e)`; they are not deleted, so they do not seed further
cascades; edges that could change cascade membership are rejected (C.1).

**Complexity.** Each round is `O(|E| + Σ_R m_R!·m_R)` with the ordering search
limited to `m_R ≤ 6` incoming edges (otherwise the plain sum, sound); widening
after `widening_iterations` (64) rounds bounds the iteration count.
Snapshot: one `GROUP BY` per FK for `maxc/minc`, one join per commutation
candidate, one depth-capped recursive scan per self-referencing relation and
per outgoing edge.

**Fixed baseline (`path_sum_bounds`).** The original per-path summation with
gaps G1/G2/G4 closed: composite FKs are read, and any cycle, depth-cap hit or
more than `max_cascade_paths` paths bounds every closure relation by its row
count.  Sound by the same argument as the original R8 restricted to acyclic,
fully enumerated path sets.

---

## E. End-to-end statement

**Theorem E (extended static path).** Assume W, the snapshot premises above,
and that the action is executed by `WatermarkLockedExecutor`, which (1) locks
the watermark rows of every relation the certificates depend on
(`SELECT … FOR UPDATE`, sorted order), (2) re-validates the certificates
against the locked watermark values, (3) executes and commits in the same
transaction.  If the extended analyzer returns `SATISFIED` for every relevant
invariant, the committed action satisfies them.

*Proof sketch.* Writers bump watermarks in a `BEFORE STATEMENT` trigger with
`INSERT … ON CONFLICT DO UPDATE`, which takes the same row lock; after step 1
no other transaction can begin modifying a locked relation until commit, and
any transaction that already modified one has committed (step 1 waited for its
lock) and its bump is visible under `READ COMMITTED` to the next statement.
Hence the data the certificate describes is the data the statement runs on
(Lemma 0), and Theorems D2/R6/R7/R8 apply. ∎
E7 measures this: 0 unsafe commits through the locked static path in 90
trials across three schedules; decide-then-execute-separately (the original
proxy order) admitted unsafe commits whenever the write fell between decision
and execution — that window is a property of the proxy design, documented and
not claimed as closed for the shadow path (`proof_obligations.md` PO-E2).

**Sequence guard.** In a multi-statement action, statement `i` is certified
statically only if no earlier statement writes (gap G8); otherwise it goes to
shadow execution, which executes the sequence.

## References (established results used)

* D. Hunter, "An upper bound for the probability of a union", J. Appl. Prob. 13 (1976).
* K. J. Worsley, "An improved Bonferroni inequality and applications", Biometrika 69 (1982).
* M. Fréchet (1935) bounds for conjunctions; Bonferroni inequalities.
* Kleene fixpoint iteration and widening: P. Cousot, R. Cousot, POPL 1977.
* PostgreSQL 16 documentation: §5.4.5 Foreign Keys (`MATCH SIMPLE`, referential actions, `SET NULL (column list)`), `CREATE TRIGGER`, transaction isolation.
