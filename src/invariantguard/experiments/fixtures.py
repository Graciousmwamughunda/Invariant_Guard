"""Per-fixture database provisioning for experiment execution.

Experiments evaluate records drawn from several schema fixtures.  Each record's
``fixture_ref`` names the schema its action sequence and invariants are written
against.  Verification is only meaningful when the live database actually holds
that fixture, so every fixture gets its own database and every record is
evaluated against the database matching its ``fixture_ref``.
"""

from __future__ import annotations

import re
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator
from urllib.parse import urlsplit, urlunsplit

import psycopg


_SAFE_NAME = re.compile(r"[^a-z0-9_]+")


class FixtureError(RuntimeError):
    """Raised when a fixture cannot be located or provisioned."""


def fixture_database_name(fixture_ref: str, *, prefix: str = "ig_fx") -> str:
    """Map ``northwind_derived/v1`` to a legal, deterministic database name."""
    slug = _SAFE_NAME.sub("_", fixture_ref.lower()).strip("_")
    name = f"{prefix}_{slug}"
    if len(name) > 63:  # PostgreSQL identifier limit
        name = name[:63].rstrip("_")
    return name


def with_database(database_url: str, database: str) -> str:
    parts = urlsplit(database_url)
    return urlunsplit((parts.scheme, parts.netloc, f"/{database}", parts.query, parts.fragment))


@dataclass(frozen=True, slots=True)
class FixtureSpec:
    fixture_ref: str
    schema_sql: Path
    seed_sql: Path | None
    database: str


class FixtureProvisioner:
    """Create one database per fixture and load its schema and seed data.

    ``scale`` selects ``seed.sql`` (default), ``seed_small.sql``,
    ``seed_medium.sql`` or ``seed_large.sql`` when present.
    """

    def __init__(
        self,
        admin_url: str,
        fixtures_root: str | Path = "datasets/schema_fixtures",
        *,
        scale: str | None = None,
        prefix: str = "ig_fx",
    ) -> None:
        self.admin_url = admin_url
        self.fixtures_root = Path(fixtures_root)
        self.scale = scale
        self.prefix = prefix

    def resolve(self, fixture_ref: str) -> FixtureSpec:
        directory = self.fixtures_root / fixture_ref
        if not directory.is_dir():
            raise FixtureError(f"fixture directory not found: {directory}")
        schema_sql = directory / "schema.sql"
        if not schema_sql.is_file():
            raise FixtureError(f"fixture is missing schema.sql: {directory}")
        seed_sql: Path | None = None
        candidates = []
        if self.scale:
            candidates.append(directory / f"seed_{self.scale}.sql")
        candidates.append(directory / "seed.sql")
        for candidate in candidates:
            if candidate.is_file():
                seed_sql = candidate
                break
        return FixtureSpec(
            fixture_ref=fixture_ref,
            schema_sql=schema_sql,
            seed_sql=seed_sql,
            database=fixture_database_name(fixture_ref, prefix=self.prefix),
        )

    def _read_sql(self, path: Path) -> str:
        """Read a seed file, inlining ``\\i other.sql`` psql include directives."""
        text = path.read_text(encoding="utf-8")
        lines: list[str] = []
        for line in text.splitlines():
            stripped = line.strip()
            if stripped.startswith("\\i "):
                included = path.parent / stripped[3:].strip()
                if not included.is_file():
                    raise FixtureError(f"included seed file not found: {included}")
                lines.append(self._read_sql(included))
            else:
                lines.append(line)
        return "\n".join(lines)

    def provision(self, fixture_ref: str) -> str:
        """(Re)create the fixture's database and return its connection URL."""
        spec = self.resolve(fixture_ref)
        with psycopg.connect(self.admin_url, autocommit=True) as admin:
            admin.execute(
                f'DROP DATABASE IF EXISTS "{spec.database}" WITH (FORCE)'
            )
            admin.execute(f'CREATE DATABASE "{spec.database}"')
        url = with_database(self.admin_url, spec.database)
        with psycopg.connect(url) as connection:
            connection.execute(self._read_sql(spec.schema_sql))
            if spec.seed_sql is not None:
                connection.execute(self._read_sql(spec.seed_sql))
            connection.commit()
        with psycopg.connect(url, autocommit=True) as connection:
            connection.execute("ANALYZE")
        return url

    def provision_all(self, fixture_refs: list[str]) -> dict[str, str]:
        return {ref: self.provision(ref) for ref in dict.fromkeys(fixture_refs)}

    def drop(self, fixture_ref: str) -> None:
        spec = self.resolve(fixture_ref)
        with psycopg.connect(self.admin_url, autocommit=True) as admin:
            admin.execute(f'DROP DATABASE IF EXISTS "{spec.database}" WITH (FORCE)')

    @contextmanager
    def provisioned(self, fixture_refs: list[str], *, cleanup: bool = False) -> Iterator[dict[str, str]]:
        urls = self.provision_all(fixture_refs)
        try:
            yield urls
        finally:
            if cleanup:
                for ref in urls:
                    self.drop(ref)
