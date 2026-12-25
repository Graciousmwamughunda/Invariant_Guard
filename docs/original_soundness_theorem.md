# The original InvariantGuard soundness theorem — statement and audit

The original theorem is preserved verbatim in `docs/CCFA_SOUNDNESS_THEOREM.md`
(unchanged since tag `baseline-original`, commit `bb5af8b`).  This file states
it compactly and records where the **original implementation** does not meet
its premises.  Every gap below is reproduced by a test that runs the
untouched original provider against PostgreSQL 16.4 and compares it with an
exact oracle (`tests/research/test_baseline_gaps_pg.py`,
`tests/research/test_pipeline_watermarks_pg.py`).  The original code is not
modified; the extended provider fixes the gaps and is selected explicitly.

## Statement (original)

For an action `a` on target `T` in state `S`, `A(S,a)` is the number of
affected rows.  Rules R1–R8 (exact hint, table cardinality, unique equality,
maximum frequency, finite `IN`, conjunction = min, disjunction = sum capped by
`|T|`, cascade = parent bound × max children, depth cap 8, cycles cut by a
`seen` set) produce `U`.  **Theorem 1:** if `certified = True` and every
referenced watermark is valid, then `A(S,a) ≤ U`.  A static `SATISFIED`
verdict follows when `U ≤ K`.  The end-to-end theorem additionally assumes a
single enforcement point and verification and commit in one atomic
serializable transaction "or an equivalent commit-time witness revalidation
protocol".

The *mathematics* of R1–R7 is correct for the grammar as stated (G1–G6 below are
implementation gaps, G7–G12 integration gaps).  The gaps are
premises that the implementation does not establish.

## Gaps found (all reproduced against PostgreSQL 16.4)

| # | Premise assumed by the proof | What the original implementation does | Reproduction (original bound vs. truth) |
|---|---|---|---|
| G1 | R8 "cycles are cut … not used to claim a tighter bound" | a self-referencing `ON DELETE CASCADE` is skipped by `seen`, so descendants reached through the cycle are not counted | self-ref tree: bound 1, truth 20 (`test_self_referencing_cascade`) |
| G2 | R8 covers all FK cascades | only single-column FKs are read (`array_length(conkey,1)=1`); composite FKs are invisible | composite FK: bound 1, truth 51 |
| G3 | R3 "column declared unique" | a *partial* unique index (`WHERE …`) is accepted as a uniqueness certificate | `DELETE/UPDATE … WHERE c = v`: bound 1, truth 31 |
| G4 | R8 "refusing certification at the depth cap" | at depth 8 the parent's row count is returned and *deeper descendants are dropped* while `certified` stays true | chain of 10: deeper relations missing |
| G5 | R2 bounds predicate-free actions on `T` | `INSERT … SELECT` is bounded by `|T|` of the *target*, unrelated to the source size | bound `|T|`, truth larger |
| G6 | statement covers the action | multi-table `TRUNCATE a, b` is bounded only for the first table | second table ignored |
| G7 | "watermark equals the observed watermark" | the original Experiment 1 runner passes `lambda t: snapshot.write_watermarks.get(t)` — the snapshot is compared with itself, so staleness can never be detected | concurrent write after snapshot is not detected (`test_original_runner_watermark_reader_cannot_detect_staleness`) |
| G8 | each statement is certified in the state it runs in | in a multi-statement action, statement *i > 1* is certified against the pre-sequence snapshot | `INSERT 101 rows; DELETE WHERE region = 3`: the pipeline returns **SAFE**, the DELETE removes 121 rows > limit 25 (`test_original_pipeline_admits_unsafe_multi_statement_action`) |
| G9 | invariant parameters are all checked | `max_abs_delta` of a bounded-delta invariant is ignored by the static check | by code inspection (`StaticAnalyzer` reads only `max_decrease`/`max_increase`); extended fix tested in `test_max_abs_delta_is_respected` |
| G10 | UPDATE cannot change `count(*)` | applied even when the target has a user trigger/rule that inserts or deletes | by code inspection; extended analyzer refuses (fail closed) when a trigger/rule exists |
| G11 | relevance filter selects every invariant reachable by cascade | relevance stops after 8 cascade levels (fail-open for deeper invariants) | by code inspection (`CascadeGraph.closure(depth_cap=8)`); extended stack uses an unbounded closure |
| G12 | relevance filter selects every invariant on a relation the action can change | relevance follows only `ON DELETE` actions, only in schema `public`, and ignores triggers and rewrite rules; it applies the invariant's operation/column scope to cascade-reached tables; the UPDATE row-count rule checks triggers on the target only | `UPDATE parent SET k = …` with `ON UPDATE CASCADE` to `child` whose trigger inserts into `audit`: invariant "audit gains 0 rows" is dropped, pipeline answers **SAFE**, the action adds 50 audit rows (`tests/research/test_write_effects_pg.py`); also an `ON UPDATE CASCADE`-scoped child invariant and a cascade in schema `s` are dropped |

Gaps G1–G6 make Theorem 1's conclusion false for the implementation (a
certified `U < A` exists).  G7–G9 and G12 break the end-to-end theorem even where the
bound is right.  In the controlled synthetic workload of Experiment E1
(`results/reports/RESEARCH_REPORT.md`) the original provider produced
certified under-estimates and static `SATISFIED` verdicts for actions that
actually violated the invariant; the counts are reported there.

## Where the theorem *is* supported

* R1–R7 on single-table predicates over full (non-partial) unique keys and
  exact maximum frequencies: the `fixed` ablation (original rules, premises
  repaired) showed no counterexample in the hypothesis-generated databases of
  `tests/research/test_property_soundness_pg.py` nor in the E1 workloads.
* The architectural fail-closed rule (`UNDECIDABLE` → shadow) is respected by
  the engine.

## Relationship to the extension

The extended provider (`src/invariantguard/extensions/`) re-establishes
Theorem 1's premises (fixes G1–G12, see `CHANGELOG.md`) and then *tightens*
the rules (R6/R7/R8/interval).  Its statement and proofs are in
`docs/extension_soundness_theorems.md`; open obligations in
`docs/proof_obligations.md`.
