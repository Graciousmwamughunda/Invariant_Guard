"""Resuming an interrupted harness run keeps finished statements and re-runs the partial one."""

import json
from types import SimpleNamespace

import pytest

from invariantguard.experiments.research.harness import _resume_rows


def _workload(n):
    return SimpleNamespace(statements=[SimpleNamespace(sql=f"DELETE FROM t WHERE id = {i}") for i in range(n)])


def _write(path, rows, torn=""):
    path.write_text("".join(json.dumps(r) + "\n" for r in rows) + torn, encoding="utf-8")


def _rows(index, sql):
    return [{"kind": "oracle", "index": index, "sql": sql},
            {"kind": "bound", "index": index, "ablation": "all"},
            {"kind": "decision", "index": index, "ablation": "all"}]


def test_partial_last_statement_and_torn_line_are_dropped(tmp_path):
    wl = _workload(5)
    path = tmp_path / "raw.jsonl"
    _write(path, _rows(0, wl.statements[0].sql) + _rows(1, wl.statements[1].sql)
           + _rows(2, wl.statements[2].sql)[:2], torn='{"kind": "deci')
    start, kept = _resume_rows(path, wl)
    assert start == 2
    assert [json.loads(line)["index"] for line in kept] == [0, 0, 0, 1, 1, 1]


def test_different_workload_refuses_to_resume(tmp_path):
    wl = _workload(5)
    path = tmp_path / "raw.jsonl"
    _write(path, _rows(0, "DELETE FROM other") + _rows(1, wl.statements[1].sql))
    with pytest.raises(RuntimeError, match="differs"):
        _resume_rows(path, wl)


def test_gap_refuses_to_resume(tmp_path):
    wl = _workload(5)
    path = tmp_path / "raw.jsonl"
    _write(path, _rows(1, wl.statements[1].sql) + _rows(2, wl.statements[2].sql))
    with pytest.raises(RuntimeError, match="missing"):
        _resume_rows(path, wl)


def test_empty_file_starts_at_zero(tmp_path):
    path = tmp_path / "raw.jsonl"
    path.write_text("", encoding="utf-8")
    assert _resume_rows(path, _workload(3)) == (0, [])
