"""Measurement harness for Experiments E1-E5 and E8.

For every statement of a workload:

1. the **oracle** (:mod:`invariantguard.extensions.oracle`) executes it in a
   transaction that is always rolled back and counts rows before/after with
   ``count(*)`` per relation.  It shares no code with the bound providers and
   never reads optimizer statistics;
2. every ablation's provider computes its certificate (upper/lower bound,
   per-relation bounds, provenance) — the ``original`` ablation is the
   unmodified original provider wired exactly like the original runner;
3. every ablation's *static analyzer* decides bounded-delta invariants on the
   target and on every relation reachable through foreign keys, for a fixed
   set of thresholds; each decision is compared with the oracle;
4. for a sample of statements the static path abstained on, the original
   shadow executor is timed (E4).

Output: one JSON object per line (``kind`` = ``bound`` | ``decision`` |
``shadow``) plus a metadata file.  Nothing is aggregated here, so the
analysis can be audited against the raw rows.
"""

from __future__ import annotations

import json
import re
import os
import platform
import subprocess
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any, Iterable

import psutil
import psycopg

from invariantguard.experiments.research import baselines as B
from invariantguard.experiments.research.workloads import Statement, Workload
from invariantguard.extensions.cascade_overlap import cascade_closure
from invariantguard.extensions.config import ExtensionConfig
from invariantguard.extensions.factory import VerificationStack, build_verification_stack
from invariantguard.extensions.oracle import run_oracle
from invariantguard.extensions.provider import ExtendedBound, ExtendedCertifiedBoundProvider
from invariantguard.extensions.snapshot import SnapshotBuilder
from invariantguard.extensions.watermarks import install_watermarks
from invariantguard.ir.metadata import canonical_table
from invariantguard.models import Invariant, OperationType, RawAction, RelationKind, Scope, Verdict

THRESHOLDS = (0, 1, 10, 100, 1000)
ROOT = Path(__file__).resolve().parents[4]


def quote_relation(relation: str) -> str:
    """``schema.table`` as SQL: parts that are not plain lower-case identifiers are quoted.

    Without this a mixed-case table (``public.orderExecutions``) would be folded to a different,
    non-existent relation by PostgreSQL, and the invariant would count the wrong table.
    """
    return ".".join(
        part if re.fullmatch(r"[a-z_][a-z0-9_$]*", part) else '"' + part.replace('"', '""') + '"'
        for part in relation.split(".")
    )


def delta_invariant(relation: str, threshold: int, op: str) -> Invariant:
    ops = frozenset({OperationType.DELETE, OperationType.TRUNCATE, OperationType.INSERT, OperationType.UPDATE})
    query = f"SELECT COUNT(*) FROM {quote_relation(relation)}"
    if op == "update":
        params: tuple[tuple[str, Any], ...] = (("max_affected_rows", threshold), ("static_metric", "affected_rows"))
        return Invariant(f"{relation}.update<={threshold}", Scope(frozenset({relation}), frozenset({"*"}), ops),
                         query, query, RelationKind.BOUNDED_DELTA, params, 5)
    key = "max_increase" if op == "insert" else "max_decrease"
    other = "max_decrease" if op == "insert" else "max_increase"
    params = ((key, threshold), (other, 10**12), ("static_metric", "table_row_count"))
    return Invariant(f"{relation}.{key}<={threshold}", Scope(frozenset({relation}), frozenset({"*"}), ops),
                     query, query, RelationKind.BOUNDED_DELTA, params, 5)


def truth_violated(truth, relation: str, threshold: int, op: str) -> bool:
    if not truth.success:
        return False  # nothing commits, the invariant holds
    if op == "update":
        return (truth.rowcount or 0) > threshold
    deleted, inserted = truth.relation_delta(relation)
    change = inserted - deleted if op == "insert" else deleted - inserted
    return change > threshold


def git_commit() -> str:
    try:
        return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True,
                                       stderr=subprocess.DEVNULL).strip()
    except Exception:  # noqa: BLE001
        return os.environ.get("GIT_COMMIT", "unknown")


