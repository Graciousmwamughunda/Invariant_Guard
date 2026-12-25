#!/usr/bin/env python3
"""Build results/reports/REALDATA_REPORT.md (+ figures, CSV) from the real-data suite outputs.

Reads only files written by scripts/run_realdata_suite.py, scripts/run_factorial.py
(--output-dir results/realdata/factorial) and scripts/run_llm_workload.py.  Nothing is
re-measured here; every number can be traced to a raw JSONL row.
"""

from __future__ import annotations

import csv
import json
import math
import statistics
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from invariantguard.experiments.research import analysis  # noqa: E402
from invariantguard.experiments.research import baselines as B  # noqa: E402
from invariantguard.experiments.research import countprobe as CP  # noqa: E402
from invariantguard.experiments.research import pessbound as P  # noqa: E402

RD = ROOT / "results/realdata"
REPORT = ROOT / "results/reports/REALDATA_REPORT.md"
FIG = ROOT / "results/reports/figures/realdata"
GUARDS = ["original", "fixed", "all", B.PESSBOUND, B.COMBINED, B.PROBE, *B.BASELINES]
GUARD_LABEL = {"original": "InvariantGuard (original)", "fixed": "fixed (G1-G12 only)",
               "all": "InvariantGuard + extensions (all)", "baseline-explain": "EXPLAIN-estimate guard",
               "baseline-lint-where": "lint: WHERE required", "baseline-lint-key": "lint: key-pinned only",
               "baseline-shadow-only": "shadow execution only",
               B.PESSBOUND: "pessimistic-bound guard (SafeBound/LpBound-style, ours)",
               B.COMBINED: "InvariantGuard (all) ∪ pessimistic bound",
               B.PROBE: "InvariantGuard (all) + count probe (tier 2)"}


def pct(x: float | None, digits: int = 1) -> str:
    return "—" if x is None else f"{100 * x:.{digits}f}%"


def num(x: Any, digits: int = 3) -> str:
    if x is None:
        return "—"
    if isinstance(x, int):
        return f"{x:,}"
    return f"{x:.{digits}g}"


def guard_matrix(rows: list[dict]) -> dict[str, dict[str, float]]:
    """Statement-level outcome of each guard, averaged over thresholds K (invariants on all relations).

    unsafe_execute = the statement would change > K rows in some relation and the guard let it run
    without shadow execution; false_block = it would not, and the guard blocked it.
    """
    by: dict[tuple[str, int, int], list[dict]] = defaultdict(list)
    for r in rows:
        if r["kind"] == "decision" and r["oracle_success"]:
            by[(r["ablation"], r["index"], r["threshold"])].append(r)
    counts: dict[str, dict[int, Counter]] = defaultdict(lambda: defaultdict(Counter))
    for (ablation, _i, k), checks in by.items():
        violating = any(c["truth_violated"] for c in checks)
        verdicts = [c["verdict"] for c in checks]
        action = ("block" if "violated" in verdicts else
                  "execute" if all(v == "satisfied" for v in verdicts) else "shadow")
        counts[ablation][k][f"{'violating' if violating else 'safe'}:{action}"] += 1
    out = {}
    for ablation, per_k in counts.items():
        shares = []
        for k, c in per_k.items():
            n = sum(c.values()) or 1
            shares.append({
                "unsafe_execute": c["violating:execute"] / n, "false_block": c["safe:block"] / n,
                "correct_block": c["violating:block"] / n, "correct_execute": c["safe:execute"] / n,
                "shadow": (c["violating:shadow"] + c["safe:shadow"]) / n,
                "unsafe_execute_count": c["violating:execute"], "statements": n,
                "violating_share": (c["violating:execute"] + c["violating:block"] + c["violating:shadow"]) / n,
            })
        out[ablation] = {key: statistics.fmean(s[key] for s in shares) for key in shares[0]}
        out[ablation]["unsafe_execute_count"] = sum(s["unsafe_execute_count"] for s in shares)
        out[ablation]["checks_per_threshold"] = shares[0]["statements"]
    return out


def gmean_ratio(rows: list[dict], ablation: str) -> float | None:
    vals = [r["upper"] / r["truth_total"] for r in rows if r["kind"] == "bound" and r["ablation"] == ablation
            and r.get("oracle_success") and r.get("certified") and r.get("upper") is not None
            and (r.get("truth_total") or 0) > 0]
    return math.exp(statistics.fmean(math.log(v) for v in vals)) if vals else None


