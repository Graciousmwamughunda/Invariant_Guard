#!/usr/bin/env python3
"""Check the machine before installing data or running experiments.

Reports Python, packages, Docker, PostgreSQL reachability/settings, RAM, CPU
and free disk space, and estimates which experiment sizes fit.  Exit status 0
when the minimum requirements are met.
"""

from __future__ import annotations

import importlib
import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REQUIRED = ["psycopg", "pglast", "yaml", "hypothesis", "py7zr", "defusedxml", "psutil", "matplotlib", "pytest"]
GB = 1e9


def check() -> dict:
    report: dict = {"python": platform.python_version(), "platform": platform.platform(), "problems": [],
                    "warnings": []}
    if sys.version_info < (3, 11):
        report["problems"].append("Python >= 3.11 required")
    missing = []
    for name in REQUIRED:
        try:
            importlib.import_module(name)
        except Exception:  # noqa: BLE001
            missing.append(name)
    report["missing_packages"] = missing
    if missing:
        report["problems"].append(f"missing packages {missing}: run the install script")
    try:
        import psutil

        report["ram_gb"] = round(psutil.virtual_memory().total / GB, 1)
    except Exception:  # noqa: BLE001
        report["ram_gb"] = None
    report["cpus"] = os.cpu_count()
    free = shutil.disk_usage(ROOT).free
    report["free_disk_gb"] = round(free / GB, 1)
    docker = shutil.which("docker")
    report["docker"] = bool(docker)
    if docker:
        try:
            out = subprocess.run([docker, "info", "--format", "{{.MemTotal}} {{.NCPU}}"], capture_output=True,
                                 text=True, timeout=20)
            if out.returncode == 0 and out.stdout.strip():
                mem, cpus = out.stdout.split()
                report["docker_memory_gb"] = round(int(mem) / GB, 1)
                report["docker_cpus"] = int(cpus)
                if int(mem) / GB < 14:
                    report["warnings"].append("Docker Desktop has < 14 GB: lower IG_PG_MEM_LIMIT / shared_buffers in .env")
            else:
                report["warnings"].append("docker is installed but the daemon is not running")
        except Exception as exc:  # noqa: BLE001
            report["warnings"].append(f"docker info failed: {exc}")
    else:
        report["warnings"].append("docker not found: install Docker Desktop or provide PostgreSQL 16 yourself")
    url = os.environ.get("IG_RESEARCH_ADMIN_URL") or os.environ.get("DATABASE_URL")
    report["database_url_set"] = bool(url)
    if url:
        try:
            import psycopg

            with psycopg.connect(url, connect_timeout=5) as c:
                report["postgres"] = c.execute("SHOW server_version").fetchone()[0]
                report["postgres_settings"] = dict(c.execute(
                    "SELECT name, setting || coalesce(unit,'') FROM pg_settings WHERE name IN "
                    "('shared_buffers','work_mem','maintenance_work_mem','max_parallel_workers')").fetchall())
        except Exception as exc:  # noqa: BLE001
            report["warnings"].append(f"PostgreSQL not reachable at DATABASE_URL ({type(exc).__name__})")
    # What fits (sizes measured in this project; see docs/benchmark_methodology.md).
    plan = {
        "dba.stackexchange.com (download 0.32 GB, database ~1.3 GB)": 4 * GB,
        "stackoverflow.com all tables except PostHistory (download ~34 GB, database ~200 GB)": 420 * GB,
        "synthetic 10M rows (~2.6 GB database)": 6 * GB,
        "synthetic 50M rows (~13 GB database)": 30 * GB,
    }
    report["fits_on_disk"] = {name: free >= need for name, need in plan.items()}
    if free < 10 * GB:
        report["problems"].append("less than 10 GB free disk")
    return report


def main() -> int:
    report = check()
    print(json.dumps(report, indent=2))
    out = ROOT / "results" / "environment.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return 1 if report["problems"] else 0


if __name__ == "__main__":
    sys.exit(main())