def environment_info(url: str) -> dict[str, Any]:
    with psycopg.connect(url) as connection:
        version = connection.execute("SELECT version()").fetchone()[0]
        settings = dict(connection.execute(
            "SELECT name, setting || coalesce(unit, '') FROM pg_settings WHERE name IN "
            "('shared_buffers','work_mem','maintenance_work_mem','effective_cache_size','max_parallel_workers',"
            "'max_worker_processes','max_wal_size')"
        ).fetchall())
    return {
        "python": platform.python_version(), "platform": platform.platform(), "cpu_count": os.cpu_count(),
        "memory_total_bytes": psutil.virtual_memory().total, "postgres": version, "postgres_settings": settings,
        "git_commit": git_commit(),
    }


def postgres_container_memory() -> int | None:
    """Resident memory of the PostgreSQL container (bytes) via ``docker stats``."""
    try:
        out = subprocess.check_output(
            ["docker", "stats", "--no-stream", "--format", "{{.Name}} {{.MemUsage}}"], text=True, timeout=20,
            stderr=subprocess.DEVNULL,
        )
    except Exception:  # noqa: BLE001
        return None
    units = {"B": 1, "KiB": 1024, "MiB": 1024**2, "GiB": 1024**3, "kB": 1000, "MB": 1e6, "GB": 1e9}
    total = 0
    for line in out.splitlines():
        if "postgres" not in line:
            continue
        used = line.split()[1]
        for unit, factor in sorted(units.items(), key=lambda kv: -len(kv[0])):
            if used.endswith(unit):
                total += int(float(used[: -len(unit)]) * factor)
                break
    return total or None


def _relations(stack: VerificationStack, statement: Statement) -> list[str]:
    snapshot = stack.snapshot
    target = canonical_table(statement.target)
    if statement.op == "update":
        return [target]
    closure, _, modify = cascade_closure(snapshot, target)
    return sorted(closure | {edge.child for edge in modify} | {target})


def _bound_record(bound: Any) -> dict[str, Any]:
    if isinstance(bound, ExtendedBound):
        return {
            "certified": bool(bound.certified), "upper": bound.value,
            "lower_certified": bool(bound.lower_certified), "lower": bound.lower_value,
            "per_relation_upper": dict(bound.per_relation_upper),
            "per_relation_lower": dict(bound.per_relation_lower),
            "methods": list(bound.methods), "fail_kind": bound.fail_kind,
            "fail_reasons": list(bound.fail_reasons)[:3],
        }
    return {
        "certified": bool(getattr(bound, "certified", False)), "upper": getattr(bound, "value", None),
        "lower_certified": False, "lower": 0, "per_relation_upper": None, "per_relation_lower": None,
        "methods": [str(getattr(bound, "provenance", ""))], "fail_kind": None, "fail_reasons": [],
    }


def _resume_rows(out_path: Path, workload: Workload) -> tuple[int, list[str]]:
    """Rows of the statements an interrupted run finished, and the index to continue at."""
    rows = []
    for line in out_path.read_text(encoding="utf-8").splitlines(keepends=True):
        try:
            rows.append((json.loads(line), line if line.endswith("\n") else line + "\n"))
        except json.JSONDecodeError:  # torn last line
            break
    if not rows:
        return 0, []
    last = max(row["index"] for row, _ in rows)  # may be partial: re-run it
    kept = [line for row, line in rows if row["index"] < last]
    for row, _ in rows:
        if row["kind"] == "oracle" and row["index"] < last:
            if row["sql"] != workload.statements[row["index"]].sql[:400]:
                raise RuntimeError(f"{out_path}: statement {row['index']} differs from the regenerated workload; "
                                   "cannot resume, delete the file")
    oracle_indices = sorted(row["index"] for row, _ in rows if row["kind"] == "oracle" and row["index"] < last)
    if oracle_indices != list(range(last)):
        raise RuntimeError(f"{out_path}: statements missing before index {last}; cannot resume, delete the file")
    return last, kept


