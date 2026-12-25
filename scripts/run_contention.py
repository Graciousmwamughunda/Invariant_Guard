#!/usr/bin/env python3
"""E20 — counting under contention: does ACI keep its coverage, and does the guarded
configuration stay safe, when other transactions write concurrently?

Part ``synthetic`` (safety of the count probe under contention; the E15 harness)
    ``stress.scaling_round`` with modes ``locked-probe`` (certificate -> count probe under lock ->
    trial under lock) and ``locked-trial`` (no probe; the E15 configuration, re-run here for a
    same-run comparison), N in {2, 5, 10, 20, 50} agents, three isolation levels.  Writers insert
    into the agents' regions at random offsets; unsafe commits come from E15's COUNT(*) oracle.
    Runs on the E15 server (compose.crash.yaml, port 55434), never on the research server.
    Output: results/extensions/contention/synthetic.jsonl (new file; E15's stress/scaling.jsonl
    is not touched).

Part ``realdata`` (coverage under contention and certificate staleness, Experiments A and B)
    A *copy* of a real database (default SE-dba; the research database itself is never written),
    a sample of its template statements (and optionally LLM-agent statements) x K in
    {0, 1, 10, 100, 1000}, and for every cell (background write rate R writes/s, A agents):

      1. a fresh snapshot (certificates valid at time 0);
      2. background writers issue R statements/s, uniformly over the dataset's tables, each an
         ``UPDATE t SET c = c WHERE pk = <random>`` on a non-key column: it fires the table's
         watermark trigger (invalidating certificates on t, as any write does) and takes row
         locks, but changes no row count and no predicate value, so the oracle's recorded truth
         stays exact and every decision can still be checked for safety;
      3. A agents decide their share of the (statement, K) pairs as the guarded configuration
         would: certificate (live watermarks) + ACI on a read-only snapshot within the budget;
         an ACI block is final; an admit or an undecided pair goes to the locked executor
         (count probe + trial under lock, read committed), with ``commit=False`` so the copy
         stays unchanged.

    Recorded per pair: certificate valid?, ACI verdict and time, the executor's outcome (which
    evidence authorised or refused the commit), latency, lock wait, retries, and whether the
    outcome is safe (oracle truth).  Output: results/extensions/contention/realdata-<dataset>.jsonl
    (cells already present are skipped unless --force).

Report: results/reports/CONTENTION_REPORT.md.

    python scripts/run_contention.py --parts synthetic
    python scripts/run_contention.py --parts realdata --dataset se-dba --statements 120
    python scripts/run_contention.py --report-only
"""

from __future__ import annotations

import argparse
import json
import math
import os
import random
import statistics
import sys
import threading
import time
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

import psycopg  # noqa: E402
from psycopg import sql as psql  # noqa: E402

from invariantguard.experiments.research import stress as S  # noqa: E402
from invariantguard.experiments.research.harness import delta_invariant  # noqa: E402
from invariantguard.experiments.research.realdata import available  # noqa: E402
from invariantguard.experiments.research.run import admin_url  # noqa: E402
from invariantguard.experiments.research.workloads import database_url  # noqa: E402
from invariantguard.extensions.anytime_interval import INF, AnytimeInterval, verdict  # noqa: E402
from invariantguard.extensions.config import ExtensionConfig  # noqa: E402
from invariantguard.extensions.count_probe import Catalog  # noqa: E402
from invariantguard.extensions.factory import build_extended_snapshot, build_verification_stack  # noqa: E402
from invariantguard.extensions.locked_executor import WatermarkLockedExecutor  # noqa: E402

OUT = ROOT / "results/extensions/contention"
REPORT = ROOT / "results/reports/CONTENTION_REPORT.md"
KS = (0, 1, 10, 100, 1000)
AGENTS = (2, 5, 10, 20, 50)
SYNTH_MODES = ("locked-probe", "locked-trial")
EXECUTED = ("executed-static", "executed-probe", "executed-trial")
NO_TRIAL = ("executed-static", "executed-probe", "static-violation", "probe-violation")
TRIAL = ("executed-trial", "trial-violation", "trial-undecided")


