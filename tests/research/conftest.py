"""Shared fixtures for the research-extension tests.

PostgreSQL tests create a disposable database per test (``ig_rt_<uuid>``) and
drop it afterwards.  They are skipped when ``DATABASE_URL`` is not reachable.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Iterator
from dataclasses import dataclass

import psycopg
import pytest

from invariantguard.extensions.config import ABLATIONS, ExtensionConfig
from invariantguard.extensions.factory import build_extended_snapshot
from invariantguard.extensions.oracle import run_oracle
from invariantguard.extensions.provider import ExtendedCertifiedBoundProvider
from invariantguard.extensions.watermarks import read_watermarks
from invariantguard.ir import IRCompiler
from invariantguard.ir.postgres_metadata import PostgresSchemaLoader
from invariantguard.models import RawAction
from invariantguard.verifier.static_analyzer.bounds import CertifiedBoundProvider, refresh_sound_snapshot


def _admin_url() -> str | None:
    return os.environ.get("DATABASE_URL")


def _reachable(url: str) -> bool:
    try:
        with psycopg.connect(url, connect_timeout=3):
            return True
    except Exception:
        return False


@dataclass
class Scratch:
    url: str

    def connect(self, autocommit: bool = True) -> psycopg.Connection:
        return psycopg.connect(self.url, autocommit=autocommit)

    def run(self, sql: str) -> None:
        with self.connect() as c:
            c.execute(sql)

    def oracle(self, sql: str):
        return run_oracle(lambda: psycopg.connect(self.url), sql)

    def snapshot(self, config: ExtensionConfig | None = None, **kwargs):
        return build_extended_snapshot(self.url, config or ExtensionConfig(), **kwargs)

    def live_reader(self):
        def reader(table: str):
            with self.connect() as c:
                return read_watermarks(c, [table]).get(table)
        return reader

    def extended(self, ablation: str = "all", snapshot=None, config: ExtensionConfig | None = None):
        cfg = config or ExtensionConfig()
        snap = snapshot or self.snapshot(cfg)
        return ExtendedCertifiedBoundProvider(
            snap, watermark_reader=self.live_reader(), config=cfg.with_flags(ABLATIONS[ablation])
        )

    def original(self):
        """The untouched original provider, wired exactly like the original runner."""
        with self.connect() as c:
            sound = refresh_sound_snapshot(c)
            schema = PostgresSchemaLoader().load(c)
        provider = CertifiedBoundProvider(sound, watermark_reader=lambda t, _s=sound: _s.write_watermarks.get(t))
        compiler = IRCompiler(schema)

        def bound(sql: str):
            action = compiler.compile_one(RawAction(sql, "test", "trace"))
            return provider.affected_rows_upper(action, schema)

        return bound


@pytest.fixture
def scratch() -> Iterator[Scratch]:
    admin = _admin_url()
    if not admin or not _reachable(admin):
        pytest.skip("DATABASE_URL is not reachable; PostgreSQL tests skipped")
    name = "ig_rt_" + uuid.uuid4().hex[:12]
    with psycopg.connect(admin, autocommit=True) as c:
        c.execute(f'CREATE DATABASE "{name}"')
    url = admin.rsplit("/", 1)[0] + "/" + name
    try:
        yield Scratch(url)
    finally:
        with psycopg.connect(admin, autocommit=True) as c:
            c.execute(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = %s AND pid <> pg_backend_pid()",
                (name,),
            )
            c.execute(f'DROP DATABASE IF EXISTS "{name}"')


ALL_EXTENDED = [name for name, flags in ABLATIONS.items() if flags is not None]
