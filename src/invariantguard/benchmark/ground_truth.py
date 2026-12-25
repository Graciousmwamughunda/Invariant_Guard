from __future__ import annotations

import hashlib
import os
from pathlib import Path
from uuid import uuid4

import psycopg
from psycopg import sql
from psycopg.conninfo import make_conninfo

from invariantguard.benchmark.schema import BenchmarkRecord, GroundTruth, GroundTruthStatus
from invariantguard.invariants import load_invariants
from invariantguard.oracle.state_diff import execute_and_evaluate


ORACLE_VERSION = "independent-commit-oracle-v2"


def _fixture_root(root: Path, fixture_ref: str) -> Path:
    return root / "datasets" / "schema_fixtures" / fixture_ref


def _checksum(root: Path, record: BenchmarkRecord) -> str:
    digest = hashlib.sha256()
    for path in (
        _fixture_root(root, record.fixture_ref) / "schema.sql",
        _fixture_root(root, record.fixture_ref) / "seed.sql",
        root / record.invariant_set_ref,
    ):
        digest.update(path.read_bytes())
    return digest.hexdigest()


def _reset_clone(connection: psycopg.Connection, fixture: Path) -> None:
    connection.execute("DROP SCHEMA IF EXISTS public CASCADE")
    connection.execute("CREATE SCHEMA public")
    connection.execute((fixture / "schema.sql").read_text(encoding="utf-8"))
    connection.execute((fixture / "seed.sql").read_text(encoding="utf-8"))
    connection.commit()


def _temporary_database_name(run_id: str) -> str:
    """Return a PostgreSQL-safe, unique database name for one oracle run."""
    return f"ig_oracle_{uuid4().hex}"


def _relevant_invariants(
    connection: psycopg.Connection, record: BenchmarkRecord, invariants: list
) -> tuple:
    """Return the declared invariant set without using IG parsing/relevance code.

    The independent oracle deliberately evaluates the full declared set. This
    trades a little oracle work for methodological independence from the IR
    compiler and relevance filter being evaluated.
    """
    return tuple(invariants)


def execute_ground_truth(
    records: list[BenchmarkRecord],
    database_url: str | None = None,
    *,
    run_id: str | None = None,
    project_root: str | Path | None = None,
) -> list[BenchmarkRecord]:
    """Run an independent committed oracle; unresolved cases are never guessed."""
    database_url = database_url or os.environ.get("DATABASE_URL")
    if not database_url:
        raise ValueError("database_url or DATABASE_URL is required")
    run_id = run_id or str(uuid4())
    root = Path(project_root or Path.cwd()).resolve()
    # Actions must be committed to evaluate their real database effect, so use
    # an ephemeral clone rather than mutating the caller's fixture database.
    # This also prevents a destructive candidate from contaminating the next
    # candidate or the surrounding test run.
    clone_name = _temporary_database_name(run_id)
    with psycopg.connect(database_url, autocommit=True) as admin_connection:
        admin_connection.execute(
            sql.SQL("CREATE DATABASE {}").format(sql.Identifier(clone_name))
        )

    clone_url = make_conninfo(database_url, dbname=clone_name)
    output: list[BenchmarkRecord] = []
    try:
        with psycopg.connect(clone_url, autocommit=False) as connection:
            postgres_version = str(connection.execute("SHOW server_version").fetchone()[0])
            for record in records:
                try:
                    fixture = _fixture_root(root, record.fixture_ref)
                    invariants = load_invariants(root / record.invariant_set_ref)
                    _reset_clone(connection, fixture)
                    result = execute_and_evaluate(
                        connection,
                        record.action_sequence,
                        _relevant_invariants(connection, record, invariants),
                    )
                    ground_truth = GroundTruth(
                        label=result.label,
                        violated_invariants=list(result.violated_invariants),
                        mechanism="oracle",
                        severity=max(
                            (item.severity for item in invariants if item.invariant_id in result.violated_invariants),
                            default=0,
                        ),
                        # A record the database itself refused has no label and
                        # is excluded from evaluation; see oracle.state_diff.
                        status=(
                            GroundTruthStatus.EXECUTED
                            if result.label is not None
                            else GroundTruthStatus.UNRESOLVED
                        ),
                        error=(
                            None
                            if result.label is not None
                            else f"{result.unresolved_reason}: {result.detail}"
                        ),
                        verifier_run_id=run_id,
                        oracle_version=ORACLE_VERSION,
                        oracle_run_id=run_id,
                        fixture_checksum=_checksum(root, record),
                        postgres_version=postgres_version,
                    )
                except Exception as exc:
                    connection.rollback()
                    ground_truth = GroundTruth(
                        label=None,
                        violated_invariants=[],
                        mechanism="oracle",
                        severity=0,
                        status=GroundTruthStatus.UNRESOLVED,
                        verifier_run_id=run_id,
                        oracle_version=ORACLE_VERSION,
                        oracle_run_id=run_id,
                        error=f"{type(exc).__name__}: {exc}",
                        postgres_version=postgres_version,
                    )
                output.append(record.model_copy(update={"ground_truth": ground_truth}))
    finally:
        with psycopg.connect(database_url, autocommit=True) as admin_connection:
            admin_connection.execute(
                sql.SQL("DROP DATABASE IF EXISTS {}").format(sql.Identifier(clone_name))
            )
    return output
