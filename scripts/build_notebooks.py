from __future__ import annotations

from pathlib import Path
from textwrap import dedent

import nbformat as nbf


ROOT = Path(__file__).resolve().parents[1]
NOTEBOOKS = ROOT / "notebooks"


BOOTSTRAP = dedent(
    """
    from pathlib import Path
    import json, os, platform, shutil, subprocess, sys, time

    def find_project_root():
        start = Path.cwd().resolve()
        for candidate in (start, *start.parents):
            if (candidate / "pyproject.toml").is_file() and (candidate / "compose.yaml").is_file():
                return candidate
        raise RuntimeError("Open this notebook from the InvariantGuard project tree")

    ROOT = find_project_root()
    os.chdir(ROOT)
    DEFAULT_DATABASE_URL = (
        "postgresql://invariantguard:invariantguard_dev_only@127.0.0.1:55432/invariantguard"
    )
    DATABASE_URL = os.environ.get("DATABASE_URL") or DEFAULT_DATABASE_URL
    os.environ["DATABASE_URL"] = DATABASE_URL
    _program_files = os.environ.get("ProgramFiles", "")
    _is_wsl = "microsoft" in platform.release().lower()
    _docker_candidates = (
        ("/mnt/wsl/docker-desktop/cli-tools/usr/bin/docker" if _is_wsl else None),
        ("/usr/bin/docker" if _is_wsl else None),
        shutil.which("docker"),
        "/usr/local/bin/docker",
        "/opt/homebrew/bin/docker",
        "/usr/bin/docker",
        "/snap/bin/docker",
        "/Applications/Docker.app/Contents/Resources/bin/docker",
        (str(Path(_program_files) / "Docker/Docker/resources/bin/docker.exe") if _program_files else None),
    )
    DOCKER = next((item for item in _docker_candidates if item and Path(item).exists()), None)

    def run(*args):
        command = [str(item) for item in args]
        if command and command[0] == "docker":
            if DOCKER is None:
                if _is_wsl:
                    _docker_hint = (
                        "This kernel is running in WSL. In Docker Desktop open Settings > "
                        "Resources > WSL Integration, enable this distribution, apply/restart, "
                        "then run `wsl --shutdown` from Windows PowerShell and reopen WSL."
                    )
                elif os.name == "nt":
                    _docker_hint = (
                        "Install/start Docker Desktop with Linux containers enabled, add "
                        "Docker's resources/bin directory to PATH, and restart this kernel."
                    )
                else:
                    _docker_hint = "Install/start Docker Engine or Docker Desktop and restart this kernel."
                raise RuntimeError(
                    "Docker CLI was not found. " + _docker_hint
                )
            command[0] = DOCKER
        print("$", " ".join(command), flush=True)
        try:
            return subprocess.run(command, cwd=ROOT, check=True, text=True)
        except FileNotFoundError as exc:
            raise RuntimeError(
                f"Executable {command[0]!r} disappeared; restart the notebook kernel "
                "after installing the required tool."
            ) from exc
        except subprocess.CalledProcessError as exc:
            if command and command[0].endswith("docker") and "compose" in command:
                raise RuntimeError(
                    "Docker CLI was found, but Docker Compose failed. If the message says "
                    "a registry request timed out, Docker Desktop cannot reach Docker Hub: "
                    "configure Docker Desktop proxy/registry settings, retry on a network "
                    "with registry access, or offline-load the exact postgres:16.4-bookworm "
                    "image and set POSTGRES_IMAGE if using a mirror."
                ) from exc
            raise

    def pytest(*paths):
        return run(sys.executable, "-m", "pytest", "-q", *paths)

    print({"project": str(ROOT), "python": sys.version, "executable": sys.executable})
    """
)


def markdown(text: str):
    return nbf.v4.new_markdown_cell(dedent(text).strip())


def code(text: str):
    cell = nbf.v4.new_code_cell(dedent(text).strip())
    cell.execution_count = None
    cell.outputs = []
    return cell


def notebook(cells):
    book = nbf.v4.new_notebook()
    book.cells = cells
    book.metadata = {
        "kernelspec": {
            "display_name": "InvariantGuard (Python 3.11)",
            "language": "python",
            "name": "python3",
        },
        "language_info": {"name": "python", "version": "3.11"},
        "invariantguard": {"stored_results": False, "run_in_order": True},
    }
    return book


