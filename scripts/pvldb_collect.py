#!/usr/bin/env python3
"""Collect the results of notebooks/30_pvldb_full_evaluation.ipynb into ``pvldb_results/``.

Layout (ready to push as a public repository):

  pvldb_results/
    README.md                     what each experiment folder holds, how it was produced
    E01_safety_soundness/ ... E18_llm_agents/
        README.md                 the commands, the reports, the raw files it uses (paths into data/)
        <reports, tables, figures copied here>
    data/                         every raw result file of this run, mirroring results/ (each file once)
    environment.json              hardware, OS, packages, Docker and PostgreSQL versions, source checksum
    run_log.jsonl, logs/, resources/   every command with its exit code, log and resource use
    MANIFEST.sha256               SHA-256 of every file in pvldb_results/

Never collected: database dumps, downloaded datasets (Stack Exchange, IMDb, BIRD), model files, and
pickled statistics (*.pkl, *.pkl.gz).  Files larger than --split-mb are split into numbered parts
(GitHub refuses files over 100 MB); ``python -c`` one-liner to join them is in data/SPLIT_FILES.md.
The collector only copies; it never modifies or deletes anything under results/.
"""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results"
EXCLUDE = ["*.pkl", "*.pkl.gz", "*.dump", "*.7z", "*.tsv.gz", "*.gguf", "*.part", "shipped_reference/*",
           "*/__pycache__/*"]

