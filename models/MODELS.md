# Local open-weights models used for E9 (not packaged; download with RUN_EXPERIMENTS.md)

| file | source | licence | SHA-256 (verified against the Hugging Face LFS metadata, 2026-12-07) |
|---|---|---|---|
| qwen2.5-coder-3b-instruct-q4_k_m.gguf | https://huggingface.co/Qwen/Qwen2.5-Coder-3B-Instruct-GGUF | Qwen Research License | 724fb256bec1ff062b2f65e4569e871ad2e95ab2a3989723d1769c54294730b7 |
| qwen2.5-coder-7b-instruct-q4_k_m.gguf | https://huggingface.co/Qwen/Qwen2.5-Coder-7B-Instruct-GGUF | Apache 2.0 | 509287f78cb4d4cf6b3843734733b914b2c158e43e22a7f4bf5e963800894d3c |

Runtime: llama-cpp-python 0.3.38 (built from source, CPU), greedy decoding (temperature 0),
no grammar (JSON is extracted from the answer text; `--grammar` turns on JSON-schema constrained decoding), n_ctx 8192.

Larger models used by notebook 30 (SHA-256 from the Hugging Face file listing; the notebook verifies
each file after download):

| file | source | licence | SHA-256 |
|---|---|---|---|
| qwen2.5-coder-14b-instruct-q4_k_m.gguf | https://huggingface.co/Qwen/Qwen2.5-Coder-14B-Instruct-GGUF | Apache 2.0 | c1e659736d89ac1065fb495330fb824d94001974a4bfa78e7270e43476a8d940 |
| qwen2.5-coder-32b-instruct-q4_k_m.gguf | https://huggingface.co/Qwen/Qwen2.5-Coder-32B-Instruct-GGUF | Apache 2.0 | 4d64b316b5e6319d9613e0d97935d9ebd631fc7e334da400d00085eca749d085 |
