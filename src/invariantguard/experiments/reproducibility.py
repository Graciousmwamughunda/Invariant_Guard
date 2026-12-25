from __future__ import annotations

import hashlib
import json
import os
import platform
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Iterable


def sha256(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def build_manifest(
    *,
    project_root: str | Path,
    benchmark_path: str | Path,
    result_paths: Iterable[str | Path],
    config_paths: Iterable[str | Path] = (),
    seed: int | None = None,
    thresholds: dict[str, Any] | None = None,
) -> dict[str, Any]:
    root = Path(project_root).resolve()
    tracked = [Path(benchmark_path), *map(Path, result_paths), *map(Path, config_paths)]
    files = {}
    for path in tracked:
        absolute = path if path.is_absolute() else root / path
        if not absolute.exists() or not absolute.is_file():
            raise FileNotFoundError(f"reproducibility input is missing: {absolute}")
        files[str(absolute.relative_to(root))] = sha256(absolute)
    try:
        commit = subprocess.check_output(
            ["git", "-C", str(root), "rev-parse", "HEAD"],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
    except Exception:
        commit = None
    return {
        "manifest_version": 1,
        "created_at": datetime.now(UTC).isoformat(),
        "seed": seed,
        "thresholds": thresholds or {},
        "python": sys.version,
        "platform": platform.platform(),
        "database_url_configured": bool(os.environ.get("DATABASE_URL")),
        "git_commit": commit,
        "files_sha256": files,
    }


def write_manifest(output_path: str | Path, **kwargs: Any) -> dict[str, Any]:
    target = Path(output_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    manifest = build_manifest(**kwargs)
    target.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return manifest
