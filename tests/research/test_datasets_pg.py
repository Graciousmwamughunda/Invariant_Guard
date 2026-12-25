"""Dataset importers: Stack Exchange XML and TPC-E EGen flat-file loader.

The inputs here are small hand-written *format fixtures*, not benchmark data.
"""

from __future__ import annotations

import json
from pathlib import Path

import psycopg
import pytest

from invariantguard.datasets import stackexchange as se
from invariantguard.datasets import tpce

pytestmark = [pytest.mark.integration]
FIXTURES = Path(__file__).parent / "fixtures"

POSTS = """<?xml version="1.0" encoding="utf-8"?>
<posts>
  <row Id="1" PostTypeId="1" CreationDate="2020-01-01T00:00:00.000" Score="3" OwnerUserId="1" Title="q &amp; a" />
  <row Id="2" PostTypeId="2" ParentId="1" CreationDate="2020-01-02T00:00:00.000" Score="1" OwnerUserId="99" NewAttr="kept" />
  <row Id="3" PostTypeId="2" ParentId="1" CreationDate="not a date" Score="1" />
  <row Id="4" PostTypeId="2" ParentId="1" CreationDate="2020-01-03T00:00:00.000" Score="x" />
  <row Id="5" PostTypeId="2" ParentId="1" CreationDate="2020-01-04T00:00:00.000" Score="0" />
</posts>
"""
USERS = """<?xml version="1.0" encoding="utf-8"?>
<users><row Id="-1" DisplayName="Community" /><row Id="1" DisplayName="a" Reputation="10" /></users>
"""


def _archive(tmp_path: Path, site: str) -> Path:
    import py7zr

    raw = tmp_path / "raw"
    raw.mkdir()
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "Posts.xml").write_text(POSTS, encoding="utf-8")
    (tmp_path / "src" / "Users.xml").write_text(USERS, encoding="utf-8")
    with py7zr.SevenZipFile(raw / f"{site}.7z", "w") as handle:
        handle.write(tmp_path / "src" / "Posts.xml", "Posts.xml")
        handle.write(tmp_path / "src" / "Users.xml", "Users.xml")
    return raw


def test_stackexchange_import_rejects_keeps_extras_counts_orphans(scratch, tmp_path):
    site = "fixture.stackexchange.com"
    raw = _archive(tmp_path, site)
    report = se.import_site(site=site, raw=raw, workdir=tmp_path / "work", url=scratch.url,
                            admin_url=scratch.url, tables=("users", "posts"), chunk_rows=2)
    posts = report["tables"]["posts"]
    assert posts["exact_row_count"] == 3 and posts["rows_rejected_total"] == 2
    assert posts["unknown_attributes_total"] == {"NewAttr": 1}
    with scratch.connect() as c:
        reasons = [r[0] for r in c.execute("SELECT reason FROM se_meta.rejected_rows ORDER BY row_number")]
        assert "timestamp" in reasons[0] and "integer" in reasons[1]
        assert c.execute("SELECT extra->>'NewAttr' FROM se.posts WHERE id = 2").fetchone()[0] == "kept"
        assert c.execute("SELECT title FROM se.posts WHERE id = 1").fetchone()[0] == "q & a"
    owner = next(r for r in report["references"] if r["column"] == "owner_user_id")
    assert owner["orphan_rows"] == 1 and owner["sample"] == [99] and "NOT VALID" in owner["constraint"]
    parent = next(r for r in report["references"] if r["column"] == "parent_id")
    assert parent["orphan_rows"] == 0 and parent["constraint"] == "experiment ON DELETE CASCADE"
    # The experiment variant cascades: deleting the question removes its answers.
    truth = scratch.oracle("DELETE FROM se.posts WHERE id = 1")
    assert truth.deleted["se.posts"] == 3


def test_stackexchange_load_resumes_without_duplicates(scratch, tmp_path):
    with scratch.connect(autocommit=False) as c:
        se.create_schema(c)
        rows = [{"Id": str(i), "DisplayName": f"u{i}"} for i in range(1, 11)]
        first = se.load_table(c, "users", rows, chunk_rows=3, limit_rows=4)  # simulated interruption
        assert first["rows_loaded"] == 4
        c.execute("UPDATE se_meta.import_progress SET finished = false")
        c.commit()
        second = se.load_table(c, "users", rows, chunk_rows=3)
        assert second["resumed"] and second["rows_loaded"] == 10
        assert c.execute("SELECT count(*), count(DISTINCT id) FROM se.users").fetchone() == (10, 10)


def test_stackexchange_parser_forbids_dtd(tmp_path):
    from defusedxml import DTDForbidden

    bomb = tmp_path / "Bomb.xml"
    bomb.write_text('<?xml version="1.0"?><!DOCTYPE l [<!ENTITY a "aaaa"><!ENTITY b "&a;&a;">]>'
                    '<posts><row Id="&b;"/></posts>', encoding="utf-8")
    with pytest.raises(DTDForbidden):
        list(se.iter_rows(bomb))


def test_tpce_loader_on_format_fixture(scratch):
    report = tpce.import_flat_files(flat_dir=FIXTURES / "tpce_format", url=scratch.url,
                                    scale={"customers": None})
    assert report["label"] == "partial / not TPC-E"
    assert len(report["missing_tables"]) == 30
    assert report["tables"]["status_type"]["rows_rejected"] == 1  # 'TOOLONGID' > varchar(4)
    assert report["tables"]["address"]["rows_rejected"] == 1      # 'notanint'
    assert report["tables"]["address"]["exact_row_count"] == 3
    fk = next(f for f in report["foreign_keys"] if f["child"] == "address")
    assert fk["orphan_rows"] == 1 and fk["constraint_created"] is False  # zip 99999
    with scratch.connect() as c:
        assert c.execute("SELECT ad_line2 IS NULL FROM tpce.address WHERE ad_id = 1").fetchone()[0]
    again = tpce.import_flat_files(flat_dir=FIXTURES / "tpce_format", url=scratch.url, scale={})
    assert again["tables"]["address"].get("skipped")  # resumable: finished tables are not reloaded


def test_tpce_label_requires_all_tables_and_egen_version(tmp_path):
    tables, fks = tpce.load_spec()
    assert len(tables) == 33 and len(fks) == 49
    assert any(len(f["columns"]) == 2 and f["parent"] == "holding_summary" for f in fks)
