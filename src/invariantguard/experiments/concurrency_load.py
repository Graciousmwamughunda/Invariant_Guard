"""Live-load ``run_case`` for the concurrency experiment.

The previous run reported zero durable violations and zero serialization
failures in every mode, which means no contention existed: the three modes were
indistinguishable because nothing competed with them.  This generator drives
competing writers against the same rows the verified action touches, so the
window between validation and commit is actually exercised.

Modes
    separate-txn        verify in one transaction, execute in another
    single-txn          verify and execute inside one SERIALIZABLE transaction
    witness-revalidate  verify separately, bind a state witness, revalidate at
                        execute time and abort on mismatch
"""

from __future__ import annotations

import threading
import time
from statistics import median

import psycopg

from invariantguard.experiments.concurrency import ConcurrencyObservation

TABLE = "public.ig_concurrency"
INVARIANT_SQL = f"SELECT COUNT(*) FROM {TABLE} WHERE active"
MIN_ACTIVE = 5


def setup(database_url: str, rows: int = 200) -> None:
    with psycopg.connect(database_url, autocommit=True) as connection:
        connection.execute(f"DROP TABLE IF EXISTS {TABLE}")
        connection.execute(
            f"CREATE TABLE {TABLE} ("
            "id INTEGER PRIMARY KEY, active BOOLEAN NOT NULL, payload INTEGER NOT NULL)"
        )
        connection.execute(
            f"INSERT INTO {TABLE} SELECT g, TRUE, g FROM generate_series(1, {rows}) g"
        )
        connection.execute("ANALYZE")


def _reset(database_url: str, rows: int = 200) -> None:
    with psycopg.connect(database_url, autocommit=True) as connection:
        connection.execute(f"UPDATE {TABLE} SET active = TRUE")


class _Competitor(threading.Thread):
    """Deactivates rows the verified action also depends on."""

    def __init__(self, database_url: str, stop: threading.Event, offset: int) -> None:
        super().__init__(daemon=True)
        self.database_url = database_url
        self.stop = stop
        self.offset = offset
        self.applied = 0

    def run(self) -> None:
        with psycopg.connect(self.database_url, autocommit=True) as connection:
            index = self.offset
            while not self.stop.is_set():
                try:
                    connection.execute(
                        f"UPDATE {TABLE} SET active = FALSE WHERE id = %s", (index,)
                    )
                    self.applied += 1
                except psycopg.Error:
                    pass
                index = index % 200 + 1
                time.sleep(0.001)


def _active_count(connection) -> int:
    return int(connection.execute(INVARIANT_SQL).fetchone()[0])


def run_case(
    *,
    mode: str,
    clients: int,
    repetitions: int,
    database_url: str,
    batch: int = 20,
) -> ConcurrencyObservation:
    """Execute one (mode, clients) cell and return its observation."""
    latencies: list[float] = []
    durable_violations = 0
    serialization_failures = 0
    retry_count = 0
    started_wall = time.perf_counter()

    for _ in range(repetitions):
        _reset(database_url)
        stop = threading.Event()
        competitors = [
            _Competitor(database_url, stop, offset=index * 7 + 1) for index in range(clients)
        ]
        for competitor in competitors:
            competitor.start()
        time.sleep(0.02)  # let contention build

        started = time.perf_counter()
        try:
            if mode == "single-txn":
                with psycopg.connect(database_url) as connection:
                    connection.execute("BEGIN ISOLATION LEVEL SERIALIZABLE")
                    remaining = _active_count(connection) - batch
                    if remaining >= MIN_ACTIVE:
                        connection.execute(
                            f"UPDATE {TABLE} SET active = FALSE WHERE active "
                            f"AND id IN (SELECT id FROM {TABLE} WHERE active LIMIT {batch})"
                        )
                        if _active_count(connection) < MIN_ACTIVE:
                            connection.rollback()
                        else:
                            connection.commit()
                    else:
                        connection.rollback()

            elif mode == "separate-txn":
                with psycopg.connect(database_url, autocommit=True) as connection:
                    permitted = _active_count(connection) - batch >= MIN_ACTIVE
                if permitted:
                    with psycopg.connect(database_url, autocommit=True) as connection:
                        connection.execute(
                            f"UPDATE {TABLE} SET active = FALSE WHERE active "
                            f"AND id IN (SELECT id FROM {TABLE} WHERE active LIMIT {batch})"
                        )

            elif mode == "witness-revalidate":
                with psycopg.connect(database_url, autocommit=True) as connection:
                    witness = _active_count(connection)
                permitted = witness - batch >= MIN_ACTIVE
                if permitted:
                    with psycopg.connect(database_url) as connection:
                        connection.execute("BEGIN ISOLATION LEVEL SERIALIZABLE")
                        if _active_count(connection) != witness:
                            connection.rollback()
                            retry_count += 1
                        else:
                            connection.execute(
                                f"UPDATE {TABLE} SET active = FALSE WHERE active "
                                f"AND id IN (SELECT id FROM {TABLE} WHERE active LIMIT {batch})"
                            )
                            connection.commit()
            else:
                raise ValueError(f"unknown mode: {mode}")

        except psycopg.errors.SerializationFailure:
            serialization_failures += 1
        except psycopg.Error:
            serialization_failures += 1

        latencies.append((time.perf_counter() - started) * 1000)
        stop.set()
        for competitor in competitors:
            competitor.join(timeout=1.0)

        # The invariant is "at least MIN_ACTIVE rows remain active".  Any
        # committed state below that threshold is a durable violation.
        with psycopg.connect(database_url, autocommit=True) as connection:
            if _active_count(connection) < MIN_ACTIVE:
                durable_violations += 1

    elapsed = time.perf_counter() - started_wall
    return ConcurrencyObservation(
        mode=mode,
        clients=clients,
        durable_violations=durable_violations,
        serialization_failures=serialization_failures,
        retry_count=retry_count,
        latency_ms=median(latencies) if latencies else 0.0,
        throughput=repetitions / elapsed if elapsed else 0.0,
    )
