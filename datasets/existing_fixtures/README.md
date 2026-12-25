# Existing fixtures (from the original project)

The original fixtures are kept where the original code expects them, so that
the original scripts and tests run unchanged:

* `datasets/schema_fixtures/` — the five schema fixtures (banking, healthcare,
  HR/payroll, Northwind-derived, migration history).
* `datasets/ig_bench/` — IG-Bench candidates and releases v1–v3
  (`releases/` is git-ignored in the original repository but shipped in the
  release ZIP).

They are not copied here to avoid two diverging versions.