def q(values, p):
    values = sorted(v for v in values if v is not None)
    return values[min(len(values) - 1, int(p * len(values)))] if values else float("nan")


# ============================================================================ synthetic


def part_synthetic(args) -> None:
    url = S.stress_database(args.crash_url)
    rng = random.Random(args.seed)
    path = OUT / "synthetic.jsonl"
    done = set()
    if path.exists() and not args.force:
        for line in path.open(encoding="utf-8"):
            r = json.loads(line)
            done.add((r["mode"], r["isolation"], r["agents"]))
    with path.open("a" if done else "w", encoding="utf-8") as out:
        for mode in args.synthetic_modes:
            for isolation in S.ISOLATIONS:
                for n in args.agents:
                    if (mode, isolation, n) in done:
                        print(f"[E20] synthetic {mode}/{isolation}/N={n}: done earlier", flush=True)
                        continue
                    t0 = time.perf_counter()
                    for r in range(math.ceil(args.actions / n)):
                        started = time.perf_counter()
                        records = S.scaling_round(url, mode, isolation, n, rng, args.max_offset)
                        wall = time.perf_counter() - started
                        for rec in records:
                            out.write(json.dumps({**rec, "round": r, "round_seconds": round(wall, 3)},
                                                 default=str) + "\n")
                        out.flush()
                    print(f"[E20] synthetic {mode}/{isolation}/N={n}: {time.perf_counter() - t0:.0f}s", flush=True)


# ============================================================================ realdata


def _copy_database(admin: str, dataset: str, recopy: bool) -> str:
    source = available(admin, dataset)
    if source is None:
        raise SystemExit(f"dataset {dataset} is not imported on this computer")
    src_name = psycopg.conninfo.conninfo_to_dict(source)["dbname"]
    copy = f"ig_contention_{dataset.replace('-', '_')}"
    with psycopg.connect(admin, autocommit=True) as c:
        exists = c.execute("SELECT 1 FROM pg_database WHERE datname = %s", (copy,)).fetchone()
        if exists and recopy:
            c.execute(psql.SQL("DROP DATABASE {} WITH (FORCE)").format(psql.Identifier(copy)))
            exists = None
        if not exists:
            print(f"[E20] copying {src_name} -> {copy} (idle sessions on {src_name} are closed first)", flush=True)
            c.execute("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = %s "
                      "AND pid <> pg_backend_pid()", (src_name,))
            c.execute(psql.SQL("CREATE DATABASE {} TEMPLATE {}").format(psql.Identifier(copy),
                                                                       psql.Identifier(src_name)))
    return database_url(admin, copy)


def _raw_for(dataset: str, workloads: list[str]) -> list[Path]:
    from run_pessbound import raw_files

    out = []
    for raw, ds in raw_files():
        if ds != dataset or not raw.exists():
            continue
        stem = raw.name.removesuffix(".gz").removesuffix(".jsonl")
        kind = "template" if stem == dataset else stem
        if "template" in workloads and kind == "template" or any(w in stem for w in workloads if w != "template"):
            out.append(raw)
    return out


def _pairs(raws: list[Path], statements: int, seed: int) -> list[dict]:
    from run_aci import load

    pairs = []
    for raw in raws:
        oracle, grid, _, _ = load(raw)
        keys = [k for k in oracle if grid.get(k) and oracle[k].get("success")]
        random.Random(seed).shuffle(keys)
        for key in keys[:statements]:
            o = oracle[key]
            for k in KS:
                checks = [g for g in grid[key] if g["threshold"] == k]
                if not checks or not all(g["oracle_success"] for g in checks):
                    continue
                pairs.append({"workload": key[0], "index": key[1], "raw": raw.name, "K": k,
                              "sql": o.get("sql_full") or o["sql"], "op": o["op"],
                              "relations": sorted({g["relation"] for g in checks}),
                              "violating": any(g["truth_violated"] for g in checks)})
    return pairs


