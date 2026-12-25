#!/usr/bin/env python3
"""Package the PVLDB supplemental material for a public GitHub repository.

Run from the repository root on the machine that ran the evaluation, after
notebook 30 phase P16 (or `python scripts/pvldb_collect.py`) has built pvldb_results/:

    python scripts/build_supplement_zip.py

Output: release/InvariantGuard-PVLDB-supplement-<date>.zip, one top folder InvariantGuard-PVLDB/.
Unzipped, that folder is the repository: code, tests, configs, the notebooks behind the paper's
numbers (outputs cleared), and pvldb_results/ (reports, raw result files, logs, checksums).

Never packaged: downloaded datasets (Stack Exchange dumps, IMDb files, BIRD databases), TPC-E
EGen/flat files, database dumps, model files, pickled statistics, .env files.
The script stops if it finds an API key or token, or a file over GitHub's 100 MB limit.
Files that mention your home folder are listed so you can check them; they are not changed.
"""

from __future__ import annotations

import fnmatch
import json
import re
import sys
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOP = "InvariantGuard-PVLDB"
MAX_BYTES = 95 * 2**20  # GitHub rejects files over 100 MB

INCLUDE_DIRS = ["src", "scripts", "tests", "config", "docs", "datasets/ig_bench", "datasets/schema_fixtures",
                "datasets/existing_fixtures", "datasets/tpce", "datasets/stackexchange", "datasets/imdb",
                "datasets/bird_interact", "pvldb_results"]
INCLUDE_FILES = ["pyproject.toml", "requirements.lock", "compose.yaml", "compose.research.yaml", "compose.crash.yaml",
                 "Dockerfile", ".env.example", ".python-version", "INSTALL.md", "CHANGELOG.md", "Makefile",
                 "models/MODELS.md", "models/PUT_FILES_HERE.md"]
NOTEBOOKS = ["notebooks/20_realdata_suite.ipynb", "notebooks/21_aci.ipynb", "notebooks/22_aci_stability.ipynb",
             "notebooks/23_aci_imdb.ipynb", "notebooks/24_theorems_and_contention.ipynb",
             "notebooks/30_pvldb_full_evaluation.ipynb", "notebooks/31_ollama_llm_matrix.ipynb"]
# Results of notebook 31 that pvldb_collect.py does not copy: (source, destination in the zip)
EXTRA_RESULTS = [("results/reports/LLM_OLLAMA_MATRIX.md", "pvldb_results/E18_llm_agents/LLM_OLLAMA_MATRIX.md"),
                 ("results/extensions/llm/ollama_matrix.csv", "pvldb_results/E18_llm_agents/ollama_matrix.csv")]
EXTRA_GLOBS = [("results/extensions/llm", "summary-ollama*.json", "pvldb_results/E18_llm_agents/ollama")]

EXCLUDE = ["*/__pycache__/*", "*.pyc", "*.egg-info/*", "scripts/quarantine/*", "*.7z", "*.tsv.gz", "*.gguf", "*.pkl",
           "*.pkl.gz", "*.part", "*.dump", "*.sqlite", "*.db", ".env", "*/.env", "*.ipynb_checkpoints*",
           "datasets/stackexchange/work/*", "datasets/stackexchange/raw/download.log",
           "datasets/bird_interact/raw/lite/*", "datasets/bird_interact/raw/full/*", "datasets/tpce/flat_files/*",
           "datasets/tpce/egen/*", "*/.hypothesis/*", "*/.pytest_cache/*"]
SECRET_PATTERNS = [re.compile(p) for p in (
    r"hf_[A-Za-z0-9]{30,}", r"sk-[A-Za-z0-9_-]{20,}", r"sk-ant-[A-Za-z0-9_-]{20,}", r"ghp_[A-Za-z0-9]{30,}",
    r"github_pat_[A-Za-z0-9_]{30,}", r"AKIA[0-9A-Z]{16}", r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
    r"xox[baprs]-[A-Za-z0-9-]{10,}")]
