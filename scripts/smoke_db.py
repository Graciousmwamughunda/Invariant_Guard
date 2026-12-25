from __future__ import annotations

import os

import psycopg


def main() -> None:
    database_url = os.environ.get(
        "DATABASE_URL",
        "postgresql://invariantguard:invariantguard_dev_only@127.0.0.1:55432/invariantguard",
    )
    with psycopg.connect(database_url) as connection:
        fixture = connection.execute(
            "SELECT COUNT(*) AS customers, MIN(credit_cents) AS min_credit FROM customers"
        ).fetchone()
        assert fixture == (5, 0), f"unexpected fixture contents: {fixture!r}"
        server_version = connection.execute("SHOW server_version").fetchone()[0]
    print(f"M0 smoke test passed (PostgreSQL {server_version}; fixture={fixture!r})")


if __name__ == "__main__":
    main()

