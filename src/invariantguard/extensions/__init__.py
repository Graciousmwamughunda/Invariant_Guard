"""Research extensions to InvariantGuard's certified bounds.

Modules (see ``docs/extension_soundness_theorems.md`` for proofs):

* ``predicates``            – AST normalisation of WHERE clauses
* ``snapshot``              – exact relational summaries (certificate premises)
* ``watermarks``            – transactional per-table write watermarks
* ``interval_certificates`` – Extension D: ``L <= A <= U`` and atom rules
* ``joint_predicate``       – Extension A (R6): joint conjunction certificates
* ``disjunction_overlap``   – Extension B (R7): Hunter–Worsley overlap subtraction
* ``cascade_overlap``       – Extension C (R8): cascade fixpoint + residual certificates
* ``provider``              – ``ExtendedCertifiedBoundProvider``
* ``analyzer``              – pipeline integration (analyzer + engine)
* ``oracle``                – independent exact oracle
* ``factory``               – ablation-aware construction of verification stacks
"""

from invariantguard.extensions.config import ABLATIONS, ExtensionConfig, ExtensionFlags, SummaryConfig

__all__ = ["ABLATIONS", "ExtensionConfig", "ExtensionFlags", "SummaryConfig"]
