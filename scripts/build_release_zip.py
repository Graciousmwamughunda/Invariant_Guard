"""Build the release ZIP of InvariantGuard-Research.

Contents: every git-tracked file, untracked files that are not git-ignored,
the IG-Bench releases and historical ``artifacts/`` (git-ignored in the
original repository but part of the delivered project), and the git history
(``.git``) so that the baseline tag/commit can be verified.

Never included: virtual environments, downloaded/extracted datasets
(``datasets/stackexchange/raw|work``, EGen, TPC-E flat files), ``.7z``
archives, caches.  A SHA-256 manifest of the payload is written into the ZIP.

    python scripts/build_release_zip.py    # writes release/InvariantGuard-Research.zip
"""

from __future__ import annotations

import argparse
import hashlib
import subprocess
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PREFIX = "InvariantGuard-Research"
EXCLUDE_PARTS = {".venv", "__pycache__", ".pytest_cache", ".hypothesis", ".mypy_cache", ".ruff_cache"}
EXCLUDE_PREFIXES = ("release/", "datasets/stackexchange/raw/", "datasets/stackexchange/work/",
                    "datasets/tpce/egen/", "datasets/tpce/flat_files/", "datasets/imdb/raw/", "models/")
EXTRA_DIRS = ("datasets/ig_bench/releases", "artifacts", ".git")


def git_files() -> list[str]:
    out = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
                         cwd=ROOT, check=True, capture_output=True).stdout
    return [p for p in out.decode().split("\0") if p]


KEEP = {"datasets/stackexchange/raw/PUT_FILES_HERE.md", "datasets/imdb/raw/PUT_FILES_HERE.md",
        "models/PUT_FILES_HERE.md", "models/MODELS.md"}  # folder guides, no data


def wanted(rel: str) -> bool:
    if rel in KEEP:
        return True
    parts = set(Path(rel).parts)
    return not (parts & EXCLUDE_PARTS or rel.startswith(EXCLUDE_PREFIXES)
                or rel.endswith((".7z", ".pyc", ".gguf", ".tsv.gz")) or rel == ".env")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--output", type=Path, default=ROOT / "release" / f"{PREFIX}.zip")
    args = parser.parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    files = set(git_files())
    for extra in EXTRA_DIRS:
        for path in (ROOT / extra).rglob("*"):
            if path.is_file():
                files.add(path.relative_to(ROOT).as_posix())
    files = sorted(f for f in files if wanted(f) and (ROOT / f).is_file())
    manifest = []
    with zipfile.ZipFile(args.output, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for rel in files:
            data = (ROOT / rel).read_bytes()
            if not rel.startswith(".git/"):
                manifest.append(f"{hashlib.sha256(data).hexdigest()}  {rel}")
            info = zipfile.ZipInfo.from_file(ROOT / rel, f"{PREFIX}/{rel}")
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, data)
        # Git needs .git/refs etc. even when empty (after `git gc` refs live in packed-refs);
        # ZIP drops empty directories unless they get their own entries.
        for directory in sorted(p for p in (ROOT / ".git").rglob("*") if p.is_dir()):
            archive.writestr(zipfile.ZipInfo(f"{PREFIX}/{directory.relative_to(ROOT).as_posix()}/"), b"")
        archive.writestr(f"{PREFIX}/RELEASE_MANIFEST.sha256", "\n".join(manifest) + "\n")
    digest = hashlib.sha256(args.output.read_bytes()).hexdigest()
    print(f"{args.output}: {len(files)} files, {args.output.stat().st_size / 1e6:.1f} MB, sha256 {digest}")


if __name__ == "__main__":
    main()
