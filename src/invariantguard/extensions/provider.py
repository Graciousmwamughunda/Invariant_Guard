"""``ExtendedCertifiedBoundProvider``: the research extensions behind the
existing ``BoundProvider`` protocol.

It returns :class:`ExtendedBound`, a subclass of the original ``Bound``, so the
unchanged ``StaticAnalyzer`` and ``VerificationEngine`` consume it exactly like
the original provider's result (``value`` is the certified upper bound on the
total number of affected rows, ``certified`` gates static verdicts).  The extra
fields carry per-relation bounds, the certified lower bound and provenance for
``ExtendedStaticAnalyzer`` and the experiment harness.

Fail-closed rules implemented here:

* a missing/stale watermark, an unmodelled trigger, rewrite rule, RLS policy,
  inheritance/partitioning, a deferrable cascade, an unsupported statement or
  an internally inconsistent certificate makes ``certified`` false;
* ``provenance`` of every extended bound starts with ``ext:``, so the engine's
  exact-source violation shortcut (which keys on ``exact-*`` provenance) never
  fires on an extended bound — lower-bound decisions go through
  ``ExtendedStaticAnalyzer`` only.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Callable

from pglast import ast, enums, parse_sql
from pglast.error import Error as PglastError

from invariantguard.extensions.cascade_overlap import CascadeResult, fixpoint_bounds, path_sum_bounds
from invariantguard.extensions.certificates import (
    Certificate,
    CertificateBundle,
    Direction,
    FailReason,
    InconsistentCertificateError,
    Interval,
)
from invariantguard.extensions.config import ExtensionConfig
from invariantguard.extensions.interval_certificates import BoundContext, PredicateBounder
from invariantguard.extensions.predicates import statement_shape
from invariantguard.extensions.snapshot import ExtendedSnapshot
from invariantguard.ir.metadata import SchemaSnapshot, canonical_table
from invariantguard.models import ActionIR
from invariantguard.verifier.static_analyzer.statistics import Bound

log = logging.getLogger("invariantguard.extensions.provider")


@dataclass(frozen=True, slots=True)
class ExtendedBound(Bound):
    lower_certified: bool = False
    op: str = ""
    target: str | None = None
    per_relation_upper: tuple[tuple[str, int], ...] = ()
    per_relation_lower: tuple[tuple[str, int], ...] = ()
    modified_upper: tuple[tuple[str, int], ...] = ()
    methods: tuple[str, ...] = ()
    fail_reasons: tuple[str, ...] = ()
    fail_kind: str | None = None
    flags: tuple[tuple[str, bool], ...] = ()
    direct_upper: int | None = None
    direct_lower: int = 0

    def relation_upper(self, table: str) -> int | None:
        return dict(self.per_relation_upper).get(canonical_table(table))

    def relation_lower(self, table: str) -> int:
        return dict(self.per_relation_lower).get(canonical_table(table), 0)

    def bundle(self) -> CertificateBundle:
        relation = self.target or "?"
        upper = Certificate(
            self.value, Direction.UPPER, self.certified, self.provenance, relation,
            snapshot_epoch=self.snapshot_epoch, provenance=self.methods,
            validity=("watermarks of every relation in the cascade closure unchanged",
                      "no unmodelled trigger/rule/RLS/inheritance"),
            fail_reason=None if self.certified else FailReason(self.fail_kind or "invalid"),
        )
        lower = Certificate(
            self.lower_value, Direction.LOWER, self.lower_certified, self.provenance, relation,
            snapshot_epoch=self.snapshot_epoch, provenance=self.methods,
            validity=("as upper", "conditional on the statement completing successfully"),
            fail_reason=None if self.lower_certified else FailReason.UNSUPPORTED,
        )
        return CertificateBundle(
            upper, lower, dict(self.per_relation_upper), dict(self.per_relation_lower),
            dict(self.modified_upper), self.fail_reasons,
        )


def _insert_info(sql: str) -> tuple[int | None, bool, str | None]:
    """(row count if VALUES/DEFAULT VALUES, has ON CONFLICT, target)."""
    try:
        stmt = parse_sql(sql)[0].stmt
    except (PglastError, IndexError):
        return None, False, None
    if not isinstance(stmt, ast.InsertStmt):
        return None, False, None
    parts = [p for p in (stmt.relation.schemaname, stmt.relation.relname) if p]
    target = canonical_table(".".join(parts))
    on_conflict = stmt.onConflictClause is not None
    if stmt.selectStmt is None:
        return 1, on_conflict, target  # DEFAULT VALUES
    select = stmt.selectStmt
    if isinstance(select, ast.SelectStmt) and select.valuesLists is not None and stmt.withClause is None:
        return len(select.valuesLists), on_conflict, target
    return None, on_conflict, target


def _truncate_info(sql: str) -> tuple[list[str], bool] | None:
    try:
        stmt = parse_sql(sql)[0].stmt
    except (PglastError, IndexError):
        return None
    if not isinstance(stmt, ast.TruncateStmt):
        return None
    tables = [
        canonical_table(".".join(p for p in (r.schemaname, r.relname) if p)) for r in stmt.relations
    ]
    return tables, stmt.behavior is enums.DropBehavior.DROP_CASCADE


class ExtendedCertifiedBoundProvider:
    def __init__(
        self,
        snapshot: ExtendedSnapshot,
        *,
        watermark_reader: Callable[[str], int | None] | None,
        config: ExtensionConfig | None = None,
    ) -> None:
        self.snapshot = snapshot
        self.watermark_reader = watermark_reader
        self.config = config or ExtensionConfig()
        self.flags = self.config.flags
        self._validity_cache: dict[str, bool] | None = None
        self.inconsistencies = 0
        self.stale_detections = 0

    # ---------------------------------------------------------------- validity
    def is_valid(self, table: str) -> bool:
        canonical = canonical_table(table)
        if self._validity_cache is not None and canonical in self._validity_cache:
            return self._validity_cache[canonical]
        expected = self.snapshot.watermarks.get(canonical)
        result = False
        if expected is not None and self.watermark_reader is not None:
            try:
                current = self.watermark_reader(canonical)
            except Exception:  # noqa: BLE001 - any reader failure fails closed
                current = None
            result = current is not None and current == expected
            if current is not None and current != expected:
                self.stale_detections += 1
        if self._validity_cache is not None:
            self._validity_cache[canonical] = result
        return result

    # ---------------------------------------------------------------- protocol
    def affected_rows_upper(self, action: ActionIR, schema: SchemaSnapshot | None = None) -> ExtendedBound:
        return self.bound_sql(action.normalized_sql)

    def bound_sql(self, sql: str) -> ExtendedBound:
        self._validity_cache = {}
        try:
            return self._bound(sql)
        except InconsistentCertificateError as exc:
            self.inconsistencies += 1
            log.error("inconsistent certificate premises; failing closed", extra={"sql": sql, "error": str(exc)})
            return self._fail(sql, FailReason.INCONSISTENT, str(exc))
        finally:
            self._validity_cache = None

    # ---------------------------------------------------------------- helpers
    def _flags(self) -> tuple[tuple[str, bool], ...]:
        return tuple(sorted(self.flags.to_dict().items()))

    def _fail(self, sql: str, kind: FailReason, reason: str, target: str | None = None, op: str = "") -> ExtendedBound:
        rows = self.snapshot.rows(target) if target else None
        return ExtendedBound(
            rows or 0, False, f"ext:fail:{kind.value}", self.snapshot.snapshot_epoch, 0,
            op=op, target=target, fail_reasons=(reason,), fail_kind=kind.value, flags=self._flags(),
        )

    def _table_premises(self, table: str) -> tuple[FailReason, str] | None:
        if self.snapshot.rows(table) is None:
            return FailReason.MISSING, f"{table}: no certificate"
        if table in self.snapshot.unmodelled:
            return FailReason.UNMODELLED_TRIGGER, f"{table}: {', '.join(self.snapshot.unmodelled[table])}"
        if not self.is_valid(table):
            return FailReason.STALE, f"{table}: stale or missing watermark"
        return None

    # ---------------------------------------------------------------- main
    def _bound(self, sql: str) -> ExtendedBound:
        shape = statement_shape(sql)
        epoch = self.snapshot.snapshot_epoch
        if shape.kind == "insert":
            return self._insert(sql)
        if shape.kind == "truncate":
            return self._truncate(sql)
        if shape.kind not in ("delete", "update") or shape.target is None:
            return self._fail(sql, FailReason.UNSUPPORTED_SQL, shape.parse_error or "unsupported statement")
        target = shape.target
        premise = self._table_premises(target)
        rows = self.snapshot.rows(target) or 0
        ctx = BoundContext(
            self.snapshot, target, self.flags, rows, self.config.summaries.max_disjuncts_for_overlap
        )
        interval: Interval = PredicateBounder(ctx).interval(shape.predicate)
        direct_upper = interval.hi
        direct_lower = interval.lo
        methods = list(interval.methods)
        reasons: list[str] = []
        fail_kind: str | None = None
        certified = premise is None
        if premise is not None:
            fail_kind, reason = premise[0].value, premise[1]
            reasons.append(reason)
        per_upper = {target: direct_upper}
        per_lower = {target: direct_lower}
        modified: dict[str, int] = {}
        if shape.kind == "delete":
            cascade: CascadeResult
            if self.flags.r8_cascade:
                cascade = fixpoint_bounds(
                    self.snapshot, target, direct_upper, direct_lower,
                    is_valid=self.is_valid,
                    widening_iterations=self.config.summaries.widening_iterations,
                    compute_lower=self.flags.interval,
                )
            else:
                cascade = path_sum_bounds(
                    self.snapshot, target, direct_upper,
                    is_valid=self.is_valid,
                    depth_cap=self.config.cascade_depth_cap,
                    max_paths=self.config.max_cascade_paths,
                )
            if len(cascade.per_relation_upper) > 1:
                methods.extend(cascade.methods)
            per_upper = cascade.per_relation_upper
            per_lower = cascade.per_relation_lower if self.flags.r8_cascade else {
                r: (direct_lower if r == target else 0) for r in per_upper
            }
            modified = cascade.modified_upper
            if not cascade.certified:
                certified = False
                fail_kind = fail_kind or (
                    FailReason.UNMODELLED_TRIGGER.value
                    if any("trigger" in r or "rule" in r or "security" in r or "inherit" in r for r in cascade.reasons)
                    else FailReason.STALE.value
                    if any("watermark" in r for r in cascade.reasons)
                    else FailReason.UNSUPPORTED.value
                )
                reasons.extend(cascade.reasons)
        total_upper = sum(per_upper.values())
        total_lower = sum(per_lower.values()) if self.flags.interval else 0
        provenance = "ext:" + shape.kind + ":" + (methods[0] if methods else "none")
        return ExtendedBound(
            total_upper, certified, provenance, epoch, min(total_lower, total_upper),
            lower_certified=certified and self.flags.interval,
            op=shape.kind, target=target,
            per_relation_upper=tuple(sorted(per_upper.items())),
            per_relation_lower=tuple(sorted((per_lower if self.flags.interval else {}).items())),
            modified_upper=tuple(sorted(modified.items())),
            methods=tuple(methods), fail_reasons=tuple(reasons), fail_kind=fail_kind,
            flags=self._flags(), direct_upper=direct_upper,
            direct_lower=direct_lower if self.flags.interval else 0,
        )

    def _insert(self, sql: str) -> ExtendedBound:
        count, on_conflict, target = _insert_info(sql)
        if target is None:
            return self._fail(sql, FailReason.UNSUPPORTED_SQL, "unparseable INSERT")
        if count is None:
            # The original provider returned |target| for INSERT ... SELECT,
            # which is not a bound on inserted rows.  Fail closed instead.
            return self._fail(sql, FailReason.UNSUPPORTED, "INSERT ... SELECT has no certified row bound", target, "insert")
        certified = target not in self.snapshot.unmodelled and self.snapshot.rows(target) is not None
        reasons = () if certified else (f"{target}: unmodelled mechanism or missing certificate",)
        lower = count if (self.flags.interval and not on_conflict) else 0
        return ExtendedBound(
            count, certified, "ext:insert:values-cardinality", self.snapshot.snapshot_epoch, lower,
            lower_certified=certified and self.flags.interval and not on_conflict,
            op="insert", target=target,
            per_relation_upper=((target, count),), per_relation_lower=((target, lower),),
            methods=("values-cardinality",) + (("on-conflict:lower=0",) if on_conflict else ()),
            fail_reasons=reasons, fail_kind=None if certified else FailReason.UNMODELLED_TRIGGER.value,
            flags=self._flags(), direct_upper=count, direct_lower=lower,
        )

    def _truncate(self, sql: str) -> ExtendedBound:
        info = _truncate_info(sql)
        if info is None:
            return self._fail(sql, FailReason.UNSUPPORTED_SQL, "unparseable TRUNCATE")
        tables, cascade = info
        closure = set(tables)
        if cascade:
            frontier = list(tables)
            while frontier:
                parent = frontier.pop()
                for edge in self.snapshot.outgoing(parent):
                    if edge.child not in closure:
                        closure.add(edge.child)
                        frontier.append(edge.child)
        reasons = [p[1] for t in sorted(closure) if (p := self._table_premises(t)) is not None]
        per = {t: self.snapshot.rows(t) or 0 for t in closure}
        total = sum(per.values())
        certified = not reasons
        lower = total if self.flags.interval else 0
        return ExtendedBound(
            total, certified, "ext:truncate:exact-table-row-count", self.snapshot.snapshot_epoch, lower,
            lower_certified=certified and self.flags.interval, op="truncate", target=sorted(tables)[0],
            per_relation_upper=tuple(sorted(per.items())),
            per_relation_lower=tuple(sorted(per.items())) if self.flags.interval else (),
            methods=("exact-table-row-count",) + (("truncate-cascade-closure",) if cascade else ()),
            fail_reasons=tuple(reasons), fail_kind=None if certified else FailReason.STALE.value,
            flags=self._flags(), direct_upper=total, direct_lower=lower,
        )


def provider_summary(bound: ExtendedBound) -> dict[str, Any]:
    return {
        "upper": bound.value,
        "lower": bound.lower_value,
        "certified": bound.certified,
        "lower_certified": bound.lower_certified,
        "provenance": bound.provenance,
        "methods": list(bound.methods),
        "per_relation_upper": dict(bound.per_relation_upper),
        "per_relation_lower": dict(bound.per_relation_lower),
        "modified_upper": dict(bound.modified_upper),
        "fail_reasons": list(bound.fail_reasons),
        "fail_kind": bound.fail_kind,
    }
