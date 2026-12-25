#!/usr/bin/env python3
"""Load the downloaded datasets into PostgreSQL (restartable).

* Stack Exchange: every site with a verified download manifest in
  datasets/stackexchange/raw/ is imported (scripts/import_stackexchange.py).
* TPC-E: loaded only if EGen flat files exist in datasets/tpce/flat_files/
  (scripts/prepare_tpce.py); otherwise reported as not available.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--reset", action="store_true", help="drop and re-import")
    args = parser.parse_args()
    status = 0
    manifests = sorted((ROOT / "datasets/stackexchange/raw").glob("*.download_manifest.json"))
    if not manifests:
        print("No verified Stack Exchange download found; run scripts/download_datasets.py first.")
        status = 2
    for manifest in manifests:
        site = json.loads(manifest.read_text())["site"]
        command = [sys.executable, str(ROOT / "scripts/import_stackexchange.py"), "--site", site]
        if args.reset:
            command.append("--reset")
        print("+", " ".join(command), flush=True)
        status |= subprocess.run(command).returncode
    flat = ROOT / "datasets/tpce/flat_files"
    if flat.exists() and any(flat.glob("*.txt")):
        command = [sys.executable, str(ROOT / "scripts/prepare_tpce.py"), "--flat-dir", str(flat)]
        if args.reset:
            command.append("--reset")
        print("+", " ".join(command), "(add --customers/--scale-factor/--trade-days/--egen-version for the report)")
        status |= subprocess.run(command).returncode
    else:
        print("TPC-E: no EGen flat files in datasets/tpce/flat_files - skipped (see datasets/tpce/README.md).")
    return status


if __name__ == "__main__":
    sys.exit(main())
