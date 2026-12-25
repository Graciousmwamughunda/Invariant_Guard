#!/usr/bin/env python3
"""Confirm Python is loading THIS project's source, not a stale installed copy.

Run this first, every time.  The most recent experiment run used an installed
copy of the package that predated the fixture-binding fix, which silently
reproduced the broken results.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FAIL = 0


def check(label: str, ok: bool, detail: str) -> None:
    global FAIL
    print(f"[{'OK ' if ok else 'FAIL'}] {label}: {detail}")
    if not ok:
        FAIL += 1


def main() -> int:
    print(f"project root: {ROOT}\n")

    try:
        import invariantguard
    except ModuleNotFoundError:
        print("[FAIL] invariantguard is not importable. Run:  pip install -e .")
        return 1

    pkg = Path(invariantguard.__file__).resolve()
    inside = ROOT in pkg.parents
    check("package location", inside and "site-packages" not in str(pkg), str(pkg))
    if not inside:
        print("\n  -> Python is using an installed copy, NOT your source tree.")
        print("     Fix:  pip uninstall -y invariantguard  &&  pip install -e .")

    try:
        from invariantguard.experiments import fixtures
        check("fixtures module", True, Path(fixtures.__file__).name)
    except ModuleNotFoundError:
        check("fixtures module", False, "missing - fix pack not applied or stale install")

    try:
        from invariantguard.experiments import concurrency_load
        check("concurrency_load module", True, Path(concurrency_load.__file__).name)
    except ModuleNotFoundError:
        check("concurrency_load module", False, "missing")

    from invariantguard.experiments import runner
    source = Path(runner.__file__).read_text(encoding="utf-8")
    check("runner is fixture-aware", "fixtures_evaluated" in source,
          "found 'fixtures_evaluated'" if "fixtures_evaluated" in source
          else "OLD RUNNER - results will be invalid")

    url = os.environ.get("DATABASE_URL")
    check("DATABASE_URL", bool(url), url or "not set")
    if url:
        try:
            import psycopg
            with psycopg.connect(url, connect_timeout=5) as connection:
                version = connection.execute("SHOW server_version").fetchone()[0]
            check("database reachable", True, f"PostgreSQL {version}")
        except Exception as exc:
            check("database reachable", False, f"{type(exc).__name__}: {exc}")

    release = ROOT / "datasets/ig_bench/releases/ig_bench_v2.jsonl"
    check("benchmark release", release.is_file(),
          str(release.relative_to(ROOT)) if release.is_file() else "missing")

    print()
    if FAIL:
        print(f"{FAIL} check(s) failed. Fix these before running any experiment.")
    else:
        print("All checks passed. Proceed to step 2 in RUN_ORDER.md.")
    return 1 if FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
