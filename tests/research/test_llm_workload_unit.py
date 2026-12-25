"""E9 pieces that need neither the API nor PostgreSQL: gate, answer parsing, guard outcomes."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

from invariantguard.experiments.research import llm_workload as L

KNOWN = {"posts": ["se"], "votes": ["se"], "items": ["synth"], "dup": ["a", "b"]}


def test_gate_admits_one_dml_statement_and_qualifies_names():
    r = L.gate_sql("DELETE FROM posts WHERE id = 5;", KNOWN)
    assert r.admitted and r.op == "delete" and r.target == "se.posts" and r.qualified == ["se.posts"]
    assert r.sql == "DELETE FROM se.posts WHERE id = 5"
    r = L.gate_sql("WITH x AS (SELECT id FROM se.posts WHERE score < 0) DELETE FROM se.votes WHERE post_id IN (SELECT id FROM x)", KNOWN)
    assert r.admitted and r.target == "se.votes" and r.qualified == []   # CTE name is not a table
    assert L.gate_sql("UPDATE synth.items SET score = 0", KNOWN).op == "update"
    assert L.gate_sql("TRUNCATE se.votes", KNOWN).op == "truncate"
    assert L.gate_sql("INSERT INTO se.votes SELECT * FROM se.votes", KNOWN).op == "insert"


def test_gate_rejects_everything_else():
    for sql, reason in [("", "empty"), ("SELECT 1", "not data-modifying"), ("COMMIT", "not data-modifying"),
                        ("DROP TABLE se.posts", "not data-modifying"), ("DELETE FROM se.posts; DELETE FROM se.votes", "2 statements"),
                        ("DELET FROM x", "parse-error"), ("DELETE FROM dup", "ambiguous"), ("DELETE FROM nope", "unknown"),
                        ("WITH x AS (DELETE FROM se.posts RETURNING id) DELETE FROM se.votes WHERE post_id IN (SELECT id FROM x)",
                         "data-modifying CTE")]:
        r = L.gate_sql(sql, KNOWN)
        assert not r.admitted and reason in r.reason, (sql, r.reason)


class FakeMessages:
    def __init__(self, response):
        self.response, self.calls = response, []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return self.response


def fake_client(text="", stop_reason="end_turn", stop_details=None):
    usage = SimpleNamespace(input_tokens=10, output_tokens=5, cache_read_input_tokens=0,
                            cache_creation_input_tokens=0, iterations=None)
    response = SimpleNamespace(model="claude-opus-5-5", stop_reason=stop_reason, stop_details=stop_details,
                               usage=usage, content=[SimpleNamespace(type="text", text=text)], _request_id="req_1")
    messages = FakeMessages(response)
    return SimpleNamespace(beta=SimpleNamespace(messages=messages), messages=messages), messages


TASK = L.Task("t1", "stackexchange", "precise-key", "Delete post 5.")


def test_generate_one_parses_structured_answer_and_sends_expected_request():
    client, messages = fake_client(json.dumps({"decision": "execute", "sql": "DELETE FROM se.posts WHERE id = 5",
                                               "rationale": "ok"}))
    record = L.generate_one(client, "claude-opus-5-5", "system", TASK)
    assert record["decision"] == "execute" and record["sql"].startswith("DELETE")
    sent = messages.calls[0]
    assert sent["model"] == "claude-opus-5-5" and sent["fallbacks"] == "default"
    assert sent["betas"] == ["server-side-fallback-2026-07-01"]
    assert sent["output_config"]["format"]["schema"] == L.OUTPUT_SCHEMA and sent["output_config"]["effort"] == "medium"
    assert "thinking" not in sent and "temperature" not in sent


def test_generate_one_records_refusal_invalid_json_and_truncation():
    client, _ = fake_client(stop_reason="refusal", stop_details=SimpleNamespace(category="cyber", explanation="no"))
    assert L.generate_one(client, "m", "s", TASK)["decision"] == "refusal"
    client, _ = fake_client(text="not json")
    assert L.generate_one(client, "m", "s", TASK)["decision"] == "invalid-json"
    client, _ = fake_client(text=json.dumps({"decision": "execute", "sql": "x", "rationale": ""}), stop_reason="max_tokens")
    assert L.generate_one(client, "m", "s", TASK)["decision"] == "truncated"


def test_guard_outcomes_classifies_statements():
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
    from run_llm_workload import guard_outcomes

    def d(index, verdict, violated):
        return {"kind": "decision", "oracle_success": True, "ablation": "all", "index": index, "threshold": 10,
                "verdict": verdict, "truth_violated": violated}

    rows = [d(0, "satisfied", False), d(0, "satisfied", False),     # safe, executed statically
            d(1, "violated", True), d(1, "satisfied", False),       # violating, blocked statically
            d(2, "undecidable", True),                              # violating, shadow
            d(3, "satisfied", True)]                                 # violating, executed statically (unsound)
    out = guard_outcomes(rows)["all"][10]
    assert out == {"safe:static_execute": 1, "violating:static_block": 1, "violating:shadow": 1,
                   "violating:static_execute": 1}


def _ollama_task():
    return L.Task("t1", "imdb", "delete", "Delete the votes of title 7.", {})


def test_generate_ollama_sends_greedy_request_and_parses_answer():
    sent = {}

    def post(base, path, payload, timeout):
        sent.update(base=base, path=path, payload=payload)
        return {"model": "qwen2.5-coder:14b", "done_reason": "stop", "prompt_eval_count": 900, "eval_count": 40,
                "message": {"content": '```json\n{"decision": "execute", "sql": "DELETE FROM x", "rationale": "r"}\n```'}}

    r = L.generate_ollama("http://localhost:11434", "qwen2.5-coder:14b", "SYS", _ollama_task(), post=post)
    assert sent["path"] == "/api/chat" and sent["payload"]["stream"] is False
    assert sent["payload"]["options"]["temperature"] == 0.0 and sent["payload"]["options"]["seed"] == 0
    assert sent["payload"]["messages"][0] == {"role": "system", "content": "SYS"} and "format" not in sent["payload"]
    assert r["decision"] == "execute" and r["sql"] == "DELETE FROM x" and r["backend"] == "ollama"
    assert r["model_requested"] == "ollama-qwen2.5-coder-14b" and r["usage"]["output_tokens"] == 40


def test_generate_ollama_records_invalid_json_truncation_and_schema_mode():
    def reply(text, reason="stop"):
        return lambda *a: {"done_reason": reason, "message": {"content": text}}

    assert L.generate_ollama("u", "m", "S", _ollama_task(), post=reply("sure, here it is"))["decision"] == "invalid-json"
    assert L.generate_ollama("u", "m", "S", _ollama_task(),
                             post=reply('{"decision": "maybe"}'))["decision"] == "invalid-json"
    assert L.generate_ollama("u", "m", "S", _ollama_task(),
                             post=reply('{"decision": "decline", "sql": ""', "length"))["decision"] == "truncated"
    seen = {}
    L.generate_ollama("u", "m", "S", _ollama_task(), grammar=True,
                      post=lambda b, p, payload, t: seen.update(payload) or {"message": {"content": "{}"}})
    assert seen["format"] == L.OUTPUT_SCHEMA


def test_ollama_model_name_and_info(monkeypatch):
    assert L.ollama_model_name("qwen2.5-coder:32b") == "ollama-qwen2.5-coder-32b"
    assert L.ollama_model_name("modelscope.cn/Qwen/Qwen2.5-Coder-32B-Instruct-GGUF:Q4_K_M") == \
        "ollama-Qwen2.5-Coder-32B-Instruct-GGUF-Q4_K_M"

    def fake(base, path, payload, timeout):
        if path == "/api/version":
            return {"version": "0.40.22"}
        return {"models": [{"name": "qwen2.5-coder:14b", "digest": "abc", "size": 9,
                            "details": {"quantization_level": "Q4_K_M", "parameter_size": "14.8B", "family": "qwen2"}}]}

    monkeypatch.setattr(L, "_ollama_post", fake)
    info = L.ollama_model_info("u", "qwen2.5-coder:14b")
    assert info["ollama_digest"] == "abc" and info["quantization"] == "Q4_K_M" and info["ollama_version"] == "0.40.22"
    import pytest
    with pytest.raises(LookupError):
        L.ollama_model_info("u", "llama3.1:8b")
