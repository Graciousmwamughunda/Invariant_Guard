"""Report integration of the count probe (tier 2; ``extensions/count_probe.py``, ``scripts/run_countprobe.py``)."""

from __future__ import annotations

import gzip
import json
import os
from pathlib import Path
from typing import Any

from invariantguard.extensions.count_probe import ProbeResult

SIDECARS = Path(__file__).resolve().parents[4] / "results/realdata/countprobe"
#: Time budget of the probe in the guard configuration ``all+probe``.  The sidecars are recorded with a
#: larger budget (scripts/run_countprobe.py, default 1000 ms) and the measured time of each probe is
#: kept; a probe that took longer than this budget counts as a timeout (trial run), exactly as if it
#: had been stopped at the budget.  The report also shows the decided share at other budgets.
DECISION_BUDGET_MS = float(os.environ.get("IG_PROBE_BUDGET_MS", "100"))


def attach(rows: list[dict[str, Any]], raw: Path) -> list[dict[str, Any]]:
    """Copy the probe results of ``raw``'s sidecar onto its oracle rows (``probe``)."""
    stem = raw.name.removesuffix(".gz").removesuffix(".jsonl")
    sidecar = SIDECARS / f"{stem}.jsonl.gz"
    if not sidecar.exists():
        return rows
    with gzip.open(sidecar, "rt", encoding="utf-8") as f:
        found = {(x.get("workload"), x["index"]): x for x in map(json.loads, f)}
    for r in rows:
        if r["kind"] == "oracle" and (r.get("workload"), r["index"]) in found:
            r["probe"] = found[(r.get("workload"), r["index"])]
    return rows


def verdict(probe: dict[str, Any], relation: str, threshold: int, op: str) -> str:
    """The probe's verdict on the evaluation's delta invariant (``harness.delta_invariant``)."""
    res = ProbeResult.from_json(probe)
    if res.seconds * 1000 > DECISION_BUDGET_MS:
        return "undecidable"  # over the budget: the trial run decides
    if op == "update" and res.status == "exact" and relation not in res.counts:
        return "undecidable"  # UPDATE grid cells are the target only; anything else is not ours to decide
    return res.verdict(relation, threshold)


def mismatches(rows: list[dict[str, Any]]) -> tuple[int, int, list[str]]:
    """(checked, mismatched, examples): every exact, uncapped probe count against the oracle's
    measured change (statements that committed only).  Capped counts are checked as lower bounds."""
    checked = bad = 0
    examples: list[str] = []
    for o in rows:
        if o["kind"] != "oracle" or "probe" not in o or not o.get("success"):
            continue
        res = ProbeResult.from_json(o["probe"])
        if res.status != "exact":
            continue
        op = o["op"]
        if op == "update":
            truth = {k: o.get("rowcount") or 0 for k in res.counts}
        elif op == "insert":
            truth = {k: v for k, v in (o.get("inserted") or {}).items()}
        else:
            truth = {k: v for k, v in (o.get("deleted") or {}).items()}
        rels = set(res.counts) | (set(truth) if res.complete and op != "update" else set())
        for rel in rels:
            n, t = res.counts.get(rel, 0), truth.get(rel, 0)
            if rel in res.capped or not res.complete:  # counting stopped: a lower bound
                ok = t >= n or res.upper_only
            elif res.upper_only:
                ok = n >= t
            else:
                ok = n == t
            checked += 1
            if not ok:
                bad += 1
                if len(examples) < 5:
                    examples.append(f"{o.get('workload')}#{o['index']} {rel}: probe {n}, oracle {t}")
    return checked, bad, examples
