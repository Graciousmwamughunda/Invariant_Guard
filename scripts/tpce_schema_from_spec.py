#!/usr/bin/env python3
"""Derive a PostgreSQL schema for TPC-E from the official specification text.

The TPC-E specification (clause 2.2, "Database Schema") defines 33 tables with
column data types, NOT NULL constraints, primary keys (``PK``/``PK+``) and
foreign keys (``FK (PREFIX_)``).  This script parses ``pdftotext -layout``
output of *your own copy* of the specification and emits DDL, so neither the
specification nor a schema derived from it is redistributed with this project.

Usage::

    pdftotext -layout TPC-E_v1.14.0.pdf tpce.txt
    python scripts/tpce_schema_from_spec.py tpce.txt --out datasets/tpce/schema.json

Type mapping (documented compatibility choices, see datasets/tpce/README.md):

=============  =======================  ===================================
spec type      PostgreSQL               note
=============  =======================  ===================================
IDENT_T        bigint                   NUM(11) exceeds int4
TRADE_T        bigint                   NUM(15)
S_COUNT_T      bigint                   NUM(12)
S_QTY_T        integer                  SNUM(6)
FIN_AGG_T      numeric(15,2)
S_PRICE_T      numeric(8,2)
BALANCE_T      numeric(12,2)
VALUE_T        numeric(10,2)
NUM(n)/SNUM(n) integer/bigint/numeric   by precision
ENUM/SENUM     numeric(p,s)
CHAR(n)        varchar(n)               avoids bpchar padding semantics
BOOLEAN        boolean                  EGen writes 0/1, accepted by PG
DATE/DATETIME  date / timestamp
BLOB(n)        text                     EGen flat files hold text; BLOB_REF -> text
=============  =======================  ===================================
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

TYPE_MAP = {
    "IDENT_T": "bigint", "TRADE_T": "bigint", "S_COUNT_T": "bigint", "S_QTY_T": "integer",
    "FIN_AGG_T": "numeric(15,2)", "S_PRICE_T": "numeric(8,2)", "BALANCE_T": "numeric(12,2)",
    "VALUE_T": "numeric(10,2)", "BOOLEAN": "boolean", "DATE": "date", "DATETIME": "timestamp",
    "BLOB_REF": "text",
}
TYPE_RE = r"(IDENT_T|TRADE_T|S_COUNT_T|S_QTY_T|FIN_AGG_T|S_PRICE_T|BALANCE_T|VALUE_T|BOOLEAN|DATETIME|DATE|BLOB_REF|BLOB\(\d+\)|CHAR\(\d+\)|S?E?NUM\(\d+(?:,\d+)?\))"
SECTION_RE = re.compile(r"^\s*2\.2\.(\d+)\.(\d+)\s+([A-Z][A-Z_]+)\s*$")
PREFIX_RE = re.compile(r"Table Prefix:\s*([A-Z]+_)")
COLUMN_RE = re.compile(r"^\s{4,}([A-Z][A-Z0-9_]+)\s+" + TYPE_RE + r"(.*)$")
FOOTER_RE = re.compile(r"TPC Benchmark.*Page \d+ of \d+")


def pg_type(spec: str) -> str:
    if spec in TYPE_MAP:
        return TYPE_MAP[spec]
    if spec.startswith("CHAR("):
        return "varchar" + spec[4:]
    if spec.startswith("BLOB("):
        return "text"  # EGen flat files carry the BLOB as text
    match = re.match(r"(S?)(E?)NUM\((\d+)(?:,(\d+))?\)", spec)
    if not match:
        raise ValueError(spec)
    precision, scale = int(match.group(3)), int(match.group(4) or 0)
    if scale:
        return f"numeric({precision},{scale})"
    if precision <= 9:
        return "integer"
    if precision <= 18:
        return "bigint"
    return f"numeric({precision})"


def parse(text: str) -> dict:
    lines = [line for line in text.splitlines() if not FOOTER_RE.search(line)]
    tables: dict[str, dict] = {}
    current: dict | None = None
    in_schema = False
    for index, line in enumerate(lines):
        if re.match(r"^\s*2\.2\.4\s+Customer Tables", line):
            in_schema = True
        if re.match(r"^\s*2\.3\s+", line) and in_schema and tables:
            break
        if not in_schema:
            continue
        section = SECTION_RE.match(line)
        if section:
            current = {"name": section.group(3), "prefix": None, "columns": []}
            tables[current["name"]] = current
            continue
        if current is None:
            continue
        prefix = PREFIX_RE.search(line)
        if prefix:
            current["prefix"] = prefix.group(1)
            continue
        column = COLUMN_RE.match(line)
        if column and current["prefix"] and column.group(1).startswith(current["prefix"]):
            # The layout puts each column row in a block of non-blank lines;
            # constraints ("Not Null", "in 1,2,3") and relations ("PK",
            # "FK (CA_)") may sit on any line of that block.
            start = index
            while start > 0 and lines[start - 1].strip() and not COLUMN_RE.match(lines[start - 1]):
                start -= 1
            end = index
            while end + 1 < len(lines) and lines[end + 1].strip() and not COLUMN_RE.match(lines[end + 1]):
                end += 1
            # Constraint/relation columns sit roughly between offsets 30 and 78.
            block = [lines[i][30:78] if i != index else column.group(3)[:48] for i in range(start, end + 1)]
            window = " ".join(block)
            pk = bool(re.search(r"\bPK\+?(?!\w)", window))
            fk = re.findall(r"FK\+?\s*\(([A-Z]+_)\)", window)
            check = re.search(r"\bin\s+([0-9A-Z'‘’, ]+)", window)
            current["columns"].append(
                {
                    "name": column.group(1).lower(),
                    "spec_type": column.group(2),
                    "type": pg_type(column.group(2)),
                    "not_null": "Not Null" in window,
                    "pk": pk,
                    "fk": fk[0] if fk else None,
                    "fk_composite": bool(re.search(r"FK\+", window)),
                    "in_list": check.group(1).strip() if check else None,
                }
            )
    return tables


def resolve(tables: dict) -> dict:
    by_prefix = {t["prefix"]: name for name, t in tables.items()}
    out = {"tables": [], "foreign_keys": []}
    for name, table in tables.items():
        pk = [c["name"] for c in table["columns"] if c["pk"]]
        out["tables"].append({"name": name.lower(), "prefix": table["prefix"], "columns": table["columns"], "primary_key": pk})
    pks = {t["name"]: t["primary_key"] for t in out["tables"]}
    for table in out["tables"]:
        groups: dict[str, list[str]] = {}
        for column in table["columns"]:
            if column["fk"]:
                groups.setdefault(column["fk"], []).append(column["name"])
        for prefix, columns in groups.items():
            parent = by_prefix.get(prefix)
            if parent is None:
                continue
            parent = parent.lower()
            parent_pk = pks[parent]
            if len(parent_pk) > 1 and len(columns) == len(parent_pk):
                out["foreign_keys"].append({"child": table["name"], "columns": columns, "parent": parent, "parent_columns": parent_pk})
            elif len(parent_pk) == 1:
                for column in columns:
                    out["foreign_keys"].append({"child": table["name"], "columns": [column], "parent": parent, "parent_columns": parent_pk})
            else:
                out.setdefault("unresolved_foreign_keys", []).append({"child": table["name"], "columns": columns, "parent": parent})
    return out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("spec_text")
    parser.add_argument("--out", default="datasets/tpce/schema.json")
    args = parser.parse_args()
    schema = resolve(parse(Path(args.spec_text).read_text(encoding="utf-8", errors="replace")))
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(schema, indent=2), encoding="utf-8")
    print(f"{len(schema['tables'])} tables, {len(schema['foreign_keys'])} foreign keys -> {args.out}")
    for table in schema["tables"]:
        print(f"  {table['name']:22s} cols={len(table['columns']):2d} pk={table['primary_key']}")
    if schema.get("unresolved_foreign_keys"):
        print("UNRESOLVED:", schema["unresolved_foreign_keys"])
    return 0 if len(schema["tables"]) == 33 else 2


if __name__ == "__main__":
    sys.exit(main())