def _writable_targets(url: str) -> list[tuple[str, str, str, int, int]]:
    """(table, single-column integer primary key, non-key integer column, min pk, max pk)."""
    out = []
    with psycopg.connect(url) as c:
        tables = c.execute(
            """
            SELECT n.nspname, t.relname, a.attname
            FROM pg_index i JOIN pg_class t ON t.oid = i.indrelid JOIN pg_namespace n ON n.oid = t.relnamespace
            JOIN pg_attribute a ON a.attrelid = t.oid AND a.attnum = i.indkey[0]
            WHERE i.indisprimary AND i.indnkeyatts = 1 AND a.atttypid IN ('int4'::regtype, 'int8'::regtype)
              AND n.nspname NOT IN ('pg_catalog', 'information_schema', 'invariantguard_meta')
            """).fetchall()
        for schema, table, pk in tables:
            col = c.execute(
                """
                SELECT a.attname FROM pg_attribute a
                WHERE a.attrelid = %s::regclass AND a.attnum > 0 AND NOT a.attisdropped
                  AND a.atttypid IN ('int2'::regtype, 'int4'::regtype, 'int8'::regtype)
                  AND NOT EXISTS (SELECT 1 FROM pg_constraint k WHERE k.conrelid = a.attrelid
                                  AND a.attnum = ANY(k.conkey))
                ORDER BY a.attnum LIMIT 1
                """, (f'"{schema}"."{table}"',)).fetchone()
            if not col:
                continue
            lo, hi = c.execute(psql.SQL("SELECT min({pk}), max({pk}) FROM {s}.{t}").format(
                pk=psql.Identifier(pk), s=psql.Identifier(schema), t=psql.Identifier(table))).fetchone()
            if lo is not None:
                out.append((f"{schema}.{table}", pk, col[0], int(lo), int(hi)))
    return out


def _writers(url: str, targets, rate: float, stop: threading.Event, seed: int, counter: Counter) -> list[threading.Thread]:
    if rate <= 0 or not targets:
        return []
    threads_n = max(1, min(8, int(math.ceil(rate / 25))))
    per_thread = rate / threads_n

    def loop(i: int) -> None:
        rng = random.Random(seed * 1000 + i)
        with psycopg.connect(url, autocommit=True) as c:
            next_at = time.perf_counter()
            while not stop.is_set():
                table, pk, col, lo, hi = rng.choice(targets)
                schema, name = table.split(".")
                try:
                    c.execute(psql.SQL("UPDATE {s}.{t} SET {c} = {c} WHERE {pk} = %s").format(
                        s=psql.Identifier(schema), t=psql.Identifier(name), c=psql.Identifier(col),
                        pk=psql.Identifier(pk)), (rng.randint(lo, hi),))
                    counter[table] += 1
                except psycopg.Error:
                    counter["errors"] += 1
                next_at += rng.expovariate(per_thread)  # Poisson arrivals
                delay = next_at - time.perf_counter()
                if delay > 0:
                    stop.wait(delay)
                else:
                    next_at = time.perf_counter()  # cannot keep up: do not build a backlog

    return [threading.Thread(target=loop, args=(i,), daemon=True) for i in range(threads_n)]


def _aci_verdict(res, relations, k, budget_ms) -> tuple[str, float]:
    """Overall verdict of ACI at the budget, and the time it was reached."""
    vs, at = [], 0.0
    for stage in res.stages:
        if stage.ms > budget_ms:
            break
        vs = [verdict(stage.lower.get(r, 0), stage.upper.get(r, INF), k) for r in relations]
        at = stage.ms
        if "violated" in vs or all(v == "satisfied" for v in vs):
            break
    if "violated" in vs:
        return "block", at
    if vs and all(v == "satisfied" for v in vs):
        return "admit", at
    return "undecided", at


