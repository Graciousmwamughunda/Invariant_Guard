# Theorems 4.3 and 4.5 against the implementation

Status, 2026-12-15: **this audit was done by reading the code; nothing was run.**  The tests and the
experiment it introduces (`tests/research/test_theorem_cascade_pg.py`,
`tests/research/test_theorem_e2e_pg.py`, `scripts/run_contention.py`, notebook
`24_theorems_and_contention.ipynb`) have not been executed yet; their results go into
`results/theorems/` and `results/reports/CONTENTION_REPORT.md` when run on the second machine.

Each proof step is mapped to the code that has to make it true and to the test that attacks it.
"OK" means the code does what the proof step needs; "finding" means the paper, the code or the
theorem's premises should change.

## Theorem 4.3 — cascade soundness (`extensions/cascade_overlap.py`, `extensions/snapshot.py`)

| # | Proof step | Code | Reading | Attacked by |
|---|---|---|---|---|
| C1 | $t_i=\min(U_{P_i}\cdot maxc(e_i),|R|)$ bounds $|E_i|$ | `fixpoint_bounds`: `term = upper[parent] * edge.max_children`, `min(rows[relation], term)` | OK | G1–G5 |
| C2 | $maxc(e)$ is the exact maximum number of children of one parent key | `_fk_stats`: `max(count(*)) GROUP BY` child key columns, rows with a NULL key column excluded (they reference nothing under MATCH SIMPLE/FULL) | OK | G1 (composite keys, NULLs) |
| C3 | $|\bigcup_i E_i|\le\sum_i\min(|E_i|,\min_{j<i}|E_i\setminus E_j|)$ for any order | `_union_of_incoming`: every prior edge's residual can only lower the term | OK | G1, G3, G5 |
| C4 | "best edge order" | exhaustive over permutations for ≤ 6 incoming edges, otherwise one order (descending terms) | **finding F2**: the paper should say "the best order (exhaustive up to six incoming edges)"; any order is sound, so soundness is unaffected | G5 (7–9 edges) |
| C5 | FK dominance, κ = 0, catalog-proven | `_dominance`: same parent, both `CASCADE`, both `validated`, prior's columns map to the same parent columns as in the new edge | OK | G3 |
| C6 | a third residual kind exists | `_shortcut_dominance` (R→P→C with R→C, catalog-proven, κ = 0; P must have no other incoming cascade/modify edge and is excluded as target) | **finding F1**: the paper names two kinds; add "shortcut diamonds" (one clause) | G3 |
| C7 | diamond commutation, data-verified, bounded by $|E_2\setminus E_1|$ | `_commutation`: each ancestor has exactly one incoming `CASCADE` edge, from the same root; no `SET NULL/DEFAULT` into child or ancestors; full scan finds 0 rows whose two ancestors reach different root keys; κ = rows with $e_1$ NULL and $e_2$ non-NULL; excluded when the target is an ancestor; tied to the watermarks of both ancestors and the child | OK — the "single incoming edge" condition is what makes the argument valid (an ancestor deleted by another path would break it) | G2 (commuting and one-row-broken diamonds; the broken case asserts no certificate) |
| C8 | post-fixpoint, widening | the loop ends only when no bound *and* no seed changed, so the result satisfies $U=\Phi(U)$; `upper = max(upper, new)`; widened relations are held at $|R|$ | OK | G1 with `widening_iterations` 1, 2, 64 |
| C9 | subtree certificate | `_self_closures`: single-column self edges with one common key column; recursive scan from every row (subtree size includes the root; a row reached twice is counted twice, which only over-counts); any chain reaching `self_reference_max_depth` → no certificate | OK | G4 (forest, 120-row chain, data cycle — asserts no certificate —, two self edges; depth caps 4 and 64) |
| C10 | children of a certified subtree | `subtree_children`: children along an edge out of the self-referencing relation are bounded by seed × the largest per-subtree child count | **finding F3**: this term is in the code but not in the paper's Φ; one sentence in §4.3 | G4 (table `d`) |
| C11 | seeds mix rounds | `seed` is updated inside a round and read by later relations of the same round | OK at the post-fixpoint (termination requires stable seeds); note only | G4 |
| C12 | lower bounds | `min_children` is the minimum over *all* parent rows (0 if some parent has no child); propagated edge by edge with `max` (never summed); capped by the upper bound; holds for successful executions | OK | G1–G5 (`lower ≤ deleted`) |
| C13 | fail-closed premises | `validate_closure`: unmodelled relations (triggers, rules, RLS, inheritance, partitions), stale watermarks, deferrable FKs, `SET ... (column list)`, SET NULL/DEFAULT columns overlapping a cascade key | OK | G1 |
| C14 | rows modified via SET NULL/DEFAULT | `_modified`: per modify edge, $U_P\cdot maxc(e)$, summed per child, capped by $|R|$ | OK; checked against an independent before/after comparison in the test | G1 |

