"""Shared helpers for restartable dataset imports."""

from __future__ import annotations

import json
import logging
import os
import shutil
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator

LOG = logging.getLogger("invariantguard.datasets")


def configure_logging(level: str = "INFO") -> None:
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format='{"ts":"%(asctime)s","level":"%(levelname)s","logger":"%(name)s","msg":%(message)r}',
    )


class DiskSpaceError(RuntimeError):
    pass


def require_free_space(path: Path, needed_bytes: int, what: str) -> int:
    """Refuse to start an operation that would not fit on the disk."""
    path.mkdir(parents=True, exist_ok=True)
    free = shutil.disk_usage(path).free
    LOG.info("disk check for %s: %.1f GB free, %.1f GB needed", what, free / 1e9, needed_bytes / 1e9)
    if free < needed_bytes:
        raise DiskSpaceError(
            f"{what}: {free / 1e9:.1f} GB free at {path}, need about {needed_bytes / 1e9:.1f} GB"
        )
    return free


@dataclass
class ImportState:
    """JSON checkpoint file: survives crashes, makes re-runs idempotent."""

    path: Path
    data: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def load(cls, path: Path) -> "ImportState":
        if path.exists():
            return cls(path, json.loads(path.read_text(encoding="utf-8")))
        return cls(path, {})

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, indent=2, default=str), encoding="utf-8")
        os.replace(tmp, self.path)

    def section(self, name: str) -> dict[str, Any]:
        return self.data.setdefault(name, {})


@contextmanager
def timed(record: dict[str, Any], key: str) -> Iterator[None]:
    started = time.perf_counter()
    try:
        yield
    finally:
        record[key] = round(time.perf_counter() - started, 3)


def quote_ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


DEFAULT_URL = "postgresql://invariantguard:invariantguard_dev_only@127.0.0.1:55432/invariantguard"


def research_admin_url() -> str:
    """``IG_RESEARCH_ADMIN_URL`` if reachable, else ``DATABASE_URL`` (with a warning)."""
    import psycopg

    research = os.environ.get("IG_RESEARCH_ADMIN_URL")
    fallback = os.environ.get("DATABASE_URL", DEFAULT_URL)
    if research:
        try:
            with psycopg.connect(research, connect_timeout=3):
                return research
        except Exception:  # noqa: BLE001
            LOG.warning("IG_RESEARCH_ADMIN_URL is not reachable (research database not started?); "
                        "using DATABASE_URL instead")
            print("warning: research database not reachable; using DATABASE_URL "
                  "(start it with: docker compose -f compose.research.yaml up -d --wait)", flush=True)
    return fallback
