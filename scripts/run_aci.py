#!/usr/bin/env python3
"""E19: anytime certified interval (ACI) — certificate and count as one stage before the trial.

For every statement of every raw result file (template workload per dataset and every LLM-agent
run), starts from the certificate the main experiment recorded (``all`` configuration: certified
[L, U] per relation) and narrows it with the compiled capped count (``extensions/anytime_interval.py``),
recording the interval after each stage and when it was reached.  Writes sidecars
``results/realdata/aci/<raw stem>.jsonl.gz`` and the report ``results/reports/ACI_REPORT.md``:

* share of (statement, K) pairs decided without a trial run, for budgets of 5 ms to 1 s, next to the
  certificate alone and the count probe of E18 (if its sidecars exist), all including the
  certificate's own time;
* unsafe executions and false blocks against the oracle (must be 0 unsafe);
* every interval checked against the oracle's measured change (must contain it).

    python scripts/run_aci.py --datasets se-dba se-unix se-superuser
    python scripts/run_aci.py --report-only

Version 2 (literal-key rounds that reuse round 1 and skip decided relations) and its ablation:

    python scripts/run_aci.py --v2                       # full v2 on every dataset and LLM run
    python scripts/run_aci.py --ablation                 # component ablation, se-dba / se-superuser / se-unix
    python scripts/run_aci.py --v2 --report-only         # ACI_V2_REPORT.md and ACI_ABLATION.md

The ablation runs every configuration of ``CONFIGS`` on the same statements, interleaved per
statement in rotated order (so that no configuration always runs on a warm or cold cache), each
statement in its own REPEATABLE READ READ ONLY transaction.
"""

from __future__ import annotations

import argparse
import gzip
import json
import math
import statistics
import sys
import time
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

import psycopg  # noqa: E402

from invariantguard.experiments.research import analysis  # noqa: E402
from invariantguard.experiments.research.realdata import available  # noqa: E402
from invariantguard.experiments.research.run import admin_url  # noqa: E402
from invariantguard.extensions.anytime_interval import CONFIGS, INF, AciResult, AnytimeInterval, Stage, verdict  # noqa: E402
from invariantguard.extensions.count_probe import Catalog, CountProbe, ProbeResult  # noqa: E402
from run_pessbound import raw_files  # noqa: E402

OUT = ROOT / "results/realdata/aci"
PROBE = ROOT / "results/realdata/countprobe"
REPORT = ROOT / "results/reports/ACI_REPORT.md"
V2 = OUT / "v2"  # v2 sidecars: results/realdata/aci/v2/<config>/<stem>.jsonl.gz (v1 sidecars stay untouched)
V2_REPORT = ROOT / "results/reports/ACI_V2_REPORT.md"
ABLATION_REPORT = ROOT / "results/reports/ACI_ABLATION.md"
ABLATION_DATASETS = ("se-dba", "se-superuser", "se-unix")
PROBE_ONLY = "probe-only"  # the E18 count probe alone (no certificate), for --configs
# Ablation of ACI (template workload of each dataset).  Runs needed: full, no-certificate (counting
# alone) and probe-only (the E18 count probe alone); "without count-based refinement" is the recorded
# certificate alone and "independent certificate/probe evaluation" combines the certificate with the
# probe-only run, so neither needs a run of its own.
ABLATION_CONFIGS = ["full", "no-certificate", PROBE_ONLY]
COMPONENTS = [("Full ACI", "complete proposed method"),
              ("Without certificate", "measure the certificate's contribution"),
              ("Without count-based refinement", "measure counting's contribution"),
              ("Independent certificate/probe evaluation", "measure the benefit of coordinated refinement")]
ABLATION_BUDGETS = (5, 10, 25, 50, 100, 250, 1000)
KS = (0, 1, 10, 100, 1000)
BUDGETS = (5, 10, 25, 50, 100, 250, 1000)


def stem_of(raw: Path) -> str:
    return raw.name.removesuffix(".gz").removesuffix(".jsonl")


def load(raw: Path):
    """Oracle rows, the `all` decision grid and the certificate per statement."""
    rows = analysis.read_rows([raw])
    oracle = {(r.get("workload"), r["index"]): r for r in rows if r["kind"] == "oracle"}
    grid: dict[tuple, list[dict]] = defaultdict(list)
    for r in rows:
        if r["kind"] == "decision" and r["ablation"] == "all":
            grid[(r.get("workload"), r["index"])].append(r)
    cert: dict[tuple, dict] = {}
    cert_ms: dict[tuple, float] = {}
    for r in rows:
        if r["kind"] == "bound" and r["ablation"] == "all":
            key = (r.get("workload"), r["index"])
            up = r.get("per_relation_upper") or {} if r.get("certified") else {}
            lo = r.get("per_relation_lower") or {} if r.get("lower_certified") else {}
            cert[key] = {rel: (lo.get(rel, 0), up.get(rel, INF)) for rel in set(up) | set(lo)}
            cert_ms[key] = (r["bound_seconds"] + r["compile_seconds"] + r["watermark_check_seconds"]) * 1000
    return oracle, grid, cert, cert_ms