Theorem 4.3's own premise ("every premise is valid in the executed state") is what Theorem 4.5
discharges.

## Theorem 4.5 — end-to-end soundness, guarded configuration (`extensions/locked_executor.py`, `extensions/watermarks.py`)

| # | Proof step | Code | Reading | Attacked by |
|---|---|---|---|---|
| E1 | every write to a locked relation must take its watermark row first | `BEFORE INSERT OR UPDATE OR DELETE OR TRUNCATE ... FOR EACH STATEMENT` trigger; fires before any row is touched, also for 0-row statements and for the statements PostgreSQL runs for referential actions | OK (cascade bump also checked by `test_pipeline_watermarks_pg.py`) | P1–P4 |
| E2 | the certificate's premises are all locked | lock set = cascade closure + SET NULL/DEFAULT children (`_lock_set`), the same relations `validate_closure` requires valid | OK | P1–P3 |
| E3 | only versions read under the lock are used | `reader.values = dict(pinned)`; a relation without an armed trigger is absent and fails closed (the E15 fix) | OK | existing failure tests |
| E4 | the executed state is the locked state | READ COMMITTED: the action's statement takes its snapshot after the lock; REPEATABLE READ / SERIALIZABLE: snapshot taken by the lock statement, a concurrent bump raises a serialization failure, the whole cycle is retried | OK | P2 (in-flight writer, three levels) |
| E5 | relations the statement only *reads* | certificate path: not locked; sound because a sub-query or other relation makes the predicate opaque (trivial bound, no admit). Probe path: `referenced_relations` added to the lock set; counts outside the armed set are refused | OK | P4 sub-query test (all four configurations) |
| E6 | writes reaching a locked relation indirectly | a cascade from a parent outside the lock set runs a statement on the child, whose trigger blocks; an UPDATE moving rows into the predicate bumps the target | OK | P4 outside-parent and moved-rows tests |
| E7 | the trial's measurement is the committed execution | savepoint, pre/post fact queries in the same transaction, commit only if every invariant is SATISFIED; lock set extended with the invariants' **scope** tables | **finding A2**: the lock covers the tables the scope *names*, not the tables the fact query *reads*; the theorem needs "every invariant's scope names the tables its fact queries read" (true for every invariant in our experiments) | premise test A2 (xfail) |
| E8 | the schema checked is the schema executed | cascade closure, lock set, relevance filter and certificate all come from the snapshot's / stack's catalog; DDL fires no DML trigger | **finding A1**: a foreign key changed (e.g. `RESTRICT`/`SET NULL` → `CASCADE`) or a trigger/rule added between snapshot and commit is not detected; the theorem needs "no DDL on a relation of the lock set between snapshot and commit" (or a catalog re-check under lock) | premise test A1 (xfail) |
| E9 | the guarded configuration is what runs | `WatermarkLockedExecutor(..., trial_under_lock=False, count_probe=False)` by default | **finding F7**: the defaults are the unguarded/certificate-only configuration; the paper's claim is for both flags on | — |
| E10 | the trigger assumption (PO-W1) | `watermark_bypass_risks` audits roles and disarmed triggers; negative controls in E15 show the assumption is necessary | OK (stated as the theorem's assumption) | E15 part B |

## Suggested changes (not made; for discussion)

1. **Theorem 4.5 premises (paper).** Add to the assumption: "no relation of the lock set changes its
   schema between the snapshot and the commit, and every invariant's scope names the tables its
   fact queries read."  Both hold in every experiment of the paper.
2. **Close A1 in code.** Under the lock, take `LOCK TABLE <lock set> IN ROW EXCLUSIVE MODE` (any
   DDL that adds or changes a foreign key, trigger, rule or policy on these tables needs a
   conflicting lock and must wait), then compare the live foreign keys, non-internal triggers,
   rules and RLS flags of the lock set with the snapshot's; fail closed on any difference.
3. **Close A2 in code.** Parse every relevant invariant's fact queries (pglast, as the probe
   already does) and refuse the trial (`refused-unprotected`) if they read a table outside the scope.
4. **F7.** Make the guarded configuration the default of the executor (or of the proxy), keeping
   the unguarded mode behind an explicit flag.
5. **F1–F3 (paper wording).** Shortcut diamonds as a third residual kind; "best order, exhaustive up
   to six edges"; the subtree-children term.

Each code change needs its own tests and a re-run of the affected experiments before the paper
may rely on it.
