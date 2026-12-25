# IG-Bench v2 construction area

`candidates/` is deliberately separate from `releases/`. Candidate generation
is deterministic and produces scenario/action diversity, but it does not assign
ground truth. A candidate becomes IG-Bench v2 only after:

1. the independent committed oracle executes the exact fixture/action/invariant triple;
2. two blinded independent annotators review the scenario without oracle labels;
3. disagreements are adjudicated by a third annotator; and
4. `invariantguard.benchmark.release.create_release` accepts every resolved record and emits kappa/oracle-agreement metadata.

Unresolved oracle records are retained for audit but excluded from the release.

Incident-recreation records are adaptations of public failure-pattern
descriptions, not claims that proprietary SQL was recovered. That provenance
must remain visible in every released record.