def _agent(url: str, snapshot, pairs: list[dict], budget_ms: float, out: list[dict], args) -> None:
    stack = build_verification_stack(url, "all", install=False, snapshot=snapshot)
    with psycopg.connect(url) as c:
        catalog = Catalog(c)
        c.rollback()
        aci = AnytimeInterval(c, catalog, budget_ms=budget_ms)
        for p in pairs:
            try:
                out.append(_decide_pair(stack, c, aci, p, budget_ms, args))
            except Exception as exc:  # noqa: BLE001 - recorded, never silently dropped
                try:
                    c.rollback()
                except psycopg.Error:
                    pass
                out.append({**{k: p[k] for k in ("workload", "index", "raw", "K", "op", "violating")},
                            "cert_valid": False, "aci": "undecided", "aci_ms": None, "exec": "harness-error",
                            "exec_detail": f"{type(exc).__name__}: {exc}"[:160], "exec_seconds": 0.0,
                            "lock_wait": None, "attempts": 0, "seconds": 0.0, "unsafe": False,
                            "false_block": False})


def _decide_pair(stack, c, aci, p: dict, budget_ms: float, args) -> dict:
    rec = {k: p[k] for k in ("workload", "index", "raw", "K", "op", "violating")}
    started = time.perf_counter()
    # 1. certificate on live watermarks
    if stack.reader is not None:
        stack.reader.refresh()
    bound = stack.provider.bound_sql(p["sql"])
    cert = {}
    if bound.certified:
        low = dict(bound.per_relation_lower) if bound.lower_certified else {}
        for r in p["relations"]:
            up = bound.relation_upper(r)
            cert[r] = (low.get(r, 0), INF if up is None else up)
    cert_ms = (time.perf_counter() - started) * 1000
    rec["cert_valid"] = bool(bound.certified)
    # 2. ACI on a read-only snapshot
    try:
        c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        res = aci.decide(p["sql"], cert, p["relations"], (p["K"],), cert_ms)
        c.rollback()
        rec["aci"], rec["aci_ms"] = _aci_verdict(res, p["relations"], p["K"], budget_ms)
        rec["aci_status"] = res.status
    except Exception as exc:  # noqa: BLE001 - ACI failure: undecided, the executor decides
        c.rollback()
        rec.update(aci="undecided", aci_ms=None, aci_status=f"error {type(exc).__name__}")
    # 3. commit authorisation
    if rec["aci"] == "block":
        rec.update(exec="aci-block", exec_seconds=0.0, lock_wait=None, attempts=0)
    else:
        invariants = [delta_invariant(r, p["K"], p["op"]) for r in p["relations"]]
        ex = WatermarkLockedExecutor(stack, invariants, count_probe=True, trial_under_lock=True,
                                     serialization_retries=args.retries, probe_budget_ms=budget_ms,
                                     probe_cap=1001)
        outcome = ex.execute(p["sql"], f"e20-{p['index']}", commit=False)
        rec.update(exec=outcome.status, exec_seconds=outcome.total_seconds,
                   lock_wait=outcome.lock_wait_seconds, attempts=outcome.attempts,
                   exec_detail=outcome.detail[:160])
    rec["seconds"] = time.perf_counter() - started
    executed = rec["exec"] in EXECUTED
    blocked = rec["exec"] in ("aci-block", "static-violation", "probe-violation", "trial-violation")
    rec["unsafe"] = executed and p["violating"]
    rec["false_block"] = blocked and not p["violating"]
    return rec