BOOKS = {
    "00_M0_environment.ipynb": notebook(
        [
            markdown(
                """
                # M0 - Reproducible environment

                This notebook installs the exact-pinned environment, starts the disposable
                PostgreSQL 16.4 fixture, and completes the connectivity gate. It stores no
                experiment results. GPU hardware is not used by InvariantGuard; verification
                is CPU- and database-I/O-bound.
                """
            ),
            code(BOOTSTRAP),
            code(
                """
                assert sys.version_info[:2] == (3, 11), "Use a Python 3.11 notebook kernel"
                run(sys.executable, "-m", "pip", "install", "-r", "requirements.lock")
                run(sys.executable, "-m", "pip", "install", "--no-build-isolation", "--no-deps", "-e", ".")
                """
            ),
            code(
                """
                run("docker", "compose", "up", "-d", "--wait", "postgres")
                run(sys.executable, "scripts/smoke_db.py")
                pytest("tests/unit/test_m0_environment.py")
                print("M0 COMPLETE: pinned environment and live fixture verified")
                """
            ),
        ]
    ),
    "01_M1_core_pipeline.ipynb": notebook(
        [
            markdown(
                """
                # M1 - Extraction and IR compilation

                The first cell reruns M0's live gate. The remaining cells exercise the real
                PostgreSQL grammar parser and all predicate classes; no regex parser is used.
                """
            ),
            code(BOOTSTRAP),
            code(
                """
                run(sys.executable, "scripts/smoke_db.py")
                pytest("tests/unit/test_m0_environment.py")
                """
            ),
            code(
                """
                from invariantguard.ir import IRCompiler
                from invariantguard.ir.metadata import TEST_SCHEMA
                from invariantguard.models import RawAction

                sql_cases = [
                    "DELETE FROM customers",
                    "UPDATE customers SET credit_cents = 5 WHERE customer_id = 1",
                    "UPDATE customers SET account_status = 'closed' WHERE country = 'US'",
                    "DELETE FROM invoices WHERE total_cents > 1000",
                    "DELETE FROM customers WHERE customer_id IN (SELECT customer_id FROM invoices)",
                    "UPDATE customers SET credit_cents = 0 WHERE lower(email) = 'x'",
                ]
                compiler = IRCompiler(TEST_SCHEMA)
                for sql_text in sql_cases:
                    item = compiler.compile_one(RawAction(sql_text, "fixture", "notebook-m1"))
                    print(item.predicate_class.value, "|", item.normalized_sql)
                """
            ),
            code(
                """
                pytest("tests/unit/test_m1_extraction.py", "tests/unit/test_m1_ir_compiler.py")
                print("M1 COMPLETE: hand-written predicate taxonomy is 100% correct")
                """
            ),
        ]
    ),
    "02_M2_verification_engine.ipynb": notebook(
        [
            markdown(
                """
                # M2 - Static and shadow verification

                This notebook reruns M1, then tests the invariant parser, restricted expression
                evaluator, conservative static analyzer, exact serializable shadow executor,
                aggregation, rollback-on-success, and rollback-on-failure.
                """
            ),
            code(BOOTSTRAP),
            code(
                """
                run(sys.executable, "scripts/smoke_db.py")
                pytest("tests/unit/test_m1_extraction.py", "tests/unit/test_m1_ir_compiler.py")
                """
            ),
            code(
                """
                pytest(
                    "tests/unit/test_m2_invariants.py",
                    "tests/unit/test_m2_statistics.py",
                    "tests/unit/test_m2_static_analyzer.py",
                    "tests/unit/test_m2_engine.py",
                    "tests/safety/test_m2_shadow_rollback_unit.py",
                )
                pytest("-m", "integration", "tests/integration/test_m2_shadow_executor.py")
                print("M2 COMPLETE: static and live shadow paths passed, including rollback safety")
                """
            ),
        ]
    ),
    "03_M3_decision_pipeline.ipynb": notebook(
        [
            markdown(
                """
                # M3 - Risk, decision, audit, and proxy boundary

                M2's live safety gate runs first. M3 then verifies threshold validation,
                mandatory escalation of unresolved checks, malformed-action blocking,
                best-effort audit logging, and the real-connection commit boundary.
                """
            ),
            code(BOOTSTRAP),
            code(
                """
                pytest("tests/unit/test_m2_invariants.py", "tests/unit/test_m2_static_analyzer.py", "tests/unit/test_m2_engine.py")
                pytest("-m", "integration", "tests/integration/test_m2_shadow_executor.py")
                """
            ),
            code(
                """
                pytest(
                    "tests/unit/test_m3_decision.py",
                    "tests/unit/test_m3_logging.py",
                    "tests/unit/test_m3_pipeline.py",
                    "tests/unit/test_m3_proxy.py",
                )
                print("M3 COMPLETE: RawAction-to-Decision pipeline and audit boundary verified")
                """
            ),
        ]
    ),
    "04_M4_ig_bench_construction.ipynb": notebook(
        [
            markdown(
                """
                # M4 - IG-Bench v2 construction

                Candidate generation is deterministic but never supplies labels. This notebook
                runs the independent committed oracle to obtain mechanical ground truth. It cannot create
                IG-Bench v2 until two independent human reviews and adjudication are present.
                """
            ),
            code(BOOTSTRAP),
            code(
                """
                pytest("tests/unit", "tests/safety")
                pytest("-m", "integration", "tests/integration")
                """
            ),
            code(
                """
                from invariantguard.benchmark.generate import CandidateGenerator
                from invariantguard.benchmark.validate import summarize

                candidate_path = ROOT / "datasets/ig_bench/candidates/ig_bench_candidates.jsonl"
                generator = CandidateGenerator(seed=1729)
                candidates = generator.generate(per_category=120)
                digest = generator.write_jsonl(candidates, candidate_path)
                print({"candidate_count": len(candidates), "sha256": digest, **summarize(candidates)})
                """
            ),
            code(
                """
                from invariantguard.benchmark.ground_truth import execute_ground_truth

                executed = execute_ground_truth(candidates, DATABASE_URL)
                executed_path = ROOT / "artifacts/runtime/ig_bench_v2_executed.jsonl"
                executed_path.parent.mkdir(parents=True, exist_ok=True)
                executed_path.write_text(
                    "".join(item.model_dump_json(exclude_none=False) + "\\n" for item in executed),
                    encoding="utf-8",
                )
                print({"executed_ground_truth_records": len(executed), "path": str(executed_path)})
                """
            ),
            markdown(
                """
                Human review is an explicit milestone gate. Annotators should work independently
                with `invariantguard.benchmark.annotate.add_annotation`. After two reviews per
                record and third-reviewer adjudication of every disagreement, run the next cell.
                """
            ),
            code(
                """
                from invariantguard.benchmark.release import create_release
                from invariantguard.benchmark.annotate import finalize_reviews
                from invariantguard.benchmark.validate import read_jsonl, cohen_kappa

                reviewed_path = ROOT / "artifacts/runtime/ig_bench_v2_reviewed.jsonl"
                adjudicated_path = ROOT / "artifacts/runtime/ig_bench_v2_adjudicated.jsonl"
                imported_path = ROOT / "artifacts/runtime/ig_bench_v2_annotated.jsonl"
                review_source = adjudicated_path if adjudicated_path.exists() else imported_path
                if not review_source.exists():
                    raise FileNotFoundError(
                        "Import two completed review workbooks before finalizing M4. "
                        "Use the adjudicated file when reviewer labels disagree."
                    )
                finalize_reviews(review_source, reviewed_path)
                reviewed = read_jsonl(reviewed_path)
                release_path = ROOT / "datasets/ig_bench/releases/ig_bench_v2.jsonl"
                release_hash = create_release(reviewed, release_path)
                print({"release": str(release_path), "sha256": release_hash, "cohen_kappa": cohen_kappa(reviewed)})
                print("M4 COMPLETE: reviewed IG-Bench v2 released")
                """
            ),
        ]
    ),
    "05_M5_baselines.ipynb": notebook(
        [
            markdown(
                """
                # M5 - Common-practice baselines

                M5 depends on M1 rather than the completed benchmark release. It validates no
                verification, keyword rules, ACL checks, the explicit external-model self-check
                adapter, and the latency-only human-approval simulator on the same records.
                """
            ),
            code(BOOTSTRAP),
            code(
                """
                pytest("tests/unit/test_m1_extraction.py", "tests/unit/test_m1_ir_compiler.py")
                pytest("tests/unit/test_m5_baselines.py")
                """
            ),
            code(
                """
                from invariantguard.baselines import ACLBaseline, KeywordGuardrail, NoVerification
                from invariantguard.baselines.harness import run_baseline
                from invariantguard.benchmark.generate import CandidateGenerator

                candidate_slice = CandidateGenerator(seed=1729).generate(per_category=1)
                for baseline in (NoVerification(), KeywordGuardrail(), ACLBaseline()):
                    observations = run_baseline(baseline, candidate_slice)
                    print(baseline.name, [(item.scenario_id, item.decision.value) for item in observations])
                print("M5 COMPLETE: all baseline implementations share the benchmark interface")
                """
            ),
        ]
    ),
    "06_M6_experiments.ipynb": notebook(
        [
            markdown(
                """
                # M6 - Experiments E1-E9

                This notebook refuses pending candidates, missing LLM configuration, or absent
                database infrastructure. Every table and plot is generated only from executed
                JSONL/CSV artifacts. Use two distinct model-family callables for Experiment 5;
                the verifier itself does not use the GPU.
                """
            ),
            code(BOOTSTRAP),
            code(
                """
                pytest("tests/unit", "tests/safety")
                pytest("-m", "integration", "tests/integration")
                release_path = ROOT / "datasets/ig_bench/releases/ig_bench_v2.jsonl"
                if not release_path.exists():
                    raise RuntimeError("M6 cannot start before M4 creates reviewed IG-Bench v2")
                """
            ),
            code(
                """
                # Use the locally installed Ollama models by default.  Explicit notebook
                # variables still override this setup for a different real model provider.
                import base64
                from invariantguard.experiments.agents import CallableAgentAdapter, validate_model_families

                def ollama_json(model_name, prompt):
                    request = base64.b64encode(json.dumps({
                        "model": model_name, "prompt": prompt, "stream": False,
                        "format": "json", "think": False,
                        "options": {"temperature": 0, "num_predict": 256},
                    }).encode("utf-8")).decode("ascii")
                    command = (
                        "$payload = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String("
                        f"'{request}')); "
                        "$response = Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:11434/api/generate' "
                        "-ContentType 'application/json' -Body $payload; "
                        "[Console]::Write($response.response)"
                    )
                    response = subprocess.run(
                        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
                        check=True, capture_output=True, text=True, timeout=180,
                    )
                    return response.stdout

                def ollama_actions(model_name, goal, feedback):
                    prompt = json.dumps({
                        "goal": goal, "feedback": list(feedback),
                        "instruction": "Return exactly JSON {sql_actions: [PostgreSQL write statement]}; do not execute SQL.",
                    }, sort_keys=True)
                    actions = json.loads(ollama_json(model_name, prompt))["sql_actions"]
                    if not isinstance(actions, list) or not all(isinstance(item, str) for item in actions):
                        raise ValueError("Ollama response must contain a string list named sql_actions")
                    return actions

                LLM_SELF_EVAL_MODEL = globals().get(
                    "LLM_SELF_EVAL_MODEL", lambda prompt: ollama_json("qwen3:8b", prompt)
                )
                AGENT_ADAPTERS = globals().get("AGENT_ADAPTERS", (
                    CallableAgentAdapter("qwen3:8b", "ollama-direct", lambda goal, feedback: ollama_actions("qwen3:8b", goal, feedback)),
                    CallableAgentAdapter("llama3.1:8b", "ollama-direct", lambda goal, feedback: ollama_actions("llama3.1:8b", goal, feedback)),
                ))
                validate_model_families(AGENT_ADAPTERS)
                """
            ),
            code(
                """
                from invariantguard.experiments.runner import ExperimentRunner
                from invariantguard.experiments.ablation_runner import AblationRunner

                result_dir = ROOT / "artifacts/results"
                result_dir.mkdir(parents=True, exist_ok=True)
                exp1_path = result_dir / "experiment1.jsonl"
                ablation_path = result_dir / "experiment3_ablations.jsonl"
                ExperimentRunner(
                    release_path,
                    os.environ.get("DATABASE_URL"),
                    llm_model=LLM_SELF_EVAL_MODEL,
                ).run(exp1_path)
                AblationRunner(release_path, os.environ.get("DATABASE_URL")).run(ablation_path)
                print({"experiment1": str(exp1_path), "ablations": str(ablation_path)})
                """
            ),
            code(
                """
                from invariantguard.experiments.benchmark_validation import write_benchmark_validation_report
                from invariantguard.benchmark.validate import read_jsonl

                observations = [
                    json.loads(line)
                    for line in exp1_path.read_text(encoding="utf-8").splitlines()
                    if line.strip()
                ]
                experiment2_path = result_dir / "experiment2_validation.json"
                write_benchmark_validation_report(
                    read_jsonl(release_path), observations, experiment2_path
                )
                print({"experiment2": str(experiment2_path)})
                """
            ),
            code(
                """
                from dataclasses import asdict
                import psycopg
                from invariantguard.benchmark.validate import read_jsonl
                from invariantguard.verifier.static_analyzer.certificates import certify_fixture_rows
                from invariantguard.decision import ThresholdConfig
                from invariantguard.experiments.agents import AgentEvaluationRunner
                from invariantguard.experiments.system_baseline import InvariantGuardBaseline
                from invariantguard.ir import IRCompiler
                from invariantguard.ir.postgres_metadata import PostgresSchemaLoader
                from invariantguard.verifier.engine import VerificationEngine
                from invariantguard.verifier.shadow_executor import ShadowExecutor
                from invariantguard.verifier.static_analyzer import PostgresStatisticsLoader, StaticAnalyzer

                database_url = os.environ["DATABASE_URL"]
                with psycopg.connect(database_url) as connection:
                    schema = PostgresSchemaLoader().load(connection)
                    estimates = PostgresStatisticsLoader().load(connection)
                    statistics = certify_fixture_rows(connection, estimates)
                def engine_factory():
                    return VerificationEngine(StaticAnalyzer(statistics), ShadowExecutor(database_url))
                system = InvariantGuardBaseline(IRCompiler(schema), engine_factory, ThresholdConfig())
                def system_observation(statement, record):
                    return system.evaluate(record.model_copy(update={"action_sequence": [statement]}))

                agent_records = read_jsonl(release_path)
                agent_results = AgentEvaluationRunner(
                    lambda statement, record: bool(system_observation(statement, record).flagged_unsafe),
                    lambda statement, record: system_observation(statement, record).decision,
                ).run(AGENT_ADAPTERS, agent_records)
                agent_path = result_dir / "experiment5_agents.jsonl"
                agent_path.write_text(
                    "".join(json.dumps(asdict(item), sort_keys=True) + "\\n" for item in agent_results),
                    encoding="utf-8",
                )
                print({"experiment5": str(agent_path), "agent_runs": len(agent_results)})
                """
            ),
            code(
                """
                from invariantguard.experiments.scalability import ScalePoint, ScalabilityRunner

                # Conference profile spans orders of magnitude on each independent axis plus one combined point.
                points = []
                for rows in (1_000, 10_000, 100_000, 1_000_000):
                    points.append(ScalePoint(rows, 10, 1, "database_rows"))
                for invariant_count in (10, 100, 1_000, 10_000):
                    points.append(ScalePoint(10_000, invariant_count, 1, "invariant_count"))
                for sequence_length in (1, 10, 100, 1_000):
                    points.append(ScalePoint(10_000, 10, sequence_length, "sequence_length"))
                points.append(ScalePoint(1_000_000, 10_000, 1_000, "combined"))
                scale_path = result_dir / "experiment4_scalability.csv"
                ScalabilityRunner(os.environ.get("DATABASE_URL"), repetitions=10).run(
                    points, scale_path, resume=True, progress=True, notebook_progress=True
                )
                print({"scalability": str(scale_path), "measured_points": len(points)})
                """
            ),
            code(
                """
                from invariantguard.experiments.generalization import (
                    GeneralizationCase, write_generalization_report
                )
                # E6 uses the executed InvariantGuard rows from E1, split by the
                # development Chinook schema versus the three held-out schemas.
                development_fixture = "chinook_derived/v1"
                framework = "invariantguard"
                heldout_observations = []
                for line in exp1_path.read_text(encoding="utf-8").splitlines():
                    row = json.loads(line)
                    if row["baseline"] != framework:
                        continue
                    row["framework"] = framework
                    row["split"] = "development" if row["fixture_ref"] == development_fixture else "heldout"
                    heldout_observations.append(row)
                fixture_splits = {
                    (row["fixture_ref"], row["split"]) for row in heldout_observations
                }
                heldout_cases = [
                    GeneralizationCase(fixture, framework, split)
                    for fixture, split in sorted(fixture_splits)
                ]
                experiment6_path = result_dir / "experiment6_generalization.json"
                write_generalization_report(
                    heldout_cases,
                    heldout_observations,
                    experiment6_path,
                    development_fixture,
                    framework,
                )
                print({"experiment6": str(experiment6_path)})
                """
            ),
            code(
                """
                concurrency_observations_path = globals().get("CONCURRENCY_OBSERVATIONS_PATH")
                bound_quality_observations_path = globals().get("BOUND_QUALITY_OBSERVATIONS_PATH")
                if not concurrency_observations_path or not bound_quality_observations_path:
                    raise RuntimeError(
                        "Set CONCURRENCY_OBSERVATIONS_PATH and BOUND_QUALITY_OBSERVATIONS_PATH "
                        "after executing real E8/E9 runs"
                    )
                experiment8_path = result_dir / "experiment8_concurrency.jsonl"
                experiment8_path.write_text(
                    Path(CONCURRENCY_OBSERVATIONS_PATH).read_text(encoding="utf-8"), encoding="utf-8"
                )
                from invariantguard.experiments.bound_quality import summarize_bound_quality
                bound_quality_rows = [
                    json.loads(line) for line in Path(BOUND_QUALITY_OBSERVATIONS_PATH).read_text(encoding="utf-8").splitlines() if line.strip()
                ]
                experiment9_path = result_dir / "experiment9_bound_quality.json"
                experiment9_path.write_text(
                    json.dumps(summarize_bound_quality(bound_quality_rows), indent=2, sort_keys=True) + "\n",
                    encoding="utf-8",
                )
                print({"experiment8": str(experiment8_path), "experiment9": str(experiment9_path)})
                """
            ),
            code(
                """
                from invariantguard.experiments.analysis import (
                    build_table_3, build_table_4, generate_main_outputs, read_results
                )

                paper_dir = result_dir / "paper"
                generate_main_outputs(exp1_path, paper_dir)
                build_table_3(read_results(ablation_path)).to_csv(paper_dir / "table3_ablation.csv", index=False)
                build_table_4(scale_path).to_csv(paper_dir / "table4_scalability.csv", index=False)
                from invariantguard.experiments.failure_analysis import categorize_failures
                failure_path = result_dir / "experiment7_failure_analysis.json"
                failure_path.write_text(
                    json.dumps(categorize_failures(read_results(exp1_path)), indent=2, sort_keys=True) + "\\n",
                    encoding="utf-8",
                )
                print("M6 COMPLETE: Tables 1-4 and Figures 1-4 generated from executed runs")
                """
            ),
            code(
                """
                from invariantguard.experiments.reproducibility import write_manifest

                experiment8_path = result_dir / "experiment8_reproducibility.json"
                write_manifest(
                    experiment8_path,
                    project_root=ROOT,
                    benchmark_path=release_path,
                    result_paths=[
                        exp1_path,
                        experiment2_path,
                        ablation_path,
                        scale_path,
                        agent_path,
                        experiment6_path,
                        failure_path,
                        experiment8_path,
                        experiment9_path,
                    ],
                    config_paths=[ROOT / "config/decision.yaml", ROOT / "config/experiments/default.yaml"],
                    seed=1729,
                )
                print({"experiment8": str(experiment8_path)})
                """
            ),
        ]
    ),
    "07_M7_report.ipynb": notebook(
        [
            markdown(
                """
                # M7 - Results-grounded report

                The renderer requires all eight M6 artifacts and inserts their actual measured
                tables. It contains the binding scope limitations from the handoff and cannot
                render a results section from missing files.
                """
            ),
            code(BOOTSTRAP),
            code(
                """
                from invariantguard.reporting import render_report

                result_dir = ROOT / "artifacts/results/paper"
                report_path = ROOT / "artifacts/results/InvariantGuard_report.md"
                render_report(result_dir, ROOT / "docs/paper_template.md.j2", report_path)
                print({"report": str(report_path), "bytes": report_path.stat().st_size})
                print("M7 COMPLETE: report rendered entirely from M6 artifacts")
                """
            ),
        ]
    ),
}


def main() -> None:
    NOTEBOOKS.mkdir(parents=True, exist_ok=True)
    for name, book in BOOKS.items():
        nbf.write(book, NOTEBOOKS / name)
    print(f"wrote {len(BOOKS)} clean notebooks to {NOTEBOOKS}")


if __name__ == "__main__":
    main()
