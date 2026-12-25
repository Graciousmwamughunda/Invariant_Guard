# Invariant language v1

An invariant is immutable after parsing and has exactly the fields defined in
the implementation handoff: `scope`, `pre_query`, `post_query`, `relation`,
and `severity`, plus a stable identifier and human-readable description.

`scope.tables` is mandatory. `scope.columns` and `scope.operations` narrow the
relevance intersection. Empty columns or operations mean all columns or all
supported operations for the scoped tables. Queries must be a single
PostgreSQL `SELECT`; write-capable or multi-statement query text is rejected.

Relations:

- `point`: compare the post value with `expected` using `operator`.
- `bounded-delta`: constrain `post - pre` with `max_decrease`,
  `max_increase`, and/or `max_abs_delta`.
- `structural`: a point relation whose fact query normally targets catalogs.
- `rate-window`: require the post-query count to be no greater than `limit`.
- `custom-expr`: evaluate a restricted expression over `pre` and `post`.

The restricted expression evaluator never invokes Python `eval`. Calls,
attribute access, imports, comprehensions, assignment expressions, and names
other than `pre`/`post` are rejected before interpretation.

Static proof hints live in relation parameters because they describe how the
formal relation maps to an affected-row bound. `static_metric` may be
`table_row_count` or `affected_rows`. These hints never weaken a relation:
they only let the static analyzer prove that the same declared relation holds.

`sequence_cumulative: true` evaluates each post value against the fact sampled
before the first action in a proposed sequence. This expresses cumulative
multi-step invariants without adding a separate special-case relation type.

