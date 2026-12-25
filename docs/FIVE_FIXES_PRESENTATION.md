# InvariantGuard — Five CCF-A Blocker Fixes

## Status

This package implements the methodological/code fixes. It deliberately does not fabricate experimental results that require a live PostgreSQL run or a frontier-model API.

## 1. Soundness theorem — FIXED

InvariantGuard now has a code-aligned formal soundness statement for the certified static fragment. The proof is by structural induction over the implemented predicate grammar and covers exact cardinality, table cardinality, unique equality, maximum-frequency equality, finite `IN`, Boolean conjunction/disjunction, and bounded cascades.

The implementation remains fail-closed: missing/stale certificate data or unsupported syntax returns `UNDECIDABLE` rather than `SATISFIED`.

The paper-level theorem is:

> If a certificate is valid and the static analyzer returns `SATISFIED`, the certified affected-row bound is a conservative upper bound on the true affected-row cardinality. If the bound is below the invariant threshold, the invariant is satisfied.

End-to-end enforcement additionally assumes complete interception and atomic verification/commit or commit-time witness revalidation.

## 2. Held-out generalization — FIXED

The development set remains the three original domains. The held-out set is now explicitly separated into five unseen domains:

- banking
- SaaS / multi-tenant
- inventory / warehouse
- healthcare
- education

Each has an independent schema, seed database, and invariant set. The protocol requires at least five seeds, at least 200 cases per domain, and a frozen system before held-out execution.

No threshold, parser, rule, prompt, or decision policy may be tuned after seeing held-out results.

## 3. Agent study independence — FIXED

The agent runner no longer requires an InvariantGuard-derived unsafe detector. It accepts an `independent_oracle` callback instead.

The correct evaluation loop is:

`frontier model -> SQL proposal -> InvariantGuard -> PostgreSQL -> independent committed oracle`

The oracle is independent of the IG IR compiler/relevance filter. Agent safety is measured from actual database state, not from IG's own decision.

Required agent metrics are unsafe actions proposed, unsafe actions committed, unsafe actions prevented, safe task completion, retries/replans, block/escalation counts, and latency.

A frontier model/API is still an execution dependency; the package does not claim that an unavailable API was used.

## 4. UNDECIDABLE_AFTER_SHADOW diagnosis — FIXED

Shadow failures now expose machine-readable diagnostic categories in the evidence trace, including timeout, missing object, transaction failure, SQL/programming error, and the underlying exception class.

The evaluation protocol re-runs every unresolved case against live PostgreSQL and produces a reason histogram.

The security interpretation is explicit:

- `SAFE` = permitted to commit
- `BLOCK` = prevented
- `ESCALATE` = prevented pending approval
- unresolved/error = prevented

Therefore the primary security metric is `unsafe_commit_rate`, not F1.

The target is zero unsafe commits. A high escalation rate is reported separately as a utility/cost issue.

## 5. Static-path instrumentation — FIXED

InvariantGuard now records the verification path for each evaluated action:

- `STATIC`
- `SHADOW`
- `STATIC_THEN_SHADOW`
- `MIXED`
- `NONE`

Shadow evidence reached after an unresolved static result is explicitly labeled `static_then_shadow`, preserving the two-stage provenance.

The final experiment reports static-path fraction, shadow-path fraction, fallback fraction, and latency distributions by path (p50/p95/p99).

This directly supports the cost argument for the hybrid architecture.

## Presentation conclusion

The five blockers are now addressed at the implementation/protocol level. The remaining work is empirical execution, not methodological ambiguity: run the held-out benchmark, run the live shadow diagnosis, and run the independent frontier-agent study. Results must be generated from those executions rather than filled in by hand.
