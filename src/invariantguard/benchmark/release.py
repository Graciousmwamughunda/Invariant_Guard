from __future__ import annotations

import hashlib
import json
from pathlib import Path

from invariantguard.benchmark.schema import BenchmarkRecord
from invariantguard.benchmark.validate import validate_v2_release


def create_release(records: list[BenchmarkRecord], destination: str | Path) -> str:
    metadata = validate_v2_release(records)
    target = Path(destination)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        "".join(record.model_dump_json(exclude_none=False) + "\n" for record in records),
        encoding="utf-8",
    )
    target.with_suffix(".metadata.json").write_text(
        json.dumps(metadata, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return hashlib.sha256(target.read_bytes()).hexdigest()