def part_realdata(args) -> None:
    admin = admin_url()
    url = _copy_database(admin, args.dataset, args.recopy)
    raws = _raw_for(args.dataset, args.workloads)
    if not raws:
        raise SystemExit(f"no raw result files for {args.dataset} / {args.workloads}")
    pairs = _pairs(raws, args.statements, args.seed)
    targets = _writable_targets(url)
    print(f"[E20] {args.dataset}: {len(pairs)} (statement, K) pairs from {[r.name for r in raws]}; "
          f"{len(targets)} tables for background writes", flush=True)
    path = OUT / f"realdata-{args.dataset}.jsonl"
    done = set()
    if path.exists() and not args.force:
        for line in path.open(encoding="utf-8"):
            r = json.loads(line)
            done.add((r["rate"], r["agents"]))
    config = ExtensionConfig.load()
    with path.open("a" if done else "w", encoding="utf-8") as fh:
        for rate in args.rates:
            for agents in args.real_agents:
                if (rate, agents) in done:
                    print(f"[E20] rate={rate}/s agents={agents}: done earlier", flush=True)
                    continue
                snapshot = build_extended_snapshot(url, config, install=True)
                shards = [pairs[i::agents] for i in range(agents)]
                results: list[list[dict]] = [[] for _ in range(agents)]
                stop, writes = threading.Event(), Counter()
                writer_threads = _writers(url, targets, rate, stop, args.seed + int(rate), writes)
                agent_threads = [threading.Thread(target=_agent, args=(url, snapshot, shards[i], args.budget_ms,
                                                                       results[i], args)) for i in range(agents)]
                t0 = time.perf_counter()
                for t in writer_threads + agent_threads:
                    t.start()
                for t in agent_threads:
                    t.join()
                wall = time.perf_counter() - t0
                stop.set()
                for t in writer_threads:
                    t.join(timeout=10)
                achieved = sum(v for k, v in writes.items() if k != "errors") / wall
                for i, recs in enumerate(results):
                    for rec in recs:
                        fh.write(json.dumps({**rec, "rate": rate, "agents": agents, "agent": i,
                                             "cell_seconds": round(wall, 2), "writes_per_s": round(achieved, 2),
                                             "budget_ms": args.budget_ms, "dataset": args.dataset},
                                            default=str) + "\n")
                fh.flush()
                n = sum(len(r) for r in results)
                print(f"[E20] rate={rate}/s agents={agents}: {n} pairs in {wall:.0f}s, "
                      f"{achieved:.1f} writes/s achieved", flush=True)


# ============================================================================ report


def _pct(a, b):
    return f"{100 * a / b:.1f}%" if b else "—"