def run(args) -> None:
    admin = admin_url()
    for raw, dataset in raw_files():
        if args.datasets and dataset not in args.datasets:
            continue
        stem = stem_of(raw)
        sidecar = OUT / f"{stem}.jsonl.gz"
        if sidecar.exists() and not args.force:
            print(f"[E19] {stem}: done earlier", flush=True)
            continue
        url = available(admin, dataset)
        if url is None or not raw.exists():
            print(f"[E19] {stem}: database or raw file missing; skipped", flush=True)
            continue
        oracle, grid, cert, cert_ms = load(raw)
        records, started = [], time.perf_counter()
        with psycopg.connect(url) as c:
            catalog = Catalog(c)
            c.rollback()
            aci = AnytimeInterval(c, catalog, caps=tuple(args.caps), budget_ms=args.budget_ms)
            for key, o in oracle.items():
                rels = sorted({g["relation"] for g in grid.get(key, [])})
                if not rels:
                    continue
                c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
                res = aci.decide(o.get("sql_full") or o["sql"], cert.get(key, {}), rels, KS, cert_ms.get(key, 0.0))
                c.rollback()
                records.append({"workload": key[0], "index": key[1], **res.to_json()})
        OUT.mkdir(parents=True, exist_ok=True)
        tmp = sidecar.with_name(sidecar.name + ".part")
        with gzip.open(tmp, "wt", encoding="utf-8") as f:
            for rec in records:
                f.write(json.dumps(rec) + "\n")
        tmp.replace(sidecar)
        final = [r["stages"][-1]["ms"] for r in records]
        print(f"[E19] {stem}: {len(records)} statements, final-stage ms p50 {statistics.median(final):.1f}, "
              f"{time.perf_counter() - started:.1f}s", flush=True)


def statement_outcomes(grid, decide_rel):
    """(K, statement) -> (outcome, violating) with outcome execute / block / trial.
    ``decide_rel(key, relation, K)`` -> verdict."""
    out = {}
    for key, checks in grid.items():
        for k in KS:
            cs = [g for g in checks if g["threshold"] == k and g["oracle_success"]]
            if not cs:
                continue
            vs = [decide_rel(key, g["relation"], k) for g in cs]
            outcome = "block" if "violated" in vs else "execute" if all(v == "satisfied" for v in vs) else "trial"
            out[(key, k)] = (outcome, any(g["truth_violated"] for g in cs))
    return out


def summarise(outcomes) -> dict:
    n = len(outcomes) or 1
    c = defaultdict(int)
    for outcome, violating in outcomes.values():
        c[outcome] += 1
        c["unsafe"] += outcome == "execute" and violating
        c["false_block"] += outcome == "block" and not violating
    return {"decided": (c["execute"] + c["block"]) / n, "unsafe": c["unsafe"], "false_block": c["false_block"],
            "n": len(outcomes)}


def truth_of(o: dict, rel: str) -> int:
    if o["op"] == "update":
        return o.get("rowcount") or 0
    if o["op"] == "insert":
        return (o.get("inserted") or {}).get(rel, 0)
    return (o.get("deleted") or {}).get(rel, 0)


