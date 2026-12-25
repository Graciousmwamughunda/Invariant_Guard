# InvariantGuard architecture

The runtime follows the handoff sequence exactly:

```text
RawAction
  -> grammar-faithful IR compiler
  -> invariant relevance filter
  -> static bound analyzer (SATISFIED or UNDECIDABLE only)
  -> serializable shadow execution for unresolved invariants (always rollback)
  -> pure verdict aggregation
  -> severity-weighted risk score
  -> SAFE / ESCALATE / BLOCK
  -> append-only best-effort audit record
```

The verification boundary is `VerifiedConnectionProxy`. A SAFE decision is
the only branch that reaches its real connection and commits. BLOCK and
ESCALATE raise before the connection is touched. Deployment must remove every
direct write-capable route around that proxy.

The static and shadow implementations are separate modules so ablations A and
B swap configured components without a fork. Relevance filtering is injected
into the engine so ablation C is also configuration-only. Risk scoring is
outside verification so ablation D cannot change safety facts. The keyword
baseline uses the same benchmark records for ablation E.

See `implementation_notes.md` for the explicit `pg_stats` soundness tension.


## Research extension (branch `research-extension`)

The extension adds no new verification architecture.  It plugs into the
existing seams:

```text
RawAction
  -> IR compiler                                   (unchanged)
  -> relevance filter         [extended stack: unbounded cascade closure, gap G11]
  -> ExtendedStaticAnalyzer   (subclass of StaticAnalyzer)
       -> ExtendedCertifiedBoundProvider (implements the BoundProvider protocol,
          returns ExtendedBound, a subclass of Bound)
            predicates.py            pglast AST -> predicate tree (opaque if unsupported)
            interval_certificates.py atoms + NOT                (Extension D)
            joint_predicate.py       conjunctions               (R6)
            disjunction_overlap.py   disjunctions               (R7)
            cascade_overlap.py       FK cascades                (R8)
            snapshot.py              exact summaries, built in one REPEATABLE READ txn
            watermarks.py            per-table statement-trigger watermarks
       SATISFIED  (U <= K)  | VIOLATED (L > K, path "static-interval") | UNDECIDABLE
  -> shadow execution for UNDECIDABLE              (unchanged ShadowExecutor)
  -> aggregation / risk / decision / audit         (unchanged)
  -> VerifiedConnectionProxy                       (unchanged; decide, then execute)
     or WatermarkLockedExecutor for the static path (lock watermarks, validate,
        execute and commit in one transaction)
```

Selection is explicit and opt-in: `build_verification_stack(url, ablation)`
(`extensions/factory.py`) builds the original stack (`ablation="original"`,
wired exactly like the original runner) or the extended one with the flags of
any ablation in `extensions/config.py::ABLATIONS`.  The original Experiment 1
runner takes `bound_provider=` / `IG_BOUND_PROVIDER` (default `original`).

Certificates carry: the value(s), direction (upper/lower), certification
status, provenance (`ext:` + rule names), snapshot epoch, relation and
columns, generation method and validity conditions (watermarks of the
relations they depend on).  See `extensions/certificates.py`.

Fail-closed conditions (bound uncertified ⇒ shadow): missing or stale
watermark, unmodelled trigger / rewrite rule / RLS policy / inheritance /
partitioning, deferrable cascade, `SET NULL (column list)` or a SET edge that
could alter cascade membership, unsupported SQL (`INSERT … SELECT`, `MERGE`,
sub-queries, CTEs, functions), and internally inconsistent premises
(`InconsistentCertificateError`).  PostgreSQL optimizer statistics are never
read by the provider.

The exact oracle used by the experiments (`extensions/oracle.py`) executes the
statement in a transaction that is always rolled back and counts rows with
`count(*)`; it shares no code with the bound computation.