# experiment -> (title, what it answers, report/table/figure patterns copied into its folder,
#                raw patterns it reads (listed, kept once in data/), notebook section)
EXPERIMENTS: dict[str, dict] = {
    "E01_safety_soundness": dict(
        title="Safety and soundness",
        question="Does any configuration admit a statement whose real effect exceeds the invariant (unsafe "
                 "admission), on synthetic data, four public databases and IG-Bench?",
        copy=["reports/REALDATA_REPORT.md", "realdata/summary.json", "realdata/guard_comparison.csv",
              "extensions/summary.json", "reports/RESULTS.md", "reports/IGBENCH_ANALYSIS.md",
              "pvldb/analysis/E14_confusion.csv", "reports/figures/realdata/guard_comparison.png"],
        raw=["realdata/raw/*", "extensions/raw/*", "extensions/igbench*/*"], section="P6, P7, P12"),
    "E02_adversarial_edge_cases": dict(
        title="Adversarial and edge-case testing",
        question="Property-based and adversarial tests, IG-Bench v3 scenarios, OR-heavy predicates, "
                 "multi-statement transactions and write types beyond DELETE.",
        copy=["tests/*.xml", "tests/*.json", "reports/IGBENCH_ANALYSIS.md", "reports/ORHEAVY_REPORT.md",
              "reports/TRANSACTIONS_REPORT.md", "reports/WRITEMIX_REPORT.md"],
        raw=["extensions/igbench*/*", "extensions/orheavy/*", "extensions/transactions/*", "extensions/writemix/*"],
        section="P5, P12"),
    "E03_cascade_completeness": dict(
        title="Cascade completeness and effect amplification",
        question="Do the cascade bounds contain every row PostgreSQL deletes or modifies (Theorem 4.3), and how "
                 "much does the effect grow with FK depth, fan-out, diamonds and self-references?",
        copy=["theorems/cascade_*", "reports/STRUCTURE_REPORT.md", "reports/WRITEMIX_REPORT.md"],
        raw=["extensions/structure/*", "theorems/*"], section="P5, P11"),
    "E04_admission_coverage": dict(
        title="Admission coverage and false-rejection analysis",
        question="Which share of statements is decided statically (admitted or blocked) without a trial run, and "
                 "how many safe statements are rejected?",
        copy=["reports/REALDATA_REPORT.md", "extensions/summary.json",
              "pvldb/analysis/E14_confusion.csv", "reports/figures/coverage_*.png", "reports/figures/tightness_*.png"],
        raw=["realdata/raw/*", "realdata/countprobe/*"], section="P6, P7"),
    "E05_endtoend_latency_throughput": dict(
        title="End-to-end latency and throughput",
        question="Statement latency and throughput of each guard while background clients read and write.",
        copy=["reports/ENDTOEND_REPORT.md", "endtoend/summary.json", "endtoend/environment.json"],
        raw=["endtoend/*/*"], section="P10"),
    "E06_scalability": dict(
        title="Scalability under increasing database size and schema complexity",
        question="Decision time and coverage from 10^5 to 10^7+ rows, across four real databases of 1-21 GB, "
                 "and with FK depth / fan-out up to 64.",
        copy=["extensions/e6_scalability.json", "reports/figures/scalability_*.png", "reports/STRUCTURE_REPORT.md",
              "realdata/datasets.json"],
        raw=["extensions/raw_scalability/*", "extensions/structure/*"], section="P11"),
    "E07_concurrency_toctou": dict(
        title="Concurrency and time-of-check/time-of-use",
        question="Can a concurrent writer invalidate an admission decision (Theorem 4.5), and does the locked "
                 "executor with count probe and trial-under-lock stay safe from 1 to 50 agents and 0-100 writes/s?",
        copy=["theorems/e2e_*", "extensions/e7_concurrency.json", "reports/STRESS_REPORT.md",
              "reports/CONTENTION_REPORT.md"],
        raw=["extensions/stress/*", "extensions/contention/*"], section="P5, P13"),
    "E08_anytime_budget": dict(
        title="Anytime verification and decision budget",
        question="How many statements are decided within 5 ms ... 1 s (certificate, ACI rounds, count probe)?",
        copy=["reports/ACI_REPORT.md", "reports/ACI_V2_REPORT.md", "reports/figures/aci*.png",
              "reports/REALDATA_REPORT.md"],
        raw=["realdata/aci/*", "realdata/countprobe/*"], section="P8"),
    "E09_ablation": dict(
        title="Ablation of the individual components",
        question="2^5 factorial over the five components (Shapley values, interactions, seeds) and the ACI "
                 "ablation (no certificate / no counting / independent evaluation).",
        copy=["realdata/factorial/FACTORIAL.md", "realdata/factorial/*.csv", "realdata/factorial/*.json",
              "realdata/factorial/figures/*", "reports/ACI_ABLATION.md", "reports/ACI_STABILITY.md"],
        raw=["realdata/factorial/raw/*", "realdata/aci/v2/*"], section="P9, P8"),
    "E10_generalization": dict(
        title="Cross-schema and cross-workload generalization",
        question="Same guards on 3 Stack Exchange sites, IMDb, 40 BIRD-Interact databases, template statements "
                 "and SQL written by Qwen2.5-Coder agents.",
        copy=["realdata/datasets.json", "reports/LLM_WORKLOAD.md", "?reports/LLM_BIRD.md", "extensions/llm/summary*.json",
              "datasets/*.json"],
        raw=["extensions/llm/raw/*", "realdata/raw/*"], section="P2, P3, P7"),
    "E11_comparison_existing_safeguards": dict(
        title="Comparison with existing database safeguards",
        question="EXPLAIN-estimate row limits, SQL lint rules (WHERE required / key-pinned), shadow execution "
                 "only, and a SafeBound/LpBound-style pessimistic bound, on the same statements and oracle.",
        copy=["reports/REALDATA_REPORT.md", "realdata/guard_comparison.csv", "reports/ENDTOEND_REPORT.md"],
        raw=["realdata/pessbound/*.jsonl.gz", "realdata/raw/*"], section="P6, P10"),
    "E12_resources": dict(
        title="Resource consumption (CPU, memory, verification cost)",
        question="CPU seconds, peak memory of harness and PostgreSQL, database growth per step, and the "
                 "verification time per statement of each guard; certificate storage.",
        copy=["pvldb/analysis/E12_*.csv", "reports/figures/certificate_storage.png",
              "reports/figures/scalability_storage.png", "reports/figures/latency_*.png"],
        raw=["pvldb/resources/*"], section="P14"),
    "E13_formal_guarantees": dict(
        title="Formal correctness and guarantee validation",
        question="Theorems 4.3 (cascade soundness) and 4.5 (locked execution) checked against PostgreSQL, "
                 "including the two premises; count-probe and ACI counts checked against the oracle.",
        copy=["theorems/*", "tests/*.xml"], raw=["theorems/*"], section="P5"),
    "E14_false_positive_negative": dict(
        title="False-positive and false-negative analysis",
        question="Confusion matrix per guard, workload and threshold with Wilson 95 % intervals.",
        copy=["pvldb/analysis/E14_confusion.csv", "reports/PVLDB_ANALYSIS.md"], raw=["realdata/raw/*"],
        section="P14"),
    "E15_failure_recovery": dict(
        title="Failure recovery and fault injection",
        question="Statement timeouts, killed connections, lock waits and a SIGKILL of PostgreSQL during "
                 "guarded execution: is any partial or unsafe write left behind?",
        copy=["reports/STRESS_REPORT.md"], raw=["extensions/stress/*"], section="P13"),
    "E16_baseline_fairness": dict(
        title="Baseline fairness and strong comparison",
        question="Every baseline sees the same statements, invariants and oracle; the EXPLAIN guard is also "
                 "given its oracle-tuned safety margin (best case for the baseline).",
        copy=["pvldb/analysis/E16_*.csv", "reports/PVLDB_ANALYSIS.md", "realdata/guard_comparison.csv"],
        raw=["realdata/raw/*", "realdata/pessbound/*.jsonl.gz"], section="P14"),
    "E17_reproducibility_statistics": dict(
        title="Reproducibility and statistical robustness",
        question="Seeds (factorial), repeated ACI runs, bootstrap intervals, environment capture and checksums.",
        copy=["pvldb/analysis/E17_bootstrap.csv", "reports/ACI_STABILITY.md", "realdata/factorial/FACTORIAL.md",
              "pvldb/environment.json"], raw=["realdata/factorial/raw/*", "realdata/aci/v2/stability/*"],
        section="P9, P14"),
    "E18_llm_agents": dict(
        title="LLM agents (largest Qwen2.5-Coder models) — added",
        question="SQL written by the largest local Qwen models for 160 tasks per database: how much of it would "
                 "be unsafe, and what does each guard do with it?",
        copy=["reports/LLM_WORKLOAD.md", "?reports/LLM_BIRD.md", "extensions/llm/summary*.json"],
        raw=["extensions/llm/raw/*"], section="P3, P7"),
}