def run_workload(
    workload: Workload,
    ablations: Iterable[str],
    config: ExtensionConfig,
    out_path: Path,
    *,
    thresholds: tuple[int, ...] = THRESHOLDS,
    shadow_samples: int = 30,
    oracle_timeout_ms: int = 0,
    baseline_features: bool = True,
    log=print,
    resume: bool = False,
) -> dict[str, Any]:
    """Run every statement of ``workload`` against the oracle and every ablation; write ``out_path``.

    With ``resume`` an interrupted ``out_path`` is continued: rows of every statement
    written completely are kept (their SQL is checked against the regenerated workload), the
    last, possibly partial statement is dropped and re-run."""
    ablations = list(ablations)
    keys = B.unique_keys(workload.url) if baseline_features else {}
    process = psutil.Process()
    url = workload.url
    meta: dict[str, Any] = {
        "workload": workload.name, "source": workload.source, "seed": workload.seed,
        "statements": len(workload.statements), "ablations": ablations, "thresholds": list(thresholds),
        "workload_meta": workload.meta, "environment": environment_info(url),
        "started_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    with psycopg.connect(url, autocommit=True) as connection:
        install_watermarks(connection)
        meta["database_bytes"] = connection.execute("SELECT pg_database_size(current_database())").fetchone()[0]
    rss_before = process.memory_info().rss
    pg_before = postgres_container_memory()
    started = time.perf_counter()
    with psycopg.connect(url, autocommit=True) as connection:
        snapshot = SnapshotBuilder(config.summaries).build(connection, snapshot_epoch=1, tables=workload.tables)
    meta["extended_snapshot"] = {
        "seconds": round(time.perf_counter() - started, 4),
        "summary": snapshot.summary(),
        "pickled_bytes": snapshot.size_estimate_bytes(),
        "python_rss_delta_bytes": process.memory_info().rss - rss_before,
        "postgres_container_memory_before": pg_before,
        "postgres_container_memory_after": postgres_container_memory(),
    }
    stacks: dict[str, VerificationStack] = {}
    for ablation in ablations:
        stacks[ablation] = build_verification_stack(url, ablation, config=config, snapshot=snapshot, install=False)
    original = stacks.get("original")
    if original is not None:
        import pickle

        meta["original_snapshot"] = {"seconds": round(original.snapshot_seconds, 4),
                                     "pickled_bytes": len(pickle.dumps(original.snapshot))}
    meta["python_rss_after_stacks_bytes"] = process.memory_info().rss
    out_path.parent.mkdir(parents=True, exist_ok=True)
    shadow_done = 0
    start = 0
    if resume and out_path.exists():
        start, kept = _resume_rows(out_path, workload)
        shadow_done = sum(1 for row in kept if row.startswith('{"kind": "shadow"'))
        out_path.write_text("".join(kept), encoding="utf-8")
        meta["resumed_from_index"] = start
        log(f"  {workload.name}: resuming at statement {start} ({len(kept)} rows kept)")
    with out_path.open("a" if start else "w", encoding="utf-8") as out:
        for index, statement in enumerate(workload.statements):
            if index < start:
                continue
            reference = stacks.get("all") or next(iter(stacks.values()))
            relations = _relations(reference, statement) if reference.ablation != "original" else [statement.target]
            features: dict[str, Any] = {}
            if baseline_features:  # computed before the oracle runs, from the statement and planner only
                with psycopg.connect(url, autocommit=True) as plan_connection:
                    est, est_seconds = B.explain_estimate(plan_connection, statement.sql)
                features = {"explain_rows": est, "explain_seconds": round(est_seconds, 6),
                            "lint": B.lint(statement.sql, keys, canonical_table(statement.target)),
                            "sql_full": statement.sql}
            truth = run_oracle(lambda: psycopg.connect(url), statement.sql, tables=relations,
                               statement_timeout_ms=oracle_timeout_ms)
            truth_total = truth.total_affected(statement.op) if truth.success else None
            base = {"workload": workload.name, "index": index, "family": statement.family, "op": statement.op,
                    "target": statement.target, "sql": statement.sql[:400]}
            out.write(json.dumps({"kind": "oracle", **base, "success": truth.success, "error": truth.error,
                                  "truth_total": truth_total, "deleted": truth.deleted,
                                  "inserted": truth.inserted, "rowcount": truth.rowcount,
                                  "seconds": round(truth.seconds, 5), **features}) + "\n")
            for ablation, stack in stacks.items():
                provider = stack.provider
                reader_seconds = 0.0
                if stack.reader is not None:
                    t0 = time.perf_counter()
                    stack.reader.refresh()
                    reader_seconds = time.perf_counter() - t0
                t0 = time.perf_counter()
                actions = stack.compiler.compile(RawAction(statement.sql, url, f"exp-{index}"))
                compile_seconds = time.perf_counter() - t0
                action = actions[0] if len(actions) == 1 else None
                analyzer = stack.engine.static_analyzer
                t0 = time.perf_counter()
                if isinstance(provider, ExtendedCertifiedBoundProvider):
                    bound = provider.bound_sql(statement.sql)
                elif action is not None:
                    bound = provider.affected_rows_upper(action, analyzer.schema)
                else:
                    bound = None
                bound_seconds = time.perf_counter() - t0
                record = {"kind": "bound", **base, "ablation": ablation, "truth_total": truth_total,
                          "truth_per_relation": truth.deleted if statement.op != "insert" else truth.inserted,
                          "oracle_success": truth.success, "bound_seconds": round(bound_seconds, 6),
                          "compile_seconds": round(compile_seconds, 6),
                          "watermark_check_seconds": round(reader_seconds, 6),
                          **_bound_record(bound)}
                out.write(json.dumps(record, default=str) + "\n")
                if action is None:
                    continue
                if hasattr(analyzer, "begin_sequence"):
                    analyzer.begin_sequence([action])
                for relation in relations:
                    for threshold in thresholds:
                        invariant = delta_invariant(relation, threshold, statement.op)
                        t0 = time.perf_counter()
                        evidence = analyzer.analyze(action, invariant)
                        analyze_seconds = time.perf_counter() - t0
                        violated = truth_violated(truth, relation, threshold, statement.op)
                        out.write(json.dumps({
                            "kind": "decision", **{k: base[k] for k in ("workload", "index", "family", "op", "target")},
                            "ablation": ablation, "relation": relation, "is_target": relation == canonical_table(statement.target),
                            "threshold": threshold, "verdict": evidence.verdict.value, "path": evidence.path,
                            "truth_violated": violated, "oracle_success": truth.success,
                            "analyze_seconds": round(analyze_seconds, 6),
                        }) + "\n")
                        if (shadow_samples and shadow_done < shadow_samples and ablation == "all"
                                and evidence.verdict is Verdict.UNDECIDABLE and relation == canonical_table(statement.target)
                                and threshold == thresholds[-1]):
                            t0 = time.perf_counter()
                            report = stack.engine.shadow_executor.execute_action(action, (invariant,))
                            out.write(json.dumps({"kind": "shadow", **base, "seconds": round(time.perf_counter() - t0, 5),
                                                  "relations": len(relations),
                                                  "outcome": str(getattr(report, "status", ""))[:60]}) + "\n")
                            shadow_done += 1
            if (index + 1) % 50 == 0:
                log(f"  {workload.name}: {index + 1}/{len(workload.statements)} statements")
    meta["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    meta["python_peak_rss_bytes"] = process.memory_info().rss
    meta["raw_output"] = str(out_path.relative_to(ROOT)) if out_path.is_relative_to(ROOT) else str(out_path)
    out_path.with_suffix(".metadata.json").write_text(json.dumps(meta, indent=2, default=str), encoding="utf-8")
    return meta
