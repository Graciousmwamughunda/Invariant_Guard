"""Certificate records and interval decisions.

A :class:`Certificate` is a single proven inequality about a row count:
``direction == "upper"`` asserts ``A <= value``; ``direction == "lower"``
asserts ``A >= value`` *for every successful execution of the action in the
certified snapshot state*.  Every certificate carries its provenance so a
reviewer can re-derive it.

A certificate is usable only if ``certified`` is true.  ``certified`` is false
whenever any premise is missing, stale, unsupported or inconsistent; such a
certificate is kept for diagnostics but never authorises a verdict.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class Direction(str, Enum):
    UPPER = "upper"
    LOWER = "lower"


class FailReason(str, Enum):
    MISSING = "missing"
    STALE = "stale"
    INVALID = "invalid"
    UNSUPPORTED = "unsupported"
    INCONSISTENT = "inconsistent"
    UNMODELLED_TRIGGER = "unmodelled-trigger-rule-or-policy"
    UNSUPPORTED_SQL = "unsupported-sql-semantics"


@dataclass(frozen=True, slots=True)
class Certificate:
    value: int
    direction: Direction
    certified: bool
    method: str
    relation: str
    columns: tuple[str, ...] = ()
    snapshot_epoch: int | None = None
    provenance: tuple[str, ...] = ()
    validity: tuple[str, ...] = ()
    fail_reason: FailReason | None = None

    def __post_init__(self) -> None:
        if self.value < 0:
            raise ValueError("certificate values are row counts and cannot be negative")
        if self.certified and self.fail_reason is not None:
            raise ValueError("a certified certificate cannot carry a failure reason")

    def to_dict(self) -> dict[str, object]:
        return {
            "value": self.value,
            "direction": self.direction.value,
            "certified": self.certified,
            "method": self.method,
            "relation": self.relation,
            "columns": list(self.columns),
            "snapshot_epoch": self.snapshot_epoch,
            "provenance": list(self.provenance),
            "validity": list(self.validity),
            "fail_reason": self.fail_reason.value if self.fail_reason else None,
        }


@dataclass(frozen=True, slots=True)
class Interval:
    """``lo <= A <= hi`` with the methods that justify each side.

    ``methods`` is an audit trail, not a proof object; the proof is the
    composition rule documented in ``docs/extension_soundness_theorems.md``.
    ``null_hi`` is an upper bound on rows for which the predicate evaluates to
    SQL NULL (needed to negate a predicate soundly under three-valued logic).
    ``in_grammar`` is false when the node lies outside the grammar enabled by
    the active flags; such an interval always has ``hi == |T|`` (the original
    provider's fall-back) but its lower side remains a valid premise.
    """

    lo: int
    hi: int
    null_hi: int
    methods: tuple[str, ...] = ()
    lo_exact_source: bool = False
    in_grammar: bool = True

    def __post_init__(self) -> None:
        if self.lo < 0 or self.hi < 0 or self.null_hi < 0:
            raise ValueError("interval endpoints must be non-negative")
        if self.lo > self.hi:
            raise InconsistentCertificateError(
                f"lower bound {self.lo} exceeds upper bound {self.hi}: {self.methods}"
            )

    def with_method(self, method: str) -> "Interval":
        return Interval(
            self.lo, self.hi, self.null_hi, self.methods + (method,), self.lo_exact_source, self.in_grammar
        )


class InconsistentCertificateError(ValueError):
    """Raised when certificate premises contradict each other.

    Contradictory premises mean at least one certificate is wrong (stale data,
    a bug, or an unmodelled mechanism).  Callers must fail closed.
    """


class StaticDecision(str, Enum):
    CERTIFIED_SAFE = "certified-safe"
    CERTIFIED_VIOLATION = "certified-violation"
    UNDECIDABLE = "undecidable"


def interval_decision(
    lower: int, upper: int, threshold: int, *, upper_certified: bool, lower_certified: bool
) -> StaticDecision:
    """Decision rule of Extension D.

    * ``U <= threshold`` with a certified upper bound proves the action safe.
    * ``L > threshold`` with a certified lower bound proves that *if the action
      commits* it violates the threshold.
    * Otherwise the static path abstains and shadow verification decides.
    """
    if upper_certified and upper <= threshold:
        return StaticDecision.CERTIFIED_SAFE
    if lower_certified and lower > threshold:
        return StaticDecision.CERTIFIED_VIOLATION
    return StaticDecision.UNDECIDABLE


@dataclass(frozen=True, slots=True)
class CertificateBundle:
    """All certificates produced while bounding one action."""

    upper: Certificate
    lower: Certificate
    per_relation_upper: dict[str, int] = field(default_factory=dict)
    per_relation_lower: dict[str, int] = field(default_factory=dict)
    per_relation_modified_upper: dict[str, int] = field(default_factory=dict)
    notes: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, object]:
        return {
            "upper": self.upper.to_dict(),
            "lower": self.lower.to_dict(),
            "per_relation_upper": dict(self.per_relation_upper),
            "per_relation_lower": dict(self.per_relation_lower),
            "per_relation_modified_upper": dict(self.per_relation_modified_upper),
            "notes": list(self.notes),
        }
