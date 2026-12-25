#!/usr/bin/env python3
"""Helpers for notebooks/30_pvldb_full_evaluation.ipynb.

* ``Runner.run`` runs one experiment command, streams its output, and records for it
  - a log file             results/pvldb/logs/<label>.log
  - a resource summary     results/pvldb/resources/<label>.json
    (wall time; CPU seconds and peak resident memory of the harness process tree, sampled every
    ``interval`` s with psutil; CPU % and memory of the PostgreSQL containers, sampled with
    ``docker stats`` every ``docker_interval`` s; database sizes before and after)
  - one line in            results/pvldb/run_log.jsonl (command, start, end, exit code)
* ``environment_snapshot`` writes results/pvldb/environment.json (hardware, OS, Python packages,
  Docker and PostgreSQL versions, source checksum).

Nothing here changes how an experiment runs: the command is started exactly as given.
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

import psutil

ROOT = Path(__file__).resolve().parents[1]
PVLDB = ROOT / "results" / "pvldb"
CONTAINER_HINTS = ("pgresearch", "pgcrash", "postgres")


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def _docker_stats() -> list[dict[str, Any]]:
    try:
        out = subprocess.run(["docker", "stats", "--no-stream", "--format", "{{json .}}"], capture_output=True,
                             text=True, timeout=30, encoding="utf-8", errors="replace").stdout
    except Exception:  # noqa: BLE001 - docker missing or slow: no container sample
        return []
    rows = []
    for line in out.splitlines():
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if any(h in r.get("Name", "") for h in CONTAINER_HINTS):
            rows.append(r)
    return rows


def _bytes(text: str) -> float:
    """'1.5GiB' -> bytes (docker stats memory column)."""
    text = text.strip()
    units = {"KiB": 2**10, "MiB": 2**20, "GiB": 2**30, "TiB": 2**40, "kB": 1e3, "KB": 1e3, "MB": 1e6, "GB": 1e9,
             "TB": 1e12, "B": 1}
    for unit in sorted(units, key=len, reverse=True):
        if text.endswith(unit):
            try:
                return float(text[: -len(unit)]) * units[unit]
            except ValueError:
                return 0.0
    try:
        return float(text)
    except ValueError:
        return 0.0


def database_sizes(admin_url: str | None) -> dict[str, int]:
    if not admin_url:
        return {}
    try:
        import psycopg

        with psycopg.connect(admin_url, autocommit=True, connect_timeout=5) as c:
            return {name: int(size) for name, size in c.execute(
                "SELECT datname, pg_database_size(datname) FROM pg_database WHERE NOT datistemplate")}
    except Exception:  # noqa: BLE001 - server not up: sizes unknown
        return {}


class _Sampler(threading.Thread):
    def __init__(self, pid: int, interval: float, docker_interval: float):
        super().__init__(daemon=True)
        self.pid, self.interval, self.docker_interval = pid, interval, docker_interval
        self.stop_event = threading.Event()
        self.cpu: dict[int, float] = {}          # last seen user+system seconds per process
        self.peak_rss = 0
        self.rss_samples: list[int] = []
        self.containers: dict[str, dict[str, list[float]]] = {}

    def run(self) -> None:
        last_docker = 0.0
        while not self.stop_event.is_set():
            try:
                root = psutil.Process(self.pid)
                procs = [root, *root.children(recursive=True)]
            except psutil.Error:
                procs = []
            rss = 0
            for p in procs:
                try:
                    t = p.cpu_times()
                    self.cpu[p.pid] = t.user + t.system
                    rss += p.memory_info().rss
                except psutil.Error:
                    pass
            if procs:
                self.rss_samples.append(rss)
                self.peak_rss = max(self.peak_rss, rss)
            if time.time() - last_docker >= self.docker_interval:
                last_docker = time.time()
                for r in _docker_stats():
                    c = self.containers.setdefault(r["Name"], {"cpu_percent": [], "mem_bytes": []})
                    try:
                        c["cpu_percent"].append(float(r.get("CPUPerc", "0").rstrip("%") or 0))
                    except ValueError:
                        pass
                    c["mem_bytes"].append(_bytes(r.get("MemUsage", "0B").split("/")[0]))
            self.stop_event.wait(self.interval)


class Runner:
    def __init__(self, root: Path = ROOT, interval: float = 1.0, docker_interval: float = 10.0,
                 admin_url: str | None = None):
        self.root, self.interval, self.docker_interval, self.admin_url = root, interval, docker_interval, admin_url
        for sub in ("logs", "resources"):
            (PVLDB / sub).mkdir(parents=True, exist_ok=True)

    def run(self, label: str, *args: Any, check: bool = True, env: dict[str, str] | None = None) -> int:
        command = [str(a) for a in args]
        print(f"[{label}] $", " ".join(command), flush=True)
        sizes_before = database_sizes(self.admin_url)
        started, t0 = _now(), time.perf_counter()
        log_path = PVLDB / "logs" / f"{label}.log"
        with log_path.open("a", encoding="utf-8") as log:
            log.write(f"\n===== {started} $ {' '.join(command)}\n")
            process = subprocess.Popen(command, cwd=self.root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                       text=True, encoding="utf-8", errors="replace", env=env or os.environ.copy())
            sampler = _Sampler(process.pid, self.interval, self.docker_interval)
            sampler.start()
            for line in process.stdout:
                print(line, end="", flush=True)
                log.write(line)
            code = process.wait()
            sampler.stop_event.set()
            sampler.join(timeout=60)
        wall = time.perf_counter() - t0
        sizes_after = database_sizes(self.admin_url)
        containers = {name: {"cpu_percent_mean": (sum(v["cpu_percent"]) / len(v["cpu_percent"])) if v["cpu_percent"] else None,
                             "cpu_percent_max": max(v["cpu_percent"], default=None),
                             "mem_bytes_max": max(v["mem_bytes"], default=None),
                             "samples": len(v["mem_bytes"])}
                      for name, v in sampler.containers.items()}
        resource = {
            "label": label, "command": command, "started": started, "finished": _now(), "exit_code": code,
            "wall_seconds": round(wall, 3),
            "harness_cpu_seconds": round(sum(sampler.cpu.values()), 3),
            "harness_cpu_utilisation": round(sum(sampler.cpu.values()) / wall, 3) if wall > 0 else None,
            "harness_peak_rss_bytes": sampler.peak_rss,
            "harness_mean_rss_bytes": int(sum(sampler.rss_samples) / len(sampler.rss_samples)) if sampler.rss_samples else None,
            "sample_interval_seconds": self.interval,
            "containers": containers,
            "database_bytes_before": sum(sizes_before.values()) if sizes_before else None,
            "database_bytes_after": sum(sizes_after.values()) if sizes_after else None,
            "note": "harness CPU = user+system seconds of the command and its child processes, last value seen "
                    "per process (a child that lives < 1 sample interval is missed); container figures are "
                    "docker stats samples",
        }
        path = PVLDB / "resources" / f"{label}.json"
        runs = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
        runs.append(resource)
        path.write_text(json.dumps(runs, indent=2), encoding="utf-8")
        with (PVLDB / "run_log.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps({k: resource[k] for k in ("label", "command", "started", "finished", "exit_code",
                                                         "wall_seconds")}) + "\n")
        print(f"[{label}] exit {code} in {wall:.1f}s; harness CPU {resource['harness_cpu_seconds']:.0f}s, "
              f"peak RSS {sampler.peak_rss / 2**20:.0f} MiB", flush=True)
        if check and code != 0:
            raise RuntimeError(f"[{label}] command failed with exit code {code}: {' '.join(command)}")
        return code

    def py(self, label: str, script: str, *args: Any, check: bool = True, env: dict[str, str] | None = None) -> int:
        return self.run(label, sys.executable, self.root / "scripts" / script, *args, check=check, env=env)


def _cmd(*args: str) -> str | None:
    try:
        r = subprocess.run(list(args), capture_output=True, text=True, timeout=60, encoding="utf-8", errors="replace")
        return (r.stdout or r.stderr).strip() or None
    except Exception:  # noqa: BLE001
        return None


def source_checksum(root: Path = ROOT) -> str:
    h = hashlib.sha256()
    for sub in ("src", "scripts", "config", "tests"):
        for p in sorted((root / sub).rglob("*")):
            if p.is_file() and "__pycache__" not in p.parts and p.suffix in {".py", ".yaml", ".yml", ".json", ".sql", ".toml"}:
                h.update(p.relative_to(root).as_posix().encode())
                h.update(p.read_bytes())
    return h.hexdigest()


def environment_snapshot(admin_url: str | None = None, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    PVLDB.mkdir(parents=True, exist_ok=True)
    vm = psutil.virtual_memory()
    pg_version = None
    if admin_url:
        try:
            import psycopg

            with psycopg.connect(admin_url, connect_timeout=5) as c:
                pg_version = c.execute("SELECT version()").fetchone()[0]
        except Exception:  # noqa: BLE001
            pass
    disk = psutil.disk_usage(str(ROOT))
    snap = {
        "taken": _now(),
        "project_root": str(ROOT),
        "source_sha256": source_checksum(),
        "platform": platform.platform(), "machine": platform.machine(), "processor": platform.processor(),
        "physical_cores": psutil.cpu_count(logical=False), "logical_cpus": psutil.cpu_count(logical=True),
        "ram_bytes": vm.total, "disk_total_bytes": disk.total, "disk_free_bytes": disk.free,
        "python": sys.version, "pip_freeze": (_cmd(sys.executable, "-m", "pip", "freeze") or "").splitlines(),
        "docker_version": _cmd("docker", "version", "--format", "{{.Server.Version}}"),
        "docker_info_memory": _cmd("docker", "info", "--format", "{{.MemTotal}} bytes, {{.NCPU}} CPUs"),
        "postgresql_version": pg_version,
        **(extra or {}),
    }
    (PVLDB / "environment.json").write_text(json.dumps(snap, indent=2), encoding="utf-8")
    return snap
