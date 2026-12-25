#!/usr/bin/env python3
"""Package the PVLDB artifact: code + notebook 30, no results, no data, no models.

Output: release/InvariantGuard-PVLDB-artifact-<date>.zip with one top folder InvariantGuard-PVLDB/.
Unzipped, that folder is the public repository; the notebook fills results/ and pvldb_results/.
"""

from __future__ import annotations

import fnmatch
import sys
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOP = "InvariantGuard-PVLDB"
INCLUDE_DIRS = ["src", "scripts", "tests", "config", "docs", "datasets/ig_bench", "datasets/schema_fixtures",
                "datasets/existing_fixtures", "datasets/tpce", "datasets/stackexchange", "datasets/imdb",
                "datasets/bird_interact"]
INCLUDE_FILES = ["pyproject.toml", "requirements.lock", "compose.yaml", "compose.research.yaml", "compose.crash.yaml",
                 "Dockerfile", ".env.example", ".python-version", "INSTALL.md", "CHANGELOG.md",
                 "notebooks/30_pvldb_full_evaluation.ipynb", "models/MODELS.md", "models/PUT_FILES_HERE.md"]
EXCLUDE = ["*/__pycache__/*", "*.pyc", "*.egg-info/*", "scripts/quarantine/*", "*.7z", "*.tsv.gz", "*.gguf", "*.pkl",
           "*.pkl.gz", "*.part", "datasets/stackexchange/work/*", "datasets/stackexchange/raw/download.log",
           "datasets/bird_interact/raw/lite/*", "datasets/bird_interact/raw/full/*", "datasets/tpce/flat_files/*",
           "datasets/tpce/egen/*", "*/.hypothesis/*"]
GITIGNORE = """\
.env
.venv/
.tmp/
.pip-cache/
__pycache__/
*.py[cod]
*.egg-info/
.pytest_cache/
.hypothesis/
# downloaded data and models (never published)
datasets/stackexchange/raw/*.7z
datasets/stackexchange/work/
datasets/imdb/raw/*.tsv.gz
datasets/bird_interact/raw/lite/
datasets/bird_interact/raw/full/
datasets/llm_workload/
models/*.gguf
*.pkl
*.pkl.gz
# the working results tree; the published results are in pvldb_results/
results/
pvldb_results.previous-*/
"""


def excluded(rel: str) -> bool:
    return any(fnmatch.fnmatch(rel, p) for p in EXCLUDE)


def main() -> int:
    out = ROOT / "release" / f"InvariantGuard-PVLDB-artifact-{time.strftime('%Y-%m-%d')}.zip"
    out.parent.mkdir(exist_ok=True)
    files: list[Path] = []
    for d in INCLUDE_DIRS:
        files += [p for p in (ROOT / d).rglob("*") if p.is_file()]
    files += [ROOT / f for f in INCLUDE_FILES if (ROOT / f).exists()]
    files = sorted({p for p in files if not excluded(p.relative_to(ROOT).as_posix())})
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for p in files:
            z.write(p, f"{TOP}/{p.relative_to(ROOT).as_posix()}")
        z.write(ROOT / "docs/PVLDB_ARTIFACT_README.md", f"{TOP}/README.md")
        z.writestr(f"{TOP}/.gitignore", GITIGNORE)
        for empty in ("results", "datasets/llm_workload", "models"):
            z.writestr(f"{TOP}/{empty}/.keep", "")
    print(f"wrote {out.relative_to(ROOT)}: {len(files) + 2} files, {out.stat().st_size / 2**20:.1f} MiB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