def report() -> Path:
    lines = ["# E19 — anytime certified interval (certificate + count in one stage)", "",
             "Generated by `scripts/run_aci.py`.  One interval per relation, narrowed by the certificate and "
             "then by capped counting rounds (11, 1,001 rows; one compiled query per round), decides every "
             "limit K as soon as `U ≤ K` (execute) or `L > K` (block); otherwise the trial run.  Shares are of "
             "(statement, K) pairs the oracle executed; every time includes the certificate's own time.", "",
             "| workload | pairs | certificate only | " + " | ".join(f"ACI ≤ {b} ms" for b in BUDGETS)
             + " | probe (E18) ≤ 25 / 100 ms | unsafe (ACI) | false blocks (ACI) | intervals vs oracle (violations) "
               "| ACI ms p50 / p95 | queries p50 |",
             "|---|---|---|" + "---|" * len(BUDGETS) + "---|---|---|---|---|---|"]
    summary = {}
    for raw, _ds in raw_files():
        stem = stem_of(raw)
        sidecar = OUT / f"{stem}.jsonl.gz"
        if not sidecar.exists() or not raw.exists():
            continue
        oracle, grid, cert, cert_ms = load(raw)
        with gzip.open(sidecar, "rt", encoding="utf-8") as f:
            res = {(x["workload"], x["index"]): AciResult.from_json(x) for x in map(json.loads, f)}
        empty = AciResult()

        def at(budget):
            def decide(key, rel, k):
                r = res.get(key, empty)
                lo, hi = r.interval(rel, budget)
                return verdict(lo, hi, k)
            return decide

        cert_only = summarise(statement_outcomes(grid, lambda key, rel, k: verdict(
            *cert.get(key, {}).get(rel, (0, INF)), k)))
        curve = {b: summarise(statement_outcomes(grid, at(b))) for b in BUDGETS}
        probe_cells = "—"
        psc = PROBE / f"{stem}.jsonl.gz"
        if psc.exists():
            with gzip.open(psc, "rt", encoding="utf-8") as f:
                probe = {(x.get("workload"), x["index"]): x for x in map(json.loads, f)}
            cells = []
            for b in (25, 100):
                def pdecide(key, rel, k, b=b):
                    v = verdict(*cert.get(key, {}).get(rel, (0, INF)), k)
                    if v != "undecidable" or key not in probe:
                        return v
                    p = probe[key]
                    if cert_ms.get(key, 0) + p["seconds"] * 1000 > b:
                        return "undecidable"
                    return ProbeResult.from_json(p).verdict(rel, k)
                cells.append(f"{100 * summarise(statement_outcomes(grid, pdecide))['decided']:.1f}%")
            probe_cells = " / ".join(cells)
        # soundness: every stage's interval contains the oracle's measured change
        checked = bad = 0
        for key, r in res.items():
            o = oracle.get(key)
            if not o or not o.get("success"):
                continue
            for st in r.stages:
                for rel in st.lower:
                    a = truth_of(o, rel)
                    checked += 1
                    bad += not (st.lower[rel] <= a <= st.upper[rel])
        final = [r.stages[-1].ms for r in res.values()]
        queries = [r.queries for r in res.values()]
        unsafe = max(curve[b]["unsafe"] for b in BUDGETS)
        fb = max(curve[b]["false_block"] for b in BUDGETS)
        q = lambda v, p: sorted(v)[min(len(v) - 1, int(p * len(v)))] if v else math.nan  # noqa: E731
        name = stem.removeprefix("llm-").replace("--", " / ")
        summary[name] = {"cert": cert_only["decided"], **{f"aci_{b}": curve[b]["decided"] for b in BUDGETS},
                         "unsafe": unsafe, "false_block": fb, "checked": checked, "violations": bad}
        lines.append(f"| {name} | {cert_only['n']} | {100 * cert_only['decided']:.1f}% | "
                     + " | ".join(f"{100 * curve[b]['decided']:.1f}%" for b in BUDGETS)
                     + f" | {probe_cells} | {unsafe} | {fb} | {checked:,} ({bad}) | "
                       f"{q(final, .5):.1f} / {q(final, .95):.1f} | {q(queries, .5)} |")
    lines += ["", "*unsafe* and *false blocks* are the maximum over the budgets.  *intervals vs oracle*: every "
              "interval of every stage must contain the oracle's measured change (violations must be 0).", ""]
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    (OUT / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    return REPORT


def sidecar_v2(config: str, stem: str, root: Path | None = None) -> Path:
    return (root or V2) / config / f"{stem}.jsonl.gz"


def _write(path: Path, records: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".part")
    with gzip.open(tmp, "wt", encoding="utf-8") as f:
        for rec in records:
            f.write(json.dumps(rec) + "\n")
    tmp.replace(path)


def probe_as_interval(p: ProbeResult, relations: list[str]) -> AciResult:
    """The count probe's answer as one interval stage (same verdicts as ``ProbeResult.verdict``)."""
    out = AciResult(status="ok" if p.status == "exact" else p.status, reason=p.reason, queries=p.queries)
    if p.status != "exact":
        return out  # refused / timed out: nothing decided (trial run)
    lower, upper = {}, {}
    for r in relations:
        if r in p.capped:
            lower[r], upper[r] = (0.0 if p.upper_only else float(p.counts[r])), INF
        elif not p.complete:
            lower[r], upper[r] = 0.0, INF
        else:
            n = float(p.counts.get(r, 0))
            lower[r], upper[r] = (0.0 if p.upper_only else n), n
    out.stages.append(Stage(p.seconds * 1000, lower, upper, "probe"))
    return out


def run_v2(args, configs: list[str], datasets, root: Path | None = None, offset: int = 0, select=None,
           tag: str = "E19v2") -> None:
    """Every configuration in ``configs`` on every statement, interleaved per statement (rotation
    shifted by ``offset``).  ``select(stem, dataset)`` restricts the workloads."""
    admin = admin_url()
    for raw, dataset in raw_files():
        if datasets and dataset not in datasets:
            continue
        stem = stem_of(raw)
        if getattr(args, "templates_only", False) and stem != dataset:
            continue  # the ablation runs on the template workload of each dataset
        if select is not None and not select(stem, dataset):
            continue
        todo = [c for c in configs if args.force or not sidecar_v2(c, stem, root).exists()]
        if not todo:
            print(f"[{tag}] {stem}: done earlier", flush=True)
            continue
        url = available(admin, dataset)
        if url is None or not raw.exists():
            print(f"[{tag}] {stem}: database or raw file missing; skipped", flush=True)
            continue
        oracle, grid, cert, cert_ms = load(raw)
        records = {c: [] for c in todo}
        started = time.perf_counter()
        with psycopg.connect(url) as c:
            catalog = Catalog(c)
            c.rollback()
            engines = {cfg: AnytimeInterval.configured(c, catalog, cfg, caps=tuple(args.caps), budget_ms=args.budget_ms)
                       for cfg in todo if cfg != PROBE_ONLY}
            probe = CountProbe(c, catalog, cap=max(args.caps), budget_ms=args.budget_ms)
            for i, (key, o) in enumerate(oracle.items()):
                rels = sorted({g["relation"] for g in grid.get(key, [])})
                if not rels:
                    continue
                r = (i + offset) % len(todo)
                order = todo[r:] + todo[:r]  # rotated: fair cache order
                for cfg in order:
                    c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
                    sql = o.get("sql_full") or o["sql"]
                    if cfg == PROBE_ONLY:
                        res = probe_as_interval(probe.probe(sql), rels)
                    else:
                        res = engines[cfg].decide(sql, cert.get(key, {}), rels, KS, cert_ms.get(key, 0.0))
                    c.rollback()
                    records[cfg].append({"workload": key[0], "index": key[1], **res.to_json()})
        for cfg, recs in records.items():
            _write(sidecar_v2(cfg, stem, root), recs)
        print(f"[{tag}] {stem}: {len(oracle)} statements x {len(todo)} configurations "
              f"({', '.join(todo)}), {time.perf_counter() - started:.1f}s", flush=True)


def _load_results(path: Path) -> dict:
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return {(x["workload"], x["index"]): AciResult.from_json(x) for x in map(json.loads, f)}


def _curve(grid, res, budgets) -> dict:
    empty = AciResult()

    def at(budget):
        def decide(key, rel, k):
            lo, hi = res.get(key, empty).interval(rel, budget)
            return verdict(lo, hi, k)
        return decide
    return {b: summarise(statement_outcomes(grid, at(b))) for b in budgets}


def _check(oracle, res) -> tuple[int, int]:
    checked = bad = 0
    for key, r in res.items():
        o = oracle.get(key)
        if not o or not o.get("success"):
            continue
        for st in r.stages:
            for rel in st.lower:
                a = truth_of(o, rel)
                checked += 1
                bad += not (st.lower[rel] <= a <= st.upper[rel])
    return checked, bad


def _q(v, p):
    return sorted(v)[min(len(v) - 1, int(p * len(v)))] if v else math.nan


def report_v2() -> list[Path]:
    """ACI_V2_REPORT.md (full v2 next to v1 and the probe) and ACI_ABLATION.md (if ablation sidecars exist)."""
    written = []
    lines = ["# E19 v2 — anytime certified interval, literal-key rounds", "",
             "Generated by `scripts/run_aci.py --v2`.  Round 1 is the compiled capped count (cap 11); round 2 "
             "counts with the literal keys found so far, reuses round 1 and skips relations whose limits are all "
             "decided.  Shares are of (statement, K) pairs the oracle executed; every time includes the "
             "certificate's own time.  *v1* is the E19 run (`results/realdata/aci/<stem>.jsonl.gz`) if present.", "",
             "| workload | pairs | certificate only | " + " | ".join(f"v2 ≤ {b} ms" for b in BUDGETS)
             + " | v1 ≤ 25 / 100 ms | probe (E18) ≤ 25 / 100 ms | unsafe | false blocks | intervals (violations) "
               "| ms p50 / p95 | queries p50 |",
             "|---|---|---|" + "---|" * len(BUDGETS) + "---|---|---|---|---|---|---|"]
    summary, any_row = {}, False
    for raw, _ds in raw_files():
        stem = stem_of(raw)
        path = sidecar_v2("full", stem)
        if not path.exists() or not raw.exists():
            continue
        any_row = True
        oracle, grid, cert, cert_ms = load(raw)
        res = _load_results(path)
        cert_only = summarise(statement_outcomes(grid, lambda key, rel, k: verdict(
            *cert.get(key, {}).get(rel, (0, INF)), k)))
        curve = _curve(grid, res, BUDGETS)
        v1 = "—"
        if (OUT / f"{stem}.jsonl.gz").exists():
            c1 = _curve(grid, _load_results(OUT / f"{stem}.jsonl.gz"), (25, 100))
            v1 = f"{100 * c1[25]['decided']:.1f}% / {100 * c1[100]['decided']:.1f}%"
        probe_cells = "—"
        psc = PROBE / f"{stem}.jsonl.gz"
        if psc.exists():
            with gzip.open(psc, "rt", encoding="utf-8") as f:
                probe = {(x.get("workload"), x["index"]): x for x in map(json.loads, f)}
            cells = []
            for b in (25, 100):
                def pdecide(key, rel, k, b=b):
                    v = verdict(*cert.get(key, {}).get(rel, (0, INF)), k)
                    if v != "undecidable" or key not in probe:
                        return v
                    p = probe[key]
                    if cert_ms.get(key, 0) + p["seconds"] * 1000 > b:
                        return "undecidable"
                    return ProbeResult.from_json(p).verdict(rel, k)
                cells.append(f"{100 * summarise(statement_outcomes(grid, pdecide))['decided']:.1f}%")
            probe_cells = " / ".join(cells)
        checked, bad = _check(oracle, res)
        final = [r.stages[-1].ms for r in res.values()]
        queries = [r.queries for r in res.values()]
        unsafe = max(curve[b]["unsafe"] for b in BUDGETS)
        fb = max(curve[b]["false_block"] for b in BUDGETS)
        name = stem.removeprefix("llm-").replace("--", " / ")
        summary[name] = {"cert": cert_only["decided"], **{f"v2_{b}": curve[b]["decided"] for b in BUDGETS},
                         "unsafe": unsafe, "false_block": fb, "checked": checked, "violations": bad}
        lines.append(f"| {name} | {cert_only['n']} | {100 * cert_only['decided']:.1f}% | "
                     + " | ".join(f"{100 * curve[b]['decided']:.1f}%" for b in BUDGETS)
                     + f" | {v1} | {probe_cells} | {unsafe} | {fb} | {checked:,} ({bad}) | "
                       f"{_q(final, .5):.1f} / {_q(final, .95):.1f} | {_q(queries, .5)} |")
    if any_row:
        lines += ["", "*unsafe* and *false blocks* are the maximum over the budgets (unsafe must be 0).  "
                  "*intervals*: every interval of every stage must contain the oracle's measured change.", ""]
        V2_REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
        V2.mkdir(parents=True, exist_ok=True)
        (V2 / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
        written.append(V2_REPORT)
    ablation = report_ablation()
    if ablation:
        written += ablation
    return written


CERT_ONLY = "certificate-only"


def _cert_results(oracle, cert, cert_ms) -> dict:
    """The certificate alone as an interval stage at its own time."""
    return {key: AciResult(stages=[Stage(cert_ms.get(key, 0.0), {r: v[0] for r, v in cert.get(key, {}).items()},
                                         {r: v[1] for r, v in cert.get(key, {}).items()}, "certificate")])
            for key in oracle}


def _decided(grid, decide_at, budgets) -> dict:
    return {b: summarise(statement_outcomes(grid, decide_at(b))) for b in budgets}


def _interval_decider(res, rule=verdict):
    empty = AciResult()

    def at(budget):
        def decide(key, rel, k):
            return rule(*res.get(key, empty).interval(rel, budget), k)
        return decide
    return at


def _component_variants(oracle, grid, cert, cert_ms, stem, root: Path | None = None):
    """Decision functions of the ablation configurations for one workload (own closure per call)."""
    full = _load_results(sidecar_v2("full", stem, root))
    count = _load_results(sidecar_v2("no-certificate", stem, root))
    probe = _load_results(sidecar_v2(PROBE_ONLY, stem, root))
    empty = AciResult()

    def cert_v(key, rel, k):
        return verdict(*cert.get(key, {}).get(rel, (0, INF)), k)

    def cert_at(b):
        return lambda key, rel, k: cert_v(key, rel, k) if cert_ms.get(key, 0.0) <= b else "undecidable"

    def independent_at(b):
        # certificate, then (if it left a pair open) the count probe on its own: a pair is decided when
        # either decides it alone; the probe does not use the certificate's bounds (no shared interval,
        # no skipping of relations or smaller caps, no stopping when only the combination decides)
        def decide(key, rel, k):
            c0 = cert_ms.get(key, 0.0)
            if c0 > b:
                return "undecidable"
            v = cert_v(key, rel, k)
            if v != "undecidable":
                return v
            return verdict(*probe.get(key, empty).interval(rel, b - c0), k)
        return decide

    def cert_all_decided(key):
        return all(cert_v(key, g["relation"], g["threshold"]) != "undecidable" for g in grid.get(key, []))

    variants = {
        "Full ACI": (_interval_decider(full), [r.stages[-1].ms for r in full.values()], _check(oracle, full)),
        "Without certificate": (_interval_decider(count), [r.stages[-1].ms for r in count.values()],
                                _check(oracle, count)),
        "Without count-based refinement": (cert_at, [cert_ms.get(k, 0.0) for k in oracle],
                                           _check(oracle, _cert_results(oracle, cert, cert_ms))),
        "Independent certificate/probe evaluation": (
            independent_at,
            [cert_ms.get(k, 0.0) + (0 if cert_all_decided(k) or not probe.get(k, empty).stages
                                    else probe[k].stages[-1].ms) for k in oracle],
            tuple(a + b for a, b in zip(_check(oracle, probe), _check(oracle, _cert_results(oracle, cert, cert_ms))))),
    }
    return variants


def report_ablation() -> list[Path]:
    """Component ablation on the template workload of each dataset that ran every configuration."""
    per: dict[str, dict] = {}
    pooled = {label: {"dec": {}, "ms": [], "checked": 0, "bad": 0} for label, _ in COMPONENTS}
    for raw, dataset in raw_files():
        stem = stem_of(raw)
        if stem != dataset or not raw.exists() or not all(sidecar_v2(c, stem).exists() for c in ABLATION_CONFIGS):
            continue
        oracle, grid, cert, cert_ms = load(raw)
        variants = _component_variants(oracle, grid, cert, cert_ms, stem)
        per[dataset] = {}
        for label, (decide_at, ms, (checked, bad)) in variants.items():
            per[dataset][label] = {"curve": _decided(grid, decide_at, ABLATION_BUDGETS), "ms": ms,
                                   "checked": checked, "bad": bad}
            x = pooled[label]
            x["dec"][stem] = (decide_at, grid)
            x["ms"] += ms
            x["checked"] += checked
            x["bad"] += bad
    if not per:
        return []

    def pooled_curve(label):
        out = {}
        for b in ABLATION_BUDGETS:
            outcomes = {}
            for stem, (decide_at, grid) in pooled[label]["dec"].items():
                outcomes.update({(stem, *kk): v for kk, v in statement_outcomes(grid, decide_at(b)).items()})
            out[b] = summarise(outcomes)
        return out
    curves = {label: pooled_curve(label) for label, _ in COMPONENTS}

    head = (" | ".join(f"≤ {b} ms" for b in ABLATION_BUDGETS)
            + " | Δ vs full at 25 ms | Δ vs full at 100 ms | unsafe | false blocks | ms p50 / p95 | intervals (violations) |")
    sep = "---|" * (len(ABLATION_BUDGETS) + 6)

    def cells(curve, ref, ms, checked, bad, is_full):
        d = ("— | — |" if is_full else
             f"{100 * (curve[25]['decided'] - ref[25]['decided']):+.1f} | "
             f"{100 * (curve[100]['decided'] - ref[100]['decided']):+.1f} |")
        return (" | ".join(f"{100 * curve[b]['decided']:.1f}%" for b in ABLATION_BUDGETS) + " | " + d
                + f" {max(curve[b]['unsafe'] for b in ABLATION_BUDGETS)}"
                + f" | {max(curve[b]['false_block'] for b in ABLATION_BUDGETS)}"
                + f" | {_q(ms, .5):.1f} / {_q(ms, .95):.0f} | {checked:,} ({bad}) |")

    lines = ["# E19 ablation — anytime certified interval", "",
             "Generated by `scripts/run_aci.py --ablation`.  Does each part of ACI contribute to its decision "
             "efficiency while preserving safety?", "",
             f"Workloads: the template workload of {', '.join(per)} (same statements, thresholds K ∈ "
             "{0, 1, 10, 100, 1000}, oracle and budgets as the main experiment).  *decided ≤ b ms*: share of "
             "(statement, K) pairs the oracle executed that are decided (execute or block) without a trial run "
             "within b ms, certificate time included where the certificate is used.  *Δ vs full*: percentage "
             "points relative to Full ACI (negative = what the removed part contributes).  *unsafe* (must be 0) "
             "and *false blocks*: maximum over the budgets.  *ms*: time to the last stage, p50 / p95.  "
             "*intervals*: interval stages checked against the oracle's measured change (violations must be 0).",
             "", "| ablation | purpose |", "|---|---|", *[f"| {label} | {what} |" for label, what in COMPONENTS], "",
             "* **Full ACI**: one interval per relation, started from the certificate and narrowed by the "
             "capped counting rounds, which use what is already decided (skip decided relations, smaller caps) "
             "and stop as soon as every limit is decided (run `full`).",
             "* **Without certificate**: starts from [0, ∞); the counting rounds alone (run `no-certificate`).",
             "* **Without count-based refinement**: the certificate interval alone; nothing is counted.",
             "* **Independent certificate/probe evaluation**: the certificate, then the E18 count probe on its own "
             "for statements the certificate left open (run `probe-only`); a pair is decided when either decides "
             "it alone.  No shared interval: the probe does not use the certificate's bounds.  This is the "
             "three-stage pipeline (certificate, probe, trial) that ACI replaces.",
             "",
             "## Pooled over the datasets", "", "| configuration | " + head, "|---|" + sep]
    for label, _ in COMPONENTS:
        x = pooled[label]
        lines.append(f"| {label} | " + cells(curves[label], curves["Full ACI"], x["ms"], x["checked"], x["bad"],
                                               label == "Full ACI"))
    lines += ["", "## Per dataset", "", "| dataset | configuration | " + head, "|---|---|" + sep]
    for dataset, rows in per.items():
        for label, _ in COMPONENTS:
            x = rows[label]
            lines.append(f"| {dataset} | {label} | " + cells(x["curve"], rows["Full ACI"]["curve"], x["ms"],
                                                             x["checked"], x["bad"], label == "Full ACI"))
    lines.append("")
    ABLATION_REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    V2.mkdir(parents=True, exist_ok=True)
    (V2 / "ablation.json").write_text(json.dumps({
        "pooled": {label: {str(b): curves[label][b]["decided"] for b in ABLATION_BUDGETS} for label, _ in COMPONENTS},
        "per_dataset": {d: {label: {str(b): rows[label]["curve"][b]["decided"] for b in ABLATION_BUDGETS}
                            for label, _ in COMPONENTS} for d, rows in per.items()},
        "unsafe": {label: max(curves[label][b]["unsafe"] for b in ABLATION_BUDGETS) for label, _ in COMPONENTS},
    }, indent=1), encoding="utf-8")
    out = [ABLATION_REPORT]
    fig = _ablation_figure(curves, list(per), "aci_ablation.png", "Full ACI")
    if fig:
        out.append(fig)
    return out


def _ablation_figure(curves: dict, datasets, filename: str, highlight: str) -> Path | None:
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return None
    path = ROOT / "results/reports/figures" / filename
    path.parent.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(figsize=(6.4, 3.8))
    colors = ["#1f3a93", "#c0392b", "#d68910", "#7d3c98", "#138d75", "#5d6d7e", "#a04000"]
    for (name, curve), col in zip(curves.items(), colors):
        ys = [100 * curve[b]["decided"] for b in ABLATION_BUDGETS]
        ax.plot(ABLATION_BUDGETS, ys, marker="o", ms=3.5, lw=2.6 if name == highlight else 1.4, color=col, label=name)
    ax.set_xscale("log")
    ax.set_xticks(ABLATION_BUDGETS)
    ax.set_xticklabels([str(b) for b in ABLATION_BUDGETS])
    ax.set_xlabel("decision budget (ms, log scale)")
    ax.set_ylabel("pairs decided without trial (%)")
    ax.set_ylim(0, 100)
    ax.grid(True, axis="y", color="#e5e5e5", lw=0.8)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.legend(frameon=False, fontsize=8, loc="lower right")
    ax.set_title(f"ACI v2 ablation ({', '.join(datasets)})", fontsize=10)
    fig.tight_layout()
    fig.savefig(path, dpi=200)
    plt.close(fig)
    return path


# --------------------------------------------------------------------------- stability
STABILITY = V2 / "stability"  # results/realdata/aci/v2/stability/rep<r>/<configuration>/<stem>.jsonl.gz
STABILITY_REPORT = ROOT / "results/reports/ACI_STABILITY.md"
STABILITY_DATASETS = ("se-dba", "se-superuser", "se-unix", "imdb")
STABILITY_MODELS = ("template", "14b", "32b")


def model_of(stem: str, dataset: str) -> str:
    """'template' for a dataset's template workload, else the model size of an LLM run (e.g. '14b')."""
    if stem == dataset:
        return "template"
    import re
    m = re.search(r"-(\d+(?:\.\d+)?b)-", stem)
    return m.group(1) if m else "llm"


def run_stability(args) -> None:
    """``--repeat`` independent passes; each runs every ablation configuration (into its own folder),
    interleaved per statement with a different rotation per pass."""
    datasets = args.datasets or list(STABILITY_DATASETS)
    models = set(args.models or STABILITY_MODELS)

    def select(stem, dataset):
        return model_of(stem, dataset) in models
    for r in range(1, args.repeat + 1):
        print(f"[stability] repetition {r} of {args.repeat}", flush=True)
        run_v2(args, ABLATION_CONFIGS, datasets, root=STABILITY / f"rep{r}", offset=r - 1, select=select,
               tag=f"stability rep{r}")


def _mean_sd(values):
    values = [v for v in values if v == v]
    if not values:
        return math.nan, math.nan
    m = statistics.fmean(values)
    return m, (statistics.stdev(values) if len(values) > 1 else 0.0)


def report_stability() -> list[Path]:
    reps = sorted((p for p in STABILITY.glob("rep*") if p.is_dir()), key=lambda p: int(p.name[3:]))
    if not reps:
        return []
    labels = [label for label, _ in COMPONENTS]
    # per repetition, per workload: decision functions, grid, ms, checks
    data: dict[int, dict[str, dict]] = {}
    meta: dict[str, tuple[str, str]] = {}  # stem -> (dataset, model)
    for raw, dataset in raw_files():
        stem = stem_of(raw)
        if not raw.exists() or not all(sidecar_v2(c, stem, rp).exists() for rp in reps for c in ABLATION_CONFIGS):
            continue  # only workloads that finished every repetition
        oracle, grid, cert, cert_ms = load(raw)
        meta[stem] = (dataset, model_of(stem, dataset))
        for i, rp in enumerate(reps):
            data.setdefault(i, {})[stem] = {"grid": grid, "v": _component_variants(oracle, grid, cert, cert_ms, stem, rp)}
    if not meta:
        return []

    def pooled(i, stems, label):
        out = {}
        for b in ABLATION_BUDGETS:
            outcomes = {}
            for stem in stems:
                decide_at = data[i][stem]["v"][label][0]
                outcomes.update({(stem, *kk): v for kk, v in
                                 statement_outcomes(data[i][stem]["grid"], decide_at(b)).items()})
            out[b] = summarise(outcomes)
        return out

    def stats(stems):
        """label -> {"curve": {b: (mean, sd)}, "delta": {b: (mean, sd)}, "unsafe", "fb", "bad", "checked",
        "p50", "p95", "per_rep": {b: [..]}}"""
        res = {}
        per = {label: [pooled(i, stems, label) for i in range(len(reps))] for label in labels}
        for label in labels:
            curves = per[label]
            ms_p50, ms_p95, checked, bad = [], [], 0, 0
            for i in range(len(reps)):
                ms = [m for stem in stems for m in data[i][stem]["v"][label][1]]
                ms_p50.append(_q(ms, .5))
                ms_p95.append(_q(ms, .95))
                checked += sum(data[i][stem]["v"][label][2][0] for stem in stems)
                bad += sum(data[i][stem]["v"][label][2][1] for stem in stems)
            res[label] = {
                "curve": {b: _mean_sd([c[b]["decided"] * 100 for c in curves]) for b in ABLATION_BUDGETS},
                "delta": {b: _mean_sd([(c[b]["decided"] - f[b]["decided"]) * 100
                                       for c, f in zip(curves, per["Full ACI"])]) for b in ABLATION_BUDGETS},
                "per_rep": {b: [round(c[b]["decided"] * 100, 2) for c in curves] for b in ABLATION_BUDGETS},
                "unsafe": sum(max(c[b]["unsafe"] for b in ABLATION_BUDGETS) for c in curves),
                "fb": sum(max(c[b]["false_block"] for b in ABLATION_BUDGETS) for c in curves),
                "checked": checked, "bad": bad,
                "p50": _mean_sd(ms_p50)[0], "p95": _mean_sd(ms_p95)[0]}
        return res

    def pm(x):
        return f"{x[0]:.1f} ± {x[1]:.1f}"

    groups: dict[str, list[str]] = defaultdict(list)
    for stem, (dataset, model) in meta.items():
        groups[f"{dataset}, {model}"].append(stem)
        groups[f"all datasets, {model}"].append(stem)
    groups["all workloads"] = list(meta)
    order = sorted(groups, key=lambda g: (g.startswith("all"), g))
    show_b = (10, 25, 100, 250)
    lines = ["# E19 stability — ACI ablation repeated", "",
             f"Generated by `scripts/run_aci.py --stability`.  {len(reps)} repetitions; in each one every "
             "configuration (full, no-certificate, probe-only) ran fresh on every statement, interleaved per "
             "statement with the rotation shifted by one per repetition.  Cells: mean ± standard deviation over "
             "the repetitions of the share (%) of (statement, K) pairs decided without a trial run within the "
             "budget; *Δ vs full*: the same, paired per repetition (configuration minus Full ACI, percentage "
             "points).  *unsafe* and *false blocks*: summed over the repetitions (maximum over budgets in each); "
             "*intervals*: interval stages checked against the oracle over all repetitions (violations must be 0); "
             "*ms*: p50 / p95 of the time to the last stage, mean over repetitions.", "",
             "Workloads: " + ", ".join(f"{s} ({d}, {m})" for s, (d, m) in sorted(meta.items())) + ".", ""]
    summary = {}
    for g in order:
        st = stats(groups[g])
        summary[g] = {label: {"curve": {str(b): st[label]["curve"][b] for b in ABLATION_BUDGETS},
                              "delta": {str(b): st[label]["delta"][b] for b in ABLATION_BUDGETS},
                              "per_rep": {str(b): st[label]["per_rep"][b] for b in ABLATION_BUDGETS},
                              "unsafe": st[label]["unsafe"], "violations": st[label]["bad"]} for label in labels}
        lines += [f"## {g} ({len(groups[g])} workload{'s' if len(groups[g]) > 1 else ''})", "",
                  "| configuration | " + " | ".join(f"≤ {b} ms" for b in show_b)
                  + " | Δ vs full at 25 ms | Δ vs full at 100 ms | unsafe | false blocks | ms p50 / p95 | intervals (violations) |",
                  "|---|" + "---|" * (len(show_b) + 6)]
        for label in labels:
            x = st[label]
            d = "— | —" if label == "Full ACI" else f"{pm(x['delta'][25])} | {pm(x['delta'][100])}"
            lines.append(f"| {label} | " + " | ".join(pm(x["curve"][b]) for b in show_b)
                         + f" | {d} | {x['unsafe']} | {x['fb']} | {x['p50']:.1f} / {x['p95']:.0f} | "
                           f"{x['checked']:,} ({x['bad']}) |")
        lines += ["", "Per repetition (≤ 25 ms / ≤ 100 ms): " + "; ".join(
            f"{label}: " + ", ".join(f"{a:.1f}/{b:.1f}" for a, b in zip(st[label]["per_rep"][25], st[label]["per_rep"][100]))
            for label in labels), ""]
    STABILITY_REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    STABILITY.mkdir(parents=True, exist_ok=True)
    (STABILITY / "stability.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    out = [STABILITY_REPORT]
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        allw = summary["all workloads"]
        path = ROOT / "results/reports/figures/aci_stability.png"
        path.parent.mkdir(parents=True, exist_ok=True)
        fig, ax = plt.subplots(figsize=(6.4, 3.8))
        for label, col in zip(labels, ["#1f3a93", "#c0392b", "#d68910", "#138d75"]):
            ys = [allw[label]["curve"][str(b)][0] for b in ABLATION_BUDGETS]
            es = [allw[label]["curve"][str(b)][1] for b in ABLATION_BUDGETS]
            ax.errorbar(ABLATION_BUDGETS, ys, yerr=es, marker="o", ms=3.5, capsize=3,
                        lw=2.6 if label == "Full ACI" else 1.4, color=col, label=label)
        ax.set_xscale("log")
        ax.set_xticks(ABLATION_BUDGETS)
        ax.set_xticklabels([str(b) for b in ABLATION_BUDGETS])
        ax.set_xlabel("decision budget (ms, log scale)")
        ax.set_ylabel("pairs decided without trial (%)")
        ax.set_ylim(0, 100)
        ax.grid(True, axis="y", color="#e5e5e5", lw=0.8)
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
        ax.legend(frameon=False, fontsize=8, loc="lower right")
        ax.set_title(f"ACI ablation, mean ± sd over {len(reps)} repetitions (all workloads)", fontsize=10)
        fig.tight_layout()
        fig.savefig(path, dpi=200)
        plt.close(fig)
        out.append(path)
    except ImportError:
        pass
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--datasets", nargs="*", default=None)
    parser.add_argument("--budget-ms", type=float, default=1000.0, help="recording budget per statement")
    parser.add_argument("--caps", type=int, nargs="+", default=[11, 1001])
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--report-only", action="store_true")
    parser.add_argument("--v2", action="store_true", help="ACI v2 (configuration 'full') on every dataset")
    parser.add_argument("--configs", nargs="+", default=None, choices=[*CONFIGS, PROBE_ONLY],
                        help=f"configurations to run (default: full; with --ablation: {' '.join(ABLATION_CONFIGS)})")
    parser.add_argument("--ablation", action="store_true",
                        help=f"component ablation on {', '.join(ABLATION_DATASETS)} (template workloads)")
    parser.add_argument("--stability", action="store_true",
                        help="repeat the ablation (--repeat times) on templates and large-model LLM runs")
    parser.add_argument("--repeat", type=int, default=3)
    parser.add_argument("--models", nargs="+", default=None,
                        help=f"with --stability: workloads by model (default: {' '.join(STABILITY_MODELS)})")
    args = parser.parse_args()
    if args.stability:
        if not args.report_only:
            # each repetition writes to its own folder, so it always runs fresh; an interrupted run
            # resumes where it stopped (--force recomputes finished workloads too)
            run_stability(args)
        for path in report_stability():
            print(f"report -> {path.relative_to(ROOT)}")
        return 0
    if args.v2 or args.ablation or args.configs:
        if not args.report_only:
            if args.ablation:
                args.templates_only = True
                run_v2(args, args.configs or ABLATION_CONFIGS, args.datasets or list(ABLATION_DATASETS))
            else:
                run_v2(args, args.configs or ["full"], args.datasets)
        for path in report_v2():
            print(f"report -> {path.relative_to(ROOT)}")
        return 0
    if not args.report_only:
        run(args)
    print(f"report -> {report().relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
