"""Independent, deliberately simple benchmark oracle."""

from invariantguard.oracle.predicate_eval import evaluate_relation, query_scalar
from invariantguard.oracle.state_diff import OracleEvaluation, execute_and_evaluate

__all__ = ["OracleEvaluation", "evaluate_relation", "execute_and_evaluate", "query_scalar"]