TEXT_SUFFIXES = {".py", ".md", ".txt", ".json", ".jsonl", ".csv", ".yaml", ".yml", ".toml", ".ipynb", ".log",
                 ".sh", ".ps1", ".cfg", ".ini", ".sql", ".tex", ".xml", ".lock", ""}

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
.ipynb_checkpoints/
# downloaded data and models (never published)
datasets/stackexchange/raw/*.7z
datasets/stackexchange/work/
datasets/imdb/raw/*.tsv.gz
datasets/bird_interact/raw/lite/
datasets/bird_interact/raw/full/
datasets/tpce/flat_files/
datasets/tpce/egen/
datasets/llm_workload/
models/*.gguf
*.pkl
*.pkl.gz
# the working results tree; the published results are in pvldb_results/
results/
pvldb_results.previous-*/
"""


def excluded(rel: str) -> bool:
    return any(fnmatch.fnmatch(rel, p) or fnmatch.fnmatch(Path(rel).name, p) for p in EXCLUDE)


def cleared_notebook(path: Path) -> bytes:
    nb = json.loads(path.read_text(encoding="utf-8"))
    for cell in nb.get("cells", []):
        if cell.get("cell_type") == "code":
            cell["outputs"] = []
            cell["execution_count"] = None
    return (json.dumps(nb, indent=1, ensure_ascii=False) + "\n").encode("utf-8")


def main() -> int:
    if not (ROOT / "pvldb_results").is_dir():
        print("pvldb_results/ not found. Build it first:  python scripts/pvldb_collect.py  "
              "(or notebook 30, phase P16).")
        return 1
    entries: dict[str, bytes | Path] = {}
    for d in INCLUDE_DIRS:
        base = ROOT / d
        if base.is_dir():
            for p in base.rglob("*"):
                rel = p.relative_to(ROOT).as_posix()
                if p.is_file() and not excluded(rel):
                    entries[rel] = p
    for f in INCLUDE_FILES:
        if (ROOT / f).is_file():
            entries[f] = ROOT / f
    for f in NOTEBOOKS:
        if (ROOT / f).is_file():
            entries[f] = cleared_notebook(ROOT / f)
        else:
            print(f"note: {f} not found, skipped")
    for src, dst in EXTRA_RESULTS:
        if (ROOT / src).is_file() and dst not in entries:
            entries[dst] = ROOT / src
    for src_dir, pattern, dst_dir in EXTRA_GLOBS:
        for p in sorted((ROOT / src_dir).glob(pattern)):
            entries.setdefault(f"{dst_dir}/{p.name}", p)
    readme = ROOT / "docs/PVLDB_ARTIFACT_README.md"
    entries["README.md"] = readme
    entries[".gitignore"] = GITIGNORE.encode("utf-8")
    for empty in ("results", "datasets/llm_workload", "models"):
        entries.setdefault(f"{empty}/.keep", b"")

    # checks: secrets (stop), file size (stop), home-folder mentions (list)
    home = str(Path.home())
    home_variants = {home, home.replace("\\", "/"), home.replace("\\", "\\\\")}
    secrets, too_big, mentions = [], [], []
    for rel, src in entries.items():
        data = src if isinstance(src, bytes) else src.read_bytes()
        if len(data) > MAX_BYTES:
            too_big.append((rel, len(data)))
        if Path(rel).suffix.lower() in TEXT_SUFFIXES:
            text = data.decode("utf-8", errors="ignore")
            if any(p.search(text) for p in SECRET_PATTERNS):
                secrets.append(rel)
            if len(home) > 3 and any(h in text for h in home_variants):
                mentions.append(rel)
    if secrets:
        print("STOP: these files look like they contain an API key, token or private key. Remove it and rerun:")
        print("\n".join(f"  {r}" for r in secrets))
        return 2
    if too_big:
        print("STOP: these files are over 95 MB (GitHub limit 100 MB). Split or remove them and rerun:")
        print("\n".join(f"  {r}  {n / 2**20:.0f} MiB" for r, n in too_big))
        return 3

    out = ROOT / "release" / f"InvariantGuard-PVLDB-supplement-{time.strftime('%Y-%m-%d')}.zip"
    out.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for rel in sorted(entries):
            src = entries[rel]
            if isinstance(src, bytes):
                z.writestr(f"{TOP}/{rel}", src)
            else:
                z.write(src, f"{TOP}/{rel}")
    n_results = sum(1 for r in entries if r.startswith("pvldb_results/"))
    print(f"wrote {out}: {len(entries)} files ({n_results} in pvldb_results/), {out.stat().st_size / 2**20:.1f} MiB")
    if mentions:
        print(f"\ncheck: {len(mentions)} file(s) mention your home folder ({home}); this shows your user name.")
        print("They are packaged unchanged. First ones:")
        print("\n".join(f"  {r}" for r in sorted(mentions)[:15]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