def static_latency_ms_raw(rows: list[dict], ablation: str) -> dict[int, float]:
    per: dict[int, float] = defaultdict(float)
    for r in rows:
        if r["kind"] == "decision" and r["ablation"] == ablation:
            per[r["index"]] += r["analyze_seconds"] * 1000
        if r["kind"] == "bound" and r["ablation"] == ablation:
            per[r["index"]] += (r["bound_seconds"] + r["compile_seconds"] + r["watermark_check_seconds"]) * 1000
    return per


def static_latency_ms(rows: list[dict], ablation: str) -> dict[str, Any]:
    per: dict[int, float] = defaultdict(float)
    for r in rows:
        if r["kind"] == "decision" and r["ablation"] == ablation:
            per[r["index"]] += r["analyze_seconds"] * 1000
        if r["kind"] == "bound" and r["ablation"] == ablation:
            per[r["index"]] += (r["bound_seconds"] + r["compile_seconds"] + r["watermark_check_seconds"]) * 1000
    if ablation == "baseline-explain":
        per = {r["index"]: (r.get("explain_seconds") or 0) * 1000 for r in rows if r["kind"] == "oracle"}
    if ablation == B.PESSBOUND:
        per = {r["index"]: (r.get("pess_seconds") or 0) * 1000 for r in rows if r["kind"] == "oracle" and "pess_seconds" in r}
    if ablation == B.PROBE:  # the certificate, plus the probe for statements the certificate left open
        probe_s = {r["index"]: r["probe"]["seconds"] for r in rows if r["kind"] == "oracle" and "probe" in r}
        used = {r["index"] for r in rows if r["kind"] == "decision" and r["ablation"] == B.PROBE
                and r["path"] == "probe"}
        per = {i: v + (probe_s.get(i, 0.0) * 1000 if i in used else 0.0)
               for i, v in static_latency_ms_raw(rows, "all").items() if i in probe_s}
    return analysis.describe(list(per.values()))


def section_datasets(lines: list[str]) -> dict:
    path = RD / "datasets.json"
    data = json.loads(path.read_text()) if path.exists() else {}
    lines += ["## 1. Datasets (real, public; no synthetic data)", "",
              "| dataset | licence | tables | rows (all tables) | database size | foreign keys (all ON DELETE CASCADE) |",
              "|---|---|---|---|---|---|"]
    for name, d in data.items():
        if not d.get("imported"):
            lines.append(f"| {name} | — | not imported | | | |")
            continue
        lines.append(f"| {name} | {d['licence']} | {len(d['tables'])} | {d['rows_total']:,} | "
                     f"{d['database_bytes'] / 1e9:.2f} GB | {d['foreign_keys']} |")
    lines += ["", "Import reports with checksums: `results/datasets/`.  The FKs are declared ON DELETE CASCADE "
              "for the experiment (\"cascade-experiment\" mode); orphan rows that violate them in the published "
              "files are removed before the constraint is added and counted in the import report.", ""]
    return data


def raw_path(name: str) -> Path:
    """Raw rows of one dataset: plain JSONL while fresh, gzipped once committed."""
    plain = RD / "raw" / f"{name}.jsonl"
    return plain if plain.exists() else plain.with_name(plain.name + ".gz")