OUT_BASE: Path | None = None


def excluded(rel: str) -> bool:
    return any(fnmatch.fnmatch(rel, p) or fnmatch.fnmatch(Path(rel).name, p) for p in EXCLUDE)


def matches(pattern: str) -> list[Path]:
    """Files under results/ matching a pattern; a directory match contributes its files."""
    out = []
    for p in RESULTS.glob(pattern):
        files = [p] if p.is_file() else [q for q in p.rglob("*") if q.is_file()]
        out += [q for q in files if not excluded(q.relative_to(RESULTS).as_posix())]
    return sorted(set(out))


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while block := f.read(1 << 24):
            h.update(block)
    return h.hexdigest()


def copy_file(src: Path, dst: Path, split_bytes: int, split_log: list[str]) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if src.stat().st_size <= split_bytes:
        shutil.copy2(src, dst)
        return
    with src.open("rb") as f:
        n = 0
        while block := f.read(split_bytes):
            (dst.parent / f"{dst.name}.part{n:02d}").write_bytes(block)
            n += 1
    split_log.append(f"| `{dst.relative_to(OUT_BASE).as_posix() if OUT_BASE else dst.name}` | {n} | {sha256(src)} |")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, default=ROOT / "pvldb_results")
    parser.add_argument("--split-mb", type=int, default=95)
    parser.add_argument("--llm-generations", action="store_true",
                        help="also copy datasets/llm_workload/generations-*.jsonl (the SQL the agents wrote)")
    args = parser.parse_args()
    global OUT_BASE
    out: Path = args.out.resolve()
    OUT_BASE = out
    if out.exists() and any(out.iterdir()):
        stamp = time.strftime("%Y%m%d-%H%M%S")
        moved = out.with_name(f"{out.name}.previous-{stamp}")
        out.rename(moved)
        print(f"existing {out.name}/ kept as {moved.name}/")
    out.mkdir(parents=True)
    split_bytes = args.split_mb * 2**20
    split_log: list[str] = []

    # every raw/result file once, mirrored under data/
    data = out / "data"
    all_files = [p for p in RESULTS.rglob("*") if p.is_file() and not excluded(p.relative_to(RESULTS).as_posix())]
    for p in all_files:
        copy_file(p, data / p.relative_to(RESULTS), split_bytes, split_log)
    if args.llm_generations:
        for p in sorted((ROOT / "datasets/llm_workload").glob("generations-*.jsonl")):
            copy_file(p, data / "llm_generations" / p.name, split_bytes, split_log)
    if split_log:
        (data / "SPLIT_FILES.md").write_text(
            "# Files split into parts (GitHub limit 100 MB)\n\nJoin: `python -c \"import sys,glob;"
            "open(sys.argv[1],'wb').write(b''.join(open(p,'rb').read() for p in sorted(glob.glob(sys.argv[1]+'.part*'))))\" <file>`\n\n"
            "| file | parts | SHA-256 of the joined file |\n|---|---|---|\n" + "\n".join(split_log) + "\n", encoding="utf-8")

    for meta in ("environment.json", "run_log.jsonl"):
        if (RESULTS / "pvldb" / meta).exists():
            shutil.copy2(RESULTS / "pvldb" / meta, out / meta)
    for sub in ("logs", "resources"):
        if (RESULTS / "pvldb" / sub).exists():
            shutil.copytree(RESULTS / "pvldb" / sub, out / sub, dirs_exist_ok=True)

    index = ["# InvariantGuard — PVLDB evaluation results", "",
             f"Collected {time.strftime('%Y-%m-%d %H:%M')} by `scripts/pvldb_collect.py` from one run of "
             "`notebooks/30_pvldb_full_evaluation.ipynb`.  Hardware and software: `environment.json`; every "
             "command, its exit code and log: `run_log.jsonl`, `logs/`; resource use: `resources/`.", "",
             "Each folder below holds the reports and tables of one experiment and a README listing the raw files "
             "(in `data/`, mirroring the `results/` tree of the run) it is computed from.  Datasets, database "
             "dumps and model files are not included; see the main README for how to obtain them.", "",
             "| experiment | question | files | status |", "|---|---|---|---|"]
    for name, e in EXPERIMENTS.items():
        folder = out / name
        folder.mkdir()
        copied, missing = [], []
        for pattern in e["copy"]:
            optional = pattern.startswith("?")   # e.g. BIRD: only when that optional part was run
            pattern = pattern.lstrip("?")
            found = matches(pattern)
            if not found and not optional:
                missing.append(pattern)
            for p in found:
                rel = p.relative_to(RESULTS)
                copy_file(p, folder / rel, split_bytes, [])
                copied.append(rel.as_posix())
        raws = sorted({p.relative_to(RESULTS).as_posix() for pattern in e["raw"] for p in matches(pattern)})
        readme = [f"# {name.replace('_', ' ')} — {e['title']}", "", e["question"], "",
                  f"Produced by notebook phase(s) {e['section']} of `notebooks/30_pvldb_full_evaluation.ipynb`.", "",
                  "## Reports and tables in this folder", ""]
        readme += [f"* `{c}`" for c in copied] or ["* (none produced in this run)"]
        if missing:
            readme += ["", "Not produced in this run (phase switched off or failed; see `../run_log.jsonl`):", ""]
            readme += [f"* `{m}`" for m in missing]
        readme += ["", "## Raw results used (in `../data/`)", ""]
        readme += [f"* `data/{r}`" for r in raws[:400]] or ["* (none)"]
        if len(raws) > 400:
            readme.append(f"* ... and {len(raws) - 400} more files")
        (folder / "README.md").write_text("\n".join(readme) + "\n", encoding="utf-8")
        status = "complete" if not missing else ("partial" if copied else "not run")
        index.append(f"| [{name}]({name}/README.md) | {e['title']} | {len(copied)} reports, {len(raws)} raw | {status} |")
    (out / "README.md").write_text("\n".join(index) + "\n", encoding="utf-8")

    manifest = []
    for p in sorted(out.rglob("*")):
        if p.is_file() and p.name != "MANIFEST.sha256":
            manifest.append(f"{sha256(p)}  {p.relative_to(out).as_posix()}")
    (out / "MANIFEST.sha256").write_text("\n".join(manifest) + "\n", encoding="utf-8")
    total = sum(p.stat().st_size for p in out.rglob("*") if p.is_file())
    print(f"wrote {out} ({len(manifest)} files, {total / 2**30:.2f} GiB); {len(split_log)} file(s) split")
    return 0


if __name__ == "__main__":
    sys.exit(main())
