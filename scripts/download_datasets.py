#!/usr/bin/env python3
"""Download benchmark sources (resumable, checksum-verified).

Stack Exchange
    Downloads one site's dump from the official Stack Exchange Data Dump
    mirror on archive.org (item ``stackexchange``; CC BY-SA).  Checksums
    (MD5 and SHA-1) are taken from archive.org's published item metadata and
    verified after download.  Partial downloads resume with HTTP range
    requests.  Only the requested site is fetched.

    Small sites (e.g. dba.stackexchange.com, ~320 MB compressed) are a single
    ``<site>.7z``.  stackoverflow.com is split per table
    (``stackoverflow.com-Posts.7z`` ...); ``--tables`` selects which.

TPC-E
    Not downloaded: EGen is distributed by the TPC only after accepting its
    license (see datasets/tpce/README.md).  ``--tpce`` prints the manual
    acquisition procedure and checks whether an EGen kit was placed in
    ``datasets/tpce/egen/``.

Examples::

    python scripts/download_datasets.py --site dba.stackexchange.com
    python scripts/download_datasets.py --site stackoverflow.com --tables Users Posts Votes Comments
    python scripts/download_datasets.py --tpce
"""

from __future__ import annotations

import argparse
import hashlib
import os
import json
import shutil
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SE_DIR = ROOT / "datasets" / "stackexchange"
RAW = SE_DIR / "raw"
ITEM = "https://archive.org/download/stackexchange/"
METADATA_URL = "https://archive.org/metadata/stackexchange"
SNAPSHOT = SE_DIR / "archive_org_metadata.snapshot.json"
SO_TABLES = ["Users", "Posts", "Comments", "Votes", "Badges", "PostLinks", "Tags", "PostHistory"]


def log(message: str) -> None:
    print(f"[download {time.strftime('%H:%M:%S')}] {message}", flush=True)


def load_metadata(refresh: bool) -> dict:
    if refresh or not SNAPSHOT.exists():
        try:
            with urllib.request.urlopen(METADATA_URL, timeout=60) as response:
                data = json.load(response)
            SNAPSHOT.write_text(json.dumps(data), encoding="utf-8")
            log("refreshed archive.org metadata")
        except (urllib.error.URLError, TimeoutError) as exc:
            if not SNAPSHOT.exists():
                raise SystemExit(f"cannot fetch {METADATA_URL}: {exc}")
            log(f"metadata refresh failed ({exc}); using committed snapshot")
    return json.loads(SNAPSHOT.read_text(encoding="utf-8"))


def file_digests(path: Path) -> tuple[str, str]:
    md5, sha1 = hashlib.md5(), hashlib.sha1()  # noqa: S324 - integrity, not security
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(8 << 20), b""):
            md5.update(chunk)
            sha1.update(chunk)
    return md5.hexdigest(), sha1.hexdigest()


def check_disk(target: Path, needed: int, factor: float) -> None:
    target.mkdir(parents=True, exist_ok=True)
    free = shutil.disk_usage(target).free
    required = int(needed * factor)
    log(f"disk: {free / 1e9:.1f} GB free, ~{required / 1e9:.1f} GB needed (download + extraction + import)")
    if free < required:
        raise SystemExit(
            f"insufficient disk space: {free / 1e9:.1f} GB free, need ~{required / 1e9:.1f} GB. "
            "Free space or choose a smaller site."
        )


def download(name: str, size: int, md5: str, sha1: str, retries: int = 8) -> Path:
    destination = RAW / name
    partial = destination.with_suffix(destination.suffix + ".part")
    if destination.exists():
        if destination.stat().st_size == size:
            log(f"{name}: present, verifying checksum")
            if file_digests(destination) == (md5, sha1):
                log(f"{name}: checksum OK (md5 {md5})")
                return destination
            log(f"{name}: checksum mismatch, re-downloading")
        else:
            log(f"{name}: present but {destination.stat().st_size:,} bytes instead of {size:,} "
                "(another dump version or incomplete); re-downloading")
        destination.unlink()
    lock = acquire_lock(partial)
    try:
        return _fetch(name, size, md5, sha1, retries, destination, partial)
    finally:
        lock.close()
        if os.name == "nt":
            Path(lock.name).unlink(missing_ok=True)


def acquire_lock(partial: Path):
    """Refuse to run two downloads of the same file at once (they would interleave writes).

    Windows: an open file cannot be deleted, so a lock still held by a running download makes
    unlink() fail.  Elsewhere: an advisory flock on the lock file.  A lock left by a process that
    died is removed.
    """
    path = partial.with_suffix(partial.suffix + ".lock")
    busy = f"another download of {partial.name} is still running; stop it (Task Manager: python.exe) or wait, then re-run"
    if os.name == "nt":
        if path.exists():
            try:
                path.unlink()
            except OSError:
                raise SystemExit(busy) from None
        try:
            return path.open("x")
        except FileExistsError:
            raise SystemExit(busy) from None
    import fcntl
    handle = path.open("a")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.close()
        raise SystemExit(busy) from None
    return handle