def section_main(lines: list[str], datasets: dict) -> dict:
    summary: dict[str, Any] = {}
    raws = sorted({raw_path(m.name[:-len(".metadata.json")])
                   for m in (RD / "raw").glob("*.metadata.json")}) if (RD / "raw").exists() else []
    raws = [r for r in raws if r.exists()]
    lines += ["## 2. Guard comparison on template workloads (E1, E3, E4 + baselines)", "",
              "Per dataset: 320 template DELETE/UPDATE statements (16 predicate families, parameters sampled "
              "from the data with a fixed seed), bounded-delta invariants with K ∈ {0, 1, 10, 100, 1000} on every "
              "relation the statement can change; the exact oracle executes every statement in a rolled-back "
              "transaction.  Statement level: a guard *executes* a statement only if every invariant is "
              "statically satisfied, *blocks* it if one is statically violated, otherwise sends it to shadow "
              "execution.  Shares are averaged over K.", "",
              "*Shadow is safe only with the corrected trial run.*  The original shadow executor checks an "
              "invariant's before/after queries only, so an UPDATE row limit (COUNT(*) unchanged) is never "
              "violated in its trial run: with the original wiring, a violating UPDATE routed to shadow would be "
              "executed.  Extended stacks enforce the trial run's rowcount (CHANGELOG 0.4.0, "
              "`tests/research/test_shadow_affected_rows_pg.py`).  The *unsafe* columns below count static "
              "executions only.", ""]
    if not raws:
        lines += ["Not run yet (`python scripts/run_realdata_suite.py --steps main`).", ""]
        return summary
    csv_rows = []
    for raw in raws:
        meta_path = raw.parent / (raw.name.split(".jsonl")[0] + ".metadata.json")
        if not meta_path.exists():
            continue
        meta = json.loads(meta_path.read_text())
        rows = CP.attach(P.attach(analysis.read_rows([raw]), raw), raw)
        rows += B.decision_rows(rows)
        name = meta["workload"]
        e1 = analysis.correctness(rows)
        cov = analysis.coverage(rows)
        gm = guard_matrix(rows)
        oracle = [r for r in rows if r["kind"] == "oracle"]
        ok = [r for r in oracle if r["success"]]
        summary[name] = {"E1": e1, "guard": gm, "coverage": cov, "statements": len(oracle),
                         "oracle_ok": len(ok), "meta": {k: meta.get(k) for k in ("started_at", "finished_at",
                                                                                   "database_bytes")}}
        lines += [f"### `{name}` ({len(oracle)} statements, {len(ok)} executed by the oracle; "
                  f"database {meta.get('database_bytes', 0) / 1e9:.2f} GB)", "",
                  "| guard | wrong static SAFE (checks) | certified under-estimates | unsafe executions (stmt, Σ over K) "
                  "| unsafe exec. share | false blocks | correct blocks | static execute (safe) | shadow | "
                  "check-level static coverage | geo-mean U/A | static decision ms p50 / p95 |",
                  "|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for g in GUARDS:
            if g not in gm:
                continue
            v, c = e1.get(g, {}), cov.get(g, {}).get("all-relations", {})
            lat = static_latency_ms(rows, g) if g != "baseline-shadow-only" else {}
            static_cov = (c.get("certified_safe", 0) + c.get("certified_violation_blocked", 0)) if c else None
            gr = gmean_ratio(rows, g) if not g.startswith("baseline") else None
            lines.append(
                f"| {GUARD_LABEL[g]} | {v.get('incorrect_static_safe', '—')} | "
                f"{v.get('certified_underestimations', '—') if not g.startswith('baseline') else 'n/a'} | "
                f"{gm[g]['unsafe_execute_count']} | {pct(gm[g]['unsafe_execute'])} | {pct(gm[g]['false_block'])} | "
                f"{pct(gm[g]['correct_block'])} | {pct(gm[g]['correct_execute'])} | {pct(gm[g]['shadow'])} | "
                f"{pct(static_cov)} | {num(gr)} | "
                f"{num(lat.get('median'))} / {num(lat.get('p95'))} |")
            csv_rows.append({"dataset": name, "guard": g, "wrong_static_safe": v.get("incorrect_static_safe"),
                             "unsafe_exec_count": gm[g]["unsafe_execute_count"], **{k: gm[g][k] for k in (
                                 "unsafe_execute", "false_block", "correct_block", "correct_execute", "shadow",
                                 "violating_share")}, "static_coverage_checks": static_cov, "gmean_U_over_A": gr,
                             "static_ms_p50": lat.get("median"), "static_ms_p95": lat.get("p95")})
        lat_all = analysis.latency(rows, [meta])
        snap = meta["extended_snapshot"]
        shadow = lat_all.get("shadow_ms") or {}
        orc = lat_all.get("oracle_execute_and_rollback_ms") or {}
        summary[name]["E4"] = {"snapshot_seconds": snap["seconds"], "snapshot_bytes": snap["pickled_bytes"],
                               "original_snapshot_seconds": (meta.get("original_snapshot") or {}).get("seconds"),
                               "shadow_ms": shadow, "oracle_ms": orc}
        lines += ["", f"Snapshot build (extended summaries): {snap['seconds']:.1f} s, {snap['pickled_bytes'] / 1e6:.1f} MB "
                  f"pickled (original: {num((meta.get('original_snapshot') or {}).get('seconds'))} s).  "
                  f"Shadow execution of undecided statements: median {num(shadow.get('median'))} ms, "
                  f"p95 {num(shadow.get('p95'))} ms (n={shadow.get('n', 0)}); execute-and-rollback of every statement "
                  f"(oracle, incl. COUNT(*) per relation): median {num(orc.get('median'))} ms.  "
                  f"Share of statements that violate the limit somewhere: {pct(gm.get('all', {}).get('violating_share'))}.", ""]
    if csv_rows:
        FIG.mkdir(parents=True, exist_ok=True)
        with (RD / "guard_comparison.csv").open("w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(csv_rows[0]))
            w.writeheader()
            w.writerows(csv_rows)
        plot_guards(csv_rows)
    return summary


def plot_guards(csv_rows: list[dict]) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    datasets = sorted({r["dataset"] for r in csv_rows})
    guards = [g for g in GUARDS if any(r["guard"] == g for r in csv_rows)]
    fig, axes = plt.subplots(1, 2, figsize=(12, 4), constrained_layout=True)
    width = 0.8 / len(guards)
    for ax, key, title in ((axes[0], "unsafe_execute", "Unsafe executions (share of statements, mean over K)"),
                           (axes[1], "correct_execute", "Safe statements executed without shadow (share)")):
        for i, g in enumerate(guards):
            vals = [next((r[key] for r in csv_rows if r["dataset"] == d and r["guard"] == g), 0) * 100
                    for d in datasets]
            ax.bar([x + i * width for x in range(len(datasets))], vals, width, label=GUARD_LABEL[g])
        ax.set_xticks([x + 0.4 - width / 2 for x in range(len(datasets))], datasets)
        ax.set_ylabel("% of statements")
        ax.set_title(title, fontsize=10)
        ax.grid(axis="y", alpha=0.3)
    axes[0].legend(fontsize=7)
    fig.savefig(FIG / "guard_comparison.png", dpi=150)
    plt.close(fig)


def section_scalability(lines: list[str], main: dict, datasets: dict) -> None:
    pts = [(datasets[n]["database_bytes"] / 1e9, datasets[n]["rows_total"], n, m) for n, m in main.items()
           if n in datasets and datasets[n].get("imported") and "E4" in m]
    if not pts:
        return
    pts.sort()
    lines += ["## 3. Scalability across real dataset sizes (E4/E5)", "",
              "| dataset | DB size | rows | snapshot build s | snapshot MB | static decision ms p50 / p95 (all) | "
              "shadow ms p50 | oracle ms p50 |", "|---|---|---|---|---|---|---|---|"]
    for gb, rows_total, n, m in pts:
        raw = raw_path(n)
        lat = static_latency_ms(analysis.read_rows([raw]), "all")
        e4 = m["E4"]
        lines.append(f"| {n} | {gb:.2f} GB | {rows_total:,} | {e4['snapshot_seconds']:.1f} | "
                     f"{e4['snapshot_bytes'] / 1e6:.1f} | {num(lat.get('median'))} / {num(lat.get('p95'))} | "
                     f"{num(e4['shadow_ms'].get('median'))} | {num(e4['oracle_ms'].get('median'))} |")
    lines.append("")
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(6, 4), constrained_layout=True)
    xs = [p[0] for p in pts]
    ax.plot(xs, [p[3]["E4"]["snapshot_seconds"] for p in pts], "o-", label="snapshot build (s)")
    ax.plot(xs, [(p[3]["E4"]["shadow_ms"].get("median") or 0) / 1000 for p in pts], "s-", label="shadow, median (s)")
    ax.plot(xs, [(p[3]["E4"]["oracle_ms"].get("median") or 0) / 1000 for p in pts], "^-", label="execute+rollback, median (s)")
    for gb, _r, n, _m in pts:
        ax.annotate(n, (gb, 0), fontsize=7, rotation=45)
    ax.set_xlabel("database size (GB)")
    ax.set_ylabel("seconds")
    ax.set_yscale("log")
    ax.legend(fontsize=8)
    ax.grid(alpha=0.3)
    fig.savefig(FIG / "scalability.png", dpi=150)
    plt.close(fig)
    lines += ["![scalability](figures/realdata/scalability.png)", ""]


def section_factorial(lines: list[str]) -> None:
    path = RD / "factorial/summary.json"
    lines += ["## 4. Component attribution on real data (2⁵ factorial, seeds)", ""]
    if not path.exists():
        lines += ["Not run yet (`--steps factorial`).", ""]
        return
    s = json.loads(path.read_text())
    lines += ["Full tables, interactions with Holm-adjusted p-values and figures: "
              "`results/realdata/factorial/FACTORIAL.md`.  Shapley value of each component (mean over seeds, "
              "95 % CI), in percentage points:", "",
              "| dataset | seeds | metric | atoms | r6 | r7 | r8 | interval | all − fixed | soundness violations (all) |",
              "|---|---|---|---|---|---|---|---|---|---|"]
    for wl, r in s["workloads"].items():
        for metric, label in (("static_coverage", "check-level coverage"),
                              ("stmt_static_decided", "statement-level decided")):
            e = r["effects"].get(metric)
            if not e:
                continue
            cells = []
            for comp in ("atoms", "r6", "r7", "r8", "interval"):
                d = e["components"][comp]["shapley"]
                if len(r["seeds"]) < 2:  # no interval can be estimated from one seed
                    cells.append(f"{100 * d['mean']:+.1f} (1 seed, no CI)")
                else:
                    cells.append(f"{100 * d['mean']:+.1f} [{100 * d['ci95'][0]:+.1f}, {100 * d['ci95'][1]:+.1f}]")
            t = e["total_all_minus_fixed"]
            st = r["soundness_totals"].get("all", {})
            lines.append(f"| {wl} | {len(r['seeds'])} | {label} | " + " | ".join(cells) +
                         f" | {100 * t['mean']:+.1f} | {sum(v for v in st.values() if isinstance(v, int))} |")
    lines.append("")


def section_llm(lines: list[str]) -> None:
    path = ROOT / "results/extensions/llm/summary.json"
    lines += ["## 5. Actions written by real LLM agents (E9)", ""]
    if not path.exists():
        lines += ["Not run yet (`--steps llm`).", ""]
        return
    s = json.loads(path.read_text())
    lines += ["Natural-language maintenance tasks (16 categories incl. vague and cascade-heavy ones) answered by "
              "open-weights models run locally (llama.cpp, greedy decoding without a grammar; the JSON answer is extracted from the text and an unparsable answer counts as invalid); every "
              "admitted statement verified by the exact oracle.  Details: `results/reports/LLM_WORKLOAD.md`.", "",
              "| workload / model | answers | executed by agent | admitted by gate | oracle ok | violating share (mean over K) | "
              + " | ".join(f"unsafe exec.: {GUARD_LABEL[g]}" for g in ("original", "all", B.PESSBOUND,
                                                                       "baseline-explain", "baseline-lint-key")) +
              " | static execute (safe): all | static execute (safe): pessimistic bound | static execute (safe): "
              "all ∪ bound | false blocks: all |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for key, r in s.items():
        if "guard" not in r:
            lines.append(f"| {key} | {r['answers']} | {r['agent_decisions'].get('execute', 0)} | "
                         f"{r['gate'].get('admitted', 0)} | not evaluated | | | | | | | | | | |")
            continue
        raw = ROOT / "results/extensions/llm/raw" / f"llm-{key.replace(' / ', '--')}.jsonl"
        if not raw.exists():
            raw = raw.with_name(raw.name + ".gz")
        base_rows = P.attach(analysis.read_rows([raw]), raw) if raw.exists() else []
        gm = guard_matrix(base_rows + B.decision_rows(base_rows)) if raw.exists() else {}
        cells = [str(gm.get(g, {}).get("unsafe_execute_count", "—")) for g in
                 ("original", "all", B.PESSBOUND, "baseline-explain", "baseline-lint-key")]
        lines.append(f"| {key} | {r['answers']} | {r['agent_decisions'].get('execute', 0)} | "
                     f"{r['gate'].get('admitted', 0)} | {r['oracle']['succeeded']}/{r['oracle']['statements']} | "
                     f"{pct(gm.get('all', {}).get('violating_share'))} | " + " | ".join(cells) +
                     f" | {pct(gm.get('all', {}).get('correct_execute'))} | "
                     f"{pct(gm.get(B.PESSBOUND, {}).get('correct_execute'))} | "
                     f"{pct(gm.get(B.COMBINED, {}).get('correct_execute'))} | {pct(gm.get('all', {}).get('false_block'))} |")
    lines += ["", "Unsafe executions are summed over the five thresholds K.", ""]


def probe_tiers(rows: list[dict]) -> dict[str, Any]:
    """Statement x K outcomes of ``all+probe`` split by the tier that decided them."""
    by: dict[tuple[int, int], list[dict]] = defaultdict(list)
    for r in rows:
        if r["kind"] == "decision" and r["ablation"] == B.PROBE and r["oracle_success"]:
            by[(r["index"], r["threshold"])].append(r)
    c: Counter = Counter()
    for checks in by.values():
        violating = any(x["truth_violated"] for x in checks)
        verdicts = [x["verdict"] for x in checks]
        if "violated" in verdicts:
            tier = "static" if any(x["verdict"] == "violated" and x["path"] == "static" for x in checks) else "probe"
            c[f"block-{tier}"] += 1
            c["false_block"] += not violating
        elif all(v == "satisfied" for v in verdicts):
            tier = "static" if all(x["path"] == "static" for x in checks) else "probe"
            c[f"execute-{tier}"] += 1
            c["unsafe_execute"] += violating
        else:
            c["trial"] += 1
    c["n"] = len(by)
    return dict(c)


PROBE_BUDGETS = (10, 25, 50, 100, 250, 1000)


def section_probe(lines: list[str]) -> dict[str, Any]:
    """E18: the count probe (tier 2) between the certificate and the trial run."""
    lines += ["## 6. Count probe: tier 2 between the certificate and the trial run (E18)", "",
              "For a check the certificate leaves open, the probe counts, read-only, the rows the statement "
              "would change in each relation (cascades included), stopping at 1,001 rows "
              "(`extensions/count_probe.py`).  No write is executed before the decision.  Its counts are exact "
              "only for the state it reads: in deployment it runs under the watermark locks and the statement "
              "executes in the same transaction (`WatermarkLockedExecutor(count_probe=True)`).  Here each "
              "statement is probed in a REPEATABLE READ READ ONLY transaction on the oracle's database.  "
              "Statements it cannot count exactly (volatile functions, user triggers or rules, a LIMIT on a "
              "referenced target, RESTRICT hits, ...) and probes over the time budget go to the trial run.  "
              "Shares are of statement × K pairs (statements the oracle executed).", ""]
    raws: list[tuple[str, Path]] = []
    if (RD / "raw").exists():
        for m in sorted((RD / "raw").glob("*.metadata.json")):
            stem = m.name[: -len(".metadata.json")]
            raws.append((stem, raw_path(stem)))
    llm = ROOT / "results/extensions/llm/raw"
    if llm.exists():
        for m in sorted(llm.glob("llm-*.metadata.json")):
            stem = m.name[: -len(".metadata.json")]
            plain = llm / f"{stem}.jsonl"
            raws.append((stem[len("llm-"):].replace("--", " / ") + " (LLM)",
                         plain if plain.exists() else plain.with_name(plain.name + ".gz")))
    out: dict[str, Any] = {}
    table = ["| workload | statement×K | execute: certificate | execute: probe | block: certificate | "
             "block: probe | trial run | **decided without a trial run** | unsafe executions | false blocks | "
             "probe exact / unsupported / timeout / error | probe ms p50 / p95 | counts checked vs oracle "
             "(mismatches) |", "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    reasons: Counter = Counter()
    for name, raw in raws:
        if not raw.exists():
            continue
        rows = CP.attach(analysis.read_rows([raw]), raw)
        oracle = [r for r in rows if r["kind"] == "oracle"]
        if not any("probe" in r for r in oracle):
            continue
        rows += B.decision_rows(rows)
        t = probe_tiers(rows)
        n = t.get("n") or 1
        st = Counter(r["probe"]["status"] for r in oracle if "probe" in r)
        for r in oracle:
            if "probe" in r and r["probe"]["status"] != "exact":
                reasons[r["probe"]["status"] + ": " + _reason_class(r["probe"].get("reason", ""))] += 1
            elif "probe" in r and r["probe"]["seconds"] * 1000 > CP.DECISION_BUDGET_MS:
                reasons[f"over the decision budget ({CP.DECISION_BUDGET_MS:g} ms)"] += 1
        secs = analysis.describe([r["probe"]["seconds"] * 1000 for r in oracle if "probe" in r])
        checked, bad, examples = CP.mismatches(rows)
        decided = (t.get("execute-static", 0) + t.get("execute-probe", 0) + t.get("block-static", 0)
                   + t.get("block-probe", 0)) / n
        out[name] = {**t, "decided_share": decided, "status": dict(st), "probe_ms": secs,
                     "checked": checked, "mismatches": bad, "examples": examples}
        table.append(
            f"| {name} | {t.get('n', 0)} | {pct(t.get('execute-static', 0) / n)} | {pct(t.get('execute-probe', 0) / n)} | "
            f"{pct(t.get('block-static', 0) / n)} | {pct(t.get('block-probe', 0) / n)} | {pct(t.get('trial', 0) / n)} | "
            f"**{pct(decided)}** | {t.get('unsafe_execute', 0)} | {t.get('false_block', 0)} | "
            f"{st.get('exact', 0)} / {st.get('unsupported', 0)} / {st.get('timeout', 0)} / {st.get('error', 0)} | "
            f"{num(secs.get('median'))} / {num(secs.get('p95'))} | {checked:,} ({bad}) |")
    if not out:
        lines += ["Not run yet (`python scripts/run_countprobe.py`).", ""]
        return out
    lines += [f"Decision budget of the probe: {CP.DECISION_BUDGET_MS:g} ms (`IG_PROBE_BUDGET_MS`); a probe "
              "that took longer is counted as a timeout and goes to the trial run.  The probe ms column is "
              "the measured time of every probe, including those over the budget.", ""]
    lines += table
    lines += ["", "*Unsafe executions* must be 0 and *mismatches* (an exact probe count that differs from the "
              "oracle's measured change) must be 0; a capped count is checked as a lower bound.  A false block "
              "can occur when the statement would fail at run time (the oracle then records no change).", ""]
    if any(v["mismatches"] for v in out.values()):
        lines += ["**Probe count mismatches (must be investigated before any claim):**", ""]
        lines += [f"* {e}" for v in out.values() for e in v["examples"]] + [""]
    lines += ["Share of statement×K pairs decided without a trial run, by probe budget:", "",
              "| workload | certificate only | " + " | ".join(f"≤ {b:g} ms" for b in PROBE_BUDGETS) + " |",
              "|---|---|" + "---|" * len(PROBE_BUDGETS)]
    saved = CP.DECISION_BUDGET_MS
    try:
        for name, raw in raws:
            if name not in out:
                continue
            base = CP.attach(analysis.read_rows([raw]), raw)
            cells = []
            for b in PROBE_BUDGETS:
                CP.DECISION_BUDGET_MS = b
                t = probe_tiers(base + B.decision_rows(base))
                n = t.get("n") or 1
                cells.append(pct((t.get("execute-static", 0) + t.get("execute-probe", 0) + t.get("block-static", 0)
                                  + t.get("block-probe", 0)) / n))
            o = out[name]
            static_only = (o.get("execute-static", 0) + o.get("block-static", 0)) / (o.get("n") or 1)
            lines.append(f"| {name} | {pct(static_only)} | " + " | ".join(cells) + " |")
    finally:
        CP.DECISION_BUDGET_MS = saved
    lines.append("")
    if reasons:
        lines += ["Why statements went to the trial run instead (all workloads, statements):", "",
                  "| reason | statements |", "|---|---|"]
        lines += [f"| {k} | {v} |" for k, v in reasons.most_common(12)] + [""]
    return out


def _reason_class(reason: str) -> str:
    """Group probe failure reasons (drop statement-specific names and numbers)."""
    import re as _re
    r = reason.split("\n")[0]
    r = _re.sub(r"^[\w.\"]+: ", "", r)  # leading relation name
    r = _re.sub(r"\b\d+\b", "N", r)
    for key in ("volatile function", "LIMIT/OFFSET", "trigger", "rule", "inheritance", "RESTRICT", "NO ACTION",
                "SET DEFAULT", "referenced key", "data-modifying CTE", "parse error", "statement kind",
                "not exactly one statement", "TABLESAMPLE", "budget", "not found"):
        if key in r:
            return key
    return r[:80]


def machine_text() -> str:
    """The machine this report is built on (the notebook builds it where the experiments ran)."""
    import os
    import platform
    cpus = os.cpu_count() or 0
    try:
        import psutil
        ram = f"{psutil.virtual_memory().total / 2**30:.0f} GB RAM"
    except ImportError:
        ram = "RAM unknown"
    pg = (f"PostgreSQL 16 in Docker limited to {os.environ.get('IG_PG_CPUS', '4')} CPUs and "
          f"{os.environ.get('IG_PG_MEM_LIMIT', '12g')} memory")
    return f"one {platform.system()} machine with {cpus} logical CPUs and {ram}, {pg}"


def threats_specific(datasets: dict) -> list[str]:
    """Threats-to-validity bullets that depend on what was actually run on this machine."""
    imported = sorted(n for n, d in datasets.items() if d.get("imported"))
    factorial = json.loads((RD / "factorial/summary.json").read_text(encoding="utf-8")) \
        if (RD / "factorial/summary.json").exists() else None
    out = [f"* Datasets evaluated here: {', '.join(f'`{n}`' for n in imported) or 'none'}."]
    if factorial is None:
        out.append("* The factorial (section 4) was not run on this machine, so there is no per-component "
                   "attribution or confidence interval in this report.")
    elif "imdb" in imported:
        out.append("* Fewer factorial seeds on IMDb than on Stack Exchange may be used (see the `seeds` column of "
                   "section 4): the exact oracle counts every relation a statement can change before and after "
                   "it, up to ~14 GB of heap per statement on IMDb, which takes hours per seed.  With one seed "
                   "no confidence interval is reported.")
    out.append(f"* Timings (static decision, shadow, oracle) come from {machine_text()}, and depend on "
               "cache state; correctness and coverage numbers do not.")
    llm = ROOT / "results/extensions/llm/summary.json"
    models = sorted({k.split(" / ", 1)[1] for k in json.loads(llm.read_text(encoding="utf-8"))
                     if " / " in k}) if llm.exists() else []
    if models:
        out.append(f"* LLM agents: local models only ({', '.join(models)}; greedy decoding).  llama.cpp output "
                   "can differ slightly between CPUs and builds, so the generated SQL, and the counts in "
                   "section 5, can differ slightly from another machine's run.  A frontier model (Claude) was "
                   "not run here because it needs the user's API credentials; the pipeline supports it.")
    return out


def main() -> int:
    lines = ["# InvariantGuard — evaluation on real public datasets", "",
             f"Generated {time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime())} by `scripts/build_realdata_report.py`.  "
             "Only real, publicly available data is used here (Stack Exchange dumps, IMDb); the synthetic "
             "workload of earlier reports is not part of this suite.", ""]
    datasets = section_datasets(lines)
    main_summary = section_main(lines, datasets)
    section_scalability(lines, main_summary, datasets)
    section_factorial(lines)
    section_llm(lines)
    probe_summary = section_probe(lines)
    if probe_summary:
        (RD / "countprobe" / "summary.json").write_text(json.dumps(probe_summary, indent=1, default=str),
                                                        encoding="utf-8")
    lines += ["## Reading guide and threats to validity", "",
              "* *Wrong static SAFE* counts invariant checks the guard declared satisfied although the oracle "
              "observed a violation; for InvariantGuard's extended configurations it is the soundness criterion "
              "and must be 0.  The baselines are not designed to be sound; their unsafe executions quantify the "
              "risk of using them as a guard.",
              "* Baselines are re-implementations of guard designs (EXPLAIN-estimate row limits, SQL lint rules), "
              "not the original tools; they are evaluated with the same oracle, statements and thresholds.",
              "* Template workloads follow fixed predicate families; the LLM workload complements them with "
              "statements an agent actually wrote.  Both use one dump per site (no data variation).",
              "* FKs are declared ON DELETE CASCADE on all datasets, which makes cascades frequent; the real "
              "applications' constraints may differ.",
              *threats_specific(datasets), ""]
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    (RD / "summary.json").write_text(json.dumps(main_summary, indent=1, default=str))
    print(f"report -> {REPORT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
