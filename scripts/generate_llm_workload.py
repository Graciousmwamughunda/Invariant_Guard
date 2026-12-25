"""E9 step 1: let an LLM agent write SQL for natural-language database tasks.

Builds the task list (deterministic; written to datasets/llm_workload/tasks-<workload>.jsonl)
and sends every task to the Claude Messages API.  Each answer is appended to
datasets/llm_workload/generations-<workload>.jsonl, the cache that
scripts/run_llm_workload.py evaluates offline.  Tasks already in the cache
for the same model and prompt are skipped, so the script can be re-run after
an interruption without paying twice.

Backends:
  --backend anthropic (default)  Claude Messages API; the SDK reads credentials from the
                                 environment (`ant auth login` or ANTHROPIC_API_KEY).
  --backend local                an open-weights GGUF model run locally with llama.cpp
                                 (llama-cpp-python), greedy decoding; JSON-schema constrained only
                                 with --grammar; e.g. --model-path models/qwen2.5-coder-7b-instruct-q4_k_m.gguf
                                 (the model name recorded is the file name without .gguf).
  --backend ollama               a model served by a local Ollama server (--ollama-url, default
                                 http://localhost:11434), greedy decoding, fixed seed; --model is the
                                 Ollama tag (e.g. qwen2.5-coder:14b), recorded as ollama-qwen2.5-coder-14b
                                 with the model's digest, so these answers never mix with llama.cpp ones.

Workloads: synthetic, stackexchange (= dba.stackexchange.com), se-unix, se-superuser,
se-askubuntu, imdb (real public datasets; import them first, see RUN_EXPERIMENTS.md).

    python scripts/generate_llm_workload.py --dry-run          # tasks + prompt, no API call
    python scripts/generate_llm_workload.py                    # both workloads, 160 tasks each
    python scripts/generate_llm_workload.py --workloads stackexchange --limit 10
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from invariantguard.experiments.research import llm_workload as L  # noqa: E402
from invariantguard.experiments.research.realdata import DATASETS, LLM_WORKLOADS  # noqa: E402
from invariantguard.experiments.research.run import admin_url  # noqa: E402
from invariantguard.experiments.research.workloads import database_url  # noqa: E402

OUT = ROOT / "datasets/llm_workload"
DATABASES = {"synthetic": ("ig_exp_synthetic", ["synth"]),
             **{w: (DATASETS[d].database, DATASETS[d].schemas) for w, d in LLM_WORKLOADS.items()}}


def load_cache(path: Path) -> dict[tuple[str, str], dict]:
    cache = {}
    if path.exists():
        for line in path.open(encoding="utf-8"):
            if line.strip():
                record = json.loads(line)
                cache[(record["task_id"], record["prompt_hash"])] = record
    return cache


def main() -> int:
    cfg = yaml.safe_load((ROOT / "config/experiments.yaml").read_text()).get("llm_workload", {})
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--workloads", nargs="*", default=["synthetic", "stackexchange"], choices=list(DATABASES))
    parser.add_argument("--tasks", type=int, default=cfg.get("tasks_per_workload", 160))
    parser.add_argument("--seed", type=int, default=cfg.get("seed", 20261207))
    parser.add_argument("--model", default=cfg.get("model", "claude-opus-5-5"))
    parser.add_argument("--effort", default=cfg.get("effort", "medium"), choices=["low", "medium", "high", "xhigh", "max"])
    parser.add_argument("--limit", type=int, default=None, help="call the API for at most this many new tasks")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--no-fallbacks", action="store_true", help="do not request server-side refusal fallbacks")
    parser.add_argument("--dry-run", action="store_true", help="write the tasks and print one prompt; no API call")
    parser.add_argument("--backend", choices=["anthropic", "local", "ollama"], default="anthropic")
    parser.add_argument("--model-path", default=None, help="GGUF file for --backend local")
    parser.add_argument("--threads", type=int, default=2,
                        help="llama.cpp CPU threads (local backend; 2 measured fastest while PostgreSQL shares the CPU)")
    parser.add_argument("--grammar", action="store_true", help="JSON-schema constrained decoding (slow on CPU)")
    parser.add_argument("--n-ctx", type=int, default=8192)
    parser.add_argument("--gpu-layers", type=int, default=0,
                        help="layers offloaded to the GPU (local backend; needs a CUDA/Vulkan build of llama-cpp-python; "
                             "-1 = all). 0 = CPU only, as for the shipped results; GPU answers can differ slightly")
    parser.add_argument("--ollama-url", default="http://localhost:11434")
    parser.add_argument("--ollama-timeout", type=float, default=900.0, help="seconds per answer (ollama backend)")
    parser.add_argument("--max-tokens", type=int, default=1024, help="answer length limit (ollama backend)")
    args = parser.parse_args()
    llm = None
    ollama_info = None
    ollama_tag = None
    if args.backend == "ollama":
        ollama_tag = args.model
        if args.dry_run:
            args.model = L.ollama_model_name(ollama_tag)
        else:
            try:
                ollama_info = L.ollama_model_info(args.ollama_url, ollama_tag)
            except LookupError as exc:
                parser.error(str(exc))
            except OSError as exc:
                parser.error(f"Ollama server not reachable at {args.ollama_url} ({exc}); start Ollama first")
            args.model = L.ollama_model_name(ollama_tag)
            print(f"[E9] Ollama {ollama_info['ollama_version']}: {ollama_info['ollama_model']} "
                  f"digest {str(ollama_info['ollama_digest'])[:12]} {ollama_info['quantization']} "
                  f"{ollama_info['parameter_size']}")
        args.workers = 1
    if args.backend == "local":
        if not args.model_path:
            parser.error("--backend local needs --model-path")
        args.model = Path(args.model_path).name.removesuffix(".gguf")
        args.workers = 1

    OUT.mkdir(parents=True, exist_ok=True)
    client = None
    for workload in args.workloads:
        dbname, schemas = DATABASES[workload]
        url = database_url(admin_url(), dbname)
        try:
            tasks = L.build_tasks(workload, url, args.seed, args.tasks)
            system = L.SYSTEM_PROMPT.format(schema=L.schema_description(url, schemas, workload))
            if args.backend in ("local", "ollama"):
                system += L.LOCAL_JSON_SUFFIX
        except Exception as exc:  # noqa: BLE001
            print(f"[E9] {workload}: database {dbname} not available ({exc}); prepare it first "
                  "(scripts/prepare_databases.py / run_correctness.py)")
            continue
        task_path = OUT / f"tasks-{workload}.jsonl"
        if task_path.exists():
            old_ids = [json.loads(x)["task_id"] for x in task_path.open(encoding="utf-8") if x.strip()]
            if old_ids != [t.task_id for t in tasks]:
                print(f"[E9] {workload}: the task list differs from {task_path.name} (other seed, count or "
                      "database?); the file is replaced, cached answers of other tasks are kept but not evaluated")
        with task_path.open("w", encoding="utf-8") as f:
            for task in tasks:
                f.write(json.dumps({**L.asdict(task), "prompt_version": L.PROMPT_VERSION, "seed": args.seed}) + "\n")
        (OUT / f"system-prompt-{workload}{'-local' if args.backend in ('local', 'ollama') else ''}.txt").write_text(
            system, encoding="utf-8")
        cache_path = OUT / f"generations-{workload}.jsonl"
        cache = load_cache(cache_path)
        todo = [t for t in tasks if (t.task_id, L.prompt_hash(system, t, args.model)) not in cache]
        print(f"[E9] {workload}: {len(tasks)} tasks, {len(tasks) - len(todo)} cached, {len(todo)} to generate "
              f"(model {args.model}, effort {args.effort})")
        if args.dry_run:
            print("---- system prompt ----\n" + system[:3000] + ("\n..." if len(system) > 3000 else ""))
            print("---- first tasks ----\n" + "\n".join(f"[{t.category}] {t.text}" for t in tasks[:8]))
            continue
        if args.limit is not None:
            todo = todo[: args.limit]
        if not todo:
            continue
        failures = 0
        started = time.perf_counter()
        if args.backend == "ollama":
            errors = 0
            with cache_path.open("a", encoding="utf-8") as out:
                for n, task in enumerate(todo, 1):
                    try:
                        record = L.generate_ollama(args.ollama_url, ollama_tag, system, task, seed=0,
                                                   num_ctx=args.n_ctx, max_tokens=args.max_tokens,
                                                   grammar=args.grammar, timeout=args.ollama_timeout)
                    except (OSError, ValueError) as exc:  # nothing cached: a re-run retries the task
                        errors += 1
                        print(f"[E9]   {task.task_id}: Ollama error {type(exc).__name__}: {str(exc)[:160]}")
                        if errors >= 5 and errors == n:
                            print("[E9] the first 5 calls failed; stopping (is Ollama running?)")
                            return 2
                        continue
                    record.update({"workload": workload, "category": task.category, "task": task.text,
                                   "prompt_hash": L.prompt_hash(system, task, args.model),
                                   "prompt_version": L.PROMPT_VERSION, "effort": None, **ollama_info,
                                   "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
                    out.write(json.dumps(record) + "\n")
                    out.flush()
                    if n % 10 == 0 or n == len(todo):
                        print(f"[E9]   {workload}: {n}/{len(todo)} ({time.perf_counter() - started:.0f}s)", flush=True)
            print(f"[E9] {workload}: done, {errors} errors (re-run to retry them)")
            continue
        if args.backend == "local":
            if llm is None:
                from llama_cpp import Llama

                llm = Llama(model_path=args.model_path, n_ctx=args.n_ctx, n_threads=args.threads, seed=0,
                            n_gpu_layers=args.gpu_layers, verbose=False)
            with cache_path.open("a", encoding="utf-8") as out:
                for n, task in enumerate(todo, 1):
                    record = L.generate_local(llm, args.model, system, task, grammar=args.grammar)
                    record.update({"workload": workload, "category": task.category, "task": task.text,
                                   "prompt_hash": L.prompt_hash(system, task, args.model),
                                   "prompt_version": L.PROMPT_VERSION, "effort": None,
                                   "model_file_bytes": Path(args.model_path).stat().st_size,
                                   "llama_threads": args.threads, "llama_gpu_layers": args.gpu_layers,
                                   "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
                    out.write(json.dumps(record) + "\n")
                    out.flush()
                    if n % 10 == 0 or n == len(todo):
                        print(f"[E9]   {workload}: {n}/{len(todo)} ({time.perf_counter() - started:.0f}s)", flush=True)
            print(f"[E9] {workload}: done")
            continue
        if client is None:
            import anthropic

            client = anthropic.Anthropic()

        def work(task: L.Task) -> dict:
            record = L.generate_one(client, args.model, system, task, effort=args.effort,
                                    fallbacks=not args.no_fallbacks)
            return {**record, "workload": workload, "category": task.category, "task": task.text,
                    "prompt_hash": L.prompt_hash(system, task, args.model), "prompt_version": L.PROMPT_VERSION,
                    "effort": args.effort, "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}

        import anthropic

        with cache_path.open("a", encoding="utf-8") as out, ThreadPoolExecutor(args.workers) as pool:
            futures = {pool.submit(work, t): t for t in todo}
            for n, future in enumerate(as_completed(futures), 1):
                task = futures[future]
                try:
                    record = future.result()
                except anthropic.AuthenticationError:
                    print("[E9] authentication failed: run `ant auth login` or set ANTHROPIC_API_KEY, then re-run "
                          "(already generated answers are kept).")
                    pool.shutdown(cancel_futures=True)
                    return 2
                except anthropic.APIError as exc:
                    failures += 1
                    print(f"[E9]   {task.task_id}: API error {type(exc).__name__}: {str(exc)[:160]}")
                    continue
                out.write(json.dumps(record) + "\n")
                out.flush()
                if n % 20 == 0 or n == len(todo):
                    print(f"[E9]   {workload}: {n}/{len(todo)} ({time.perf_counter() - started:.0f}s)")
        print(f"[E9] {workload}: done, {failures} API errors (re-run to retry them)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