def _fetch(name: str, size: int, md5: str, sha1: str, retries: int, destination: Path, partial: Path) -> Path:
    for attempt in range(1, retries + 1):
        offset = partial.stat().st_size if partial.exists() else 0
        if offset > size:
            partial.unlink()
            offset = 0
        if offset == size:
            break
        request = urllib.request.Request(ITEM + name, headers={"User-Agent": "invariantguard-research-downloader"})
        if offset:
            request.add_header("Range", f"bytes={offset}-")
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                if offset and response.status != 206:
                    log(f"{name}: server ignored range request; restarting")
                    offset = 0
                    partial.unlink(missing_ok=True)
                mode = "ab" if offset else "wb"
                started, done, last = time.time(), offset, time.time()
                with partial.open(mode) as out:
                    for chunk in iter(lambda: response.read(4 << 20), b""):
                        out.write(chunk)
                        done += len(chunk)
                        if time.time() - last > 15:
                            rate = (done - offset) / max(1e-9, time.time() - started) / 1e6
                            log(f"{name}: {done / 1e6:,.0f}/{size / 1e6:,.0f} MB ({rate:.1f} MB/s)")
                            last = time.time()
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as exc:
            wait = min(60, 2 ** attempt)
            log(f"{name}: attempt {attempt} failed ({exc}); resuming in {wait}s")
            time.sleep(wait)
            continue
        if partial.stat().st_size == size:
            break
    else:
        raise SystemExit(f"{name}: download did not complete after {retries} attempts (resume by re-running)")
    log(f"{name}: verifying checksum")
    digests = file_digests(partial)
    if digests != (md5, sha1):
        raise SystemExit(f"{name}: checksum mismatch {digests} != {(md5, sha1)}; delete {partial} and retry")
    partial.replace(destination)  # replace(): also overwrites on Windows
    log(f"{name}: checksum OK (md5 {md5}, sha1 {sha1})")
    return destination


def stackexchange(site: str, tables: list[str] | None, refresh: bool, space_factor: float) -> list[Path]:
    metadata = load_metadata(refresh)
    files = {entry["name"]: entry for entry in metadata["files"]}
    if site == "stackoverflow.com":
        names = [f"stackoverflow.com-{t}.7z" for t in (tables or ["Users", "Posts", "Comments", "Votes", "PostLinks", "Tags", "Badges"])]
    else:
        names = [f"{site}.7z"]
    missing = [n for n in names if n not in files]
    if missing:
        raise SystemExit(f"not in the archive.org item: {missing}")
    total = sum(int(files[n]["size"]) for n in names)
    check_disk(RAW, total, space_factor)
    out = [download(n, int(files[n]["size"]), files[n]["md5"], files[n]["sha1"]) for n in names]
    manifest = {
        "source": ITEM,
        "license": "CC BY-SA (Stack Exchange Data Dump terms)",
        "site": site,
        "files": [{"name": n, "size": int(files[n]["size"]), "md5": files[n]["md5"], "sha1": files[n]["sha1"]} for n in names],
        "verified_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    (RAW / f"{site}.download_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return out


def tpce_status() -> int:
    egen = ROOT / "datasets" / "tpce" / "egen"
    print((ROOT / "datasets" / "tpce" / "README.md").read_text(encoding="utf-8").split("## Manual acquisition")[1].split("##")[0])
    found = sorted(p.name for p in egen.glob("*")) if egen.exists() else []
    print(f"EGen kit directory {egen}: {'contains ' + ', '.join(found) if found else 'EMPTY (manual download required)'}")
    return 0 if found else 3


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--site", default=None, help="Stack Exchange site, e.g. dba.stackexchange.com")
    parser.add_argument("--tables", nargs="*", default=None, help="stackoverflow.com tables to fetch")
    parser.add_argument("--refresh-metadata", action="store_true")
    parser.add_argument("--space-factor", type=float, default=8.0,
                        help="required free space as a multiple of the compressed size (default 8)")
    parser.add_argument("--tpce", action="store_true", help="show TPC-E acquisition status")
    args = parser.parse_args()
    if not args.site and not args.tpce:
        args.site = "dba.stackexchange.com"
    status = 0
    if args.site:
        stackexchange(args.site, args.tables, args.refresh_metadata, args.space_factor)
    if args.tpce:
        status = tpce_status()
    return status


if __name__ == "__main__":
    sys.exit(main())