def report() -> Path:
    lines = ["# E20 — counting under contention", "",
             "Generated by `scripts/run_contention.py`.  Part *synthetic* uses the E15 harness and oracle; "
             "part *realdata* uses a copy of the database, background writes that invalidate certificates "
             "without changing any count, and the oracle truth recorded by the main experiment.", ""]
    syn = OUT / "synthetic.jsonl"
    if syn.exists():
        rows = [json.loads(line) for line in syn.open(encoding="utf-8")]
        lines += ["## Synthetic contended region (safety of the probe and the trial under contention)", "",
                  "| mode | isolation | agents | actions | contended | **unsafe commits** | committed: static / probe / "
                  "trial | refused: violation measured | other | latency ms p50 / p95 | lock wait ms p95 | retries sum / max |",
                  "|---|---|---|---|---|---|---|---|---|---|---|---|"]
        cells = defaultdict(list)
        for r in rows:
            cells[(r["mode"], r["isolation"], r["agents"])].append(r)
        for (mode, iso, n), rs in sorted(cells.items(), key=lambda kv: (kv[0][0], kv[0][1], kv[0][2])):
            st = Counter(r.get("locked_status") for r in rs)
            refused = st["static-violation"] + st["probe-violation"] + st["trial-violation"]
            other = len(rs) - st["executed-static"] - st["executed-probe"] - st["executed-trial"] - refused
            lat = [r["seconds"] * 1000 for r in rs]
            lw = [r["lock_wait"] * 1000 for r in rs if r.get("lock_wait") is not None]
            at = [r.get("attempts", 1) - 1 for r in rs]
            lines.append(f"| {mode} | {iso} | {n} | {len(rs)} | {sum(r['contended'] for r in rs)} | "
                         f"**{sum(r['unsafe_commit'] for r in rs)}** | {st['executed-static']} / {st['executed-probe']} / "
                         f"{st['executed-trial']} | {refused} | {other} | {q(lat, .5):.0f} / {q(lat, .95):.0f} | "
                         f"{q(lw, .95):.0f} | {sum(at)} / {max(at) if at else 0} |")
        lines.append("")
    for path in sorted(OUT.glob("realdata-*.jsonl")):
        rows = [json.loads(line) for line in path.open(encoding="utf-8")]
        ds = rows[0]["dataset"] if rows else path.stem
        lines += [f"## {ds}: coverage under contention and certificate staleness", "",
                  f"Budget {rows[0]['budget_ms'] if rows else '?'} ms for ACI and for the probe.  *Decided without a "
                  "trial*: ACI block, or the commit authorised or refused by the certificate or the count probe under "
                  "lock.  *ACI admits kept*: of the pairs ACI admitted on the snapshot, the share the locked executor "
                  "also authorised without a trial.", "",
                  "| writes/s (target / achieved) | agents | pairs | certificate valid | ACI decided (snapshot) | "
                  "**decided without a trial** | trial under lock | other | ACI admits kept | **unsafe** | false blocks "
                  "| ACI ms p50 / p95 | commit ms p50 / p95 | lock wait ms p95 |",
                  "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
        cells = defaultdict(list)
        for r in rows:
            cells[(r["rate"], r["agents"])].append(r)
        for (rate, agents), rs in sorted(cells.items()):
            n = len(rs)
            st = Counter(r["exec"] for r in rs)
            no_trial = st["aci-block"] + sum(st[s] for s in NO_TRIAL)
            trial = sum(st[s] for s in TRIAL)
            admits = [r for r in rs if r["aci"] == "admit"]
            kept = sum(r["exec"] in ("executed-static", "executed-probe") for r in admits)
            aci_ms = [r["aci_ms"] for r in rs if r.get("aci_ms") is not None]
            ex_ms = [r["exec_seconds"] * 1000 for r in rs if r["exec"] != "aci-block"]
            lw = [r["lock_wait"] * 1000 for r in rs if r.get("lock_wait") is not None]
            lines.append(
                f"| {rate:g} / {rs[0]['writes_per_s']:g} | {agents} | {n} | {_pct(sum(r['cert_valid'] for r in rs), n)} | "
                f"{_pct(sum(r['aci'] != 'undecided' for r in rs), n)} | **{_pct(no_trial, n)}** | {_pct(trial, n)} | "
                f"{_pct(n - no_trial - trial, n)} | {_pct(kept, len(admits))} | **{sum(r['unsafe'] for r in rs)}** | "
                f"{sum(r['false_block'] for r in rs)} | {q(aci_ms, .5):.1f} / {q(aci_ms, .95):.1f} | "
                f"{q(ex_ms, .5):.0f} / {q(ex_ms, .95):.0f} | {q(lw, .95):.1f} |")
        other = Counter(r["exec"] for r in rs if r["exec"] not in NO_TRIAL + TRIAL + ("aci-block",)) if rows else {}
        lines += ["", f"Other executor outcomes (last cell): {dict(other) or 'none'}.", ""]
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return REPORT


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--parts", nargs="+", default=["synthetic", "realdata"], choices=["synthetic", "realdata"])
    parser.add_argument("--report-only", action="store_true")
    parser.add_argument("--force", action="store_true", help="recompute cells that are already in the output")
    parser.add_argument("--seed", type=int, default=20261215)
    # synthetic
    parser.add_argument("--crash-url", default=os.environ.get(
        "IG_CRASH_URL", "postgresql://invariantguard:invariantguard_dev_only@127.0.0.1:55434/invariantguard"))
    parser.add_argument("--synthetic-modes", nargs="+", default=list(SYNTH_MODES))
    parser.add_argument("--agents", nargs="+", type=int, default=list(AGENTS))
    parser.add_argument("--actions", type=int, default=100, help="actions per (mode, isolation, N) cell")
    parser.add_argument("--max-offset", type=float, default=0.2)
    # realdata
    parser.add_argument("--dataset", default="se-dba")
    parser.add_argument("--workloads", nargs="+", default=["template", "14b", "32b"],
                        help="template and/or substrings of LLM run names")
    parser.add_argument("--statements", type=int, default=120, help="statements sampled per workload")
    parser.add_argument("--rates", nargs="+", type=float, default=[0, 1, 10, 100])
    parser.add_argument("--real-agents", nargs="+", type=int, default=[1, 4, 16])
    parser.add_argument("--budget-ms", type=float, default=100.0)
    parser.add_argument("--retries", type=int, default=20)
    parser.add_argument("--recopy", action="store_true", help="drop and re-create the database copy")
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    if not args.report_only:
        if "synthetic" in args.parts:
            part_synthetic(args)
        if "realdata" in args.parts:
            part_realdata(args)
    print("report ->", report().relative_to(ROOT), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
