# Implementation notes and explicit specification tension

The handoff's soundness rule is binding: the static path may prove only SAFE
from a conservative upper bound. PostgreSQL's `pg_stats` values and
`pg_class.reltuples` are estimates, not guaranteed upper bounds. A fixed
`SAFETY_MARGIN` cannot turn an arbitrary stale estimate into a mathematical
upper bound; a recent bulk load can exceed any fixed multiple before ANALYZE.

Accordingly, this implementation loads those catalogs for estimates and
experimentation but does not use them as a safety proof unless a fixture or
deployment-specific statistics provider marks the upper bound as certified.
Unique constraints and grammar-counted `VALUES` rows remain exact static
proof sources. This is a deliberate, documented resolution of a contradiction
inside the handoff: treating ordinary `pg_stats` estimates as sound would
silently violate the handoff's load-bearing safety property.

Experiments must report both the raw estimate-based opportunity and the
certified static resolution fraction. Any future provider that promotes an
estimate to a certified bound needs its own correctness argument and tests.

When an exact lower bound itself proves a violation, the static analyzer still
returns `undecidable` plus the exact interval. The pure verification engine,
not the analyzer, derives the `violated` verdict from that exact lower bound.
This preserves the specified analyzer contract while supporting the benchmark's
statically decidable dangerous slice without false positives from estimates.
