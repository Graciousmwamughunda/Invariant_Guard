# TPC-E in this project

**Status in the delivered package: workflow implemented, NOT executed with
real EGen data.**  No TPC-E data was generated or loaded while building this
package, and no result in `results/` is a TPC-E result.

## Why EGen is not downloaded automatically

EGen (the TPC-E data generator) is distributed by the TPC only through a
download form that requires the requester's name, company, occupation and
e-mail address and acceptance of the TPC End-User License Agreement
(EULA "Version 2.2" at the time of checking, 2026-12-05; SHA-256 of the
text we read: `017bd9dbc4c332ac433fc0cc018f3691b330f8aca82a05a20274512de423576e`).  Accepting a license and
submitting personal details are decisions for the person running the
research, so the scripts never do it.  Facts from that EULA relevant here
(read the full text yourself before accepting):

* the Materials (EGen source etc.) may not be redistributed — therefore this
  package contains no EGen code and no generated data;
* academic/research use and disclosure of results is permitted, but results
  must not be presented as, or compared with, official TPC Benchmark Results.
  Every report produced by `scripts/prepare_tpce.py` is labelled
  "not a TPC Benchmark result".

## Manual acquisition

1. Open
   <https://www.tpc.org/TPC_Documents_Current_Versions/download_programs/tools-download-request5.asp?bm_type=TPC-E&bm_vers=1.14.0&mode=CURRENT-ONLY>,
   read the EULA, fill in the form and download the EGen kit (TPC-E v1.14.0).
2. Unpack it into `datasets/tpce/egen/` (git-ignored, never packaged).
3. Build `EGenLoader` following the kit's own README (on Windows: the kit's
   Visual Studio project, or build inside WSL/Docker with `make`).
4. Generate flat files, e.g. 1000 customers:

   ```
   EGenLoader -c 1000 -t 1000 -f 500 -w 10 -i <kit>/flat_in -o datasets/tpce/flat_files
   ```

   (option names differ between kit versions — check `EGenLoader -h`).
   Approximate flat-file size: about 1 GB per 1000 customers at 300 initial
   trade days; fewer trade days (`-w`) shrink TRADE/TRADE_HISTORY/
   SETTLEMENT/CASH_TRANSACTION/HOLDING_HISTORY proportionally.
5. Load:

   ```
   python scripts/prepare_tpce.py --flat-dir datasets/tpce/flat_files --customers 1000 --scale-factor 500 --trade-days 10 --egen-version 1.14.0
   ```

   `python scripts/download_datasets.py --tpce` reports whether a kit is in place.
## end

## Schema and compatibility notes

`datasets/tpce/schema.json` (33 tables, 49 foreign keys including the
composite HOLDING → HOLDING_SUMMARY key) was produced by
`scripts/tpce_schema_from_spec.py` from the public specification v1.14.0
(clause 2.2; PDF SHA-256 `e1606615bc36f39d77a395291f2396f2ad63ded2b7c87d4ec8513b49ab5c7f83`).
The parse was checked against the specification text: 33 tables, 163 of 187
columns `NOT NULL`, primary keys as marked `PK`/`PK+`.

Changes needed for PostgreSQL (documented, deliberate):

| spec | PostgreSQL | reason |
|---|---|---|
| `IDENT_T` NUM(11), `TRADE_T` NUM(15), `S_COUNT_T` NUM(12) | `bigint` | exceed `integer` |
| `CHAR(n)` | `varchar(n)` | avoid blank-padded `bpchar` comparison semantics in predicates |
| `BLOB(n)` (NEWS_ITEM.NI_ITEM) | `text` | flat files carry text |
| `BOOLEAN` 0/1 | `boolean` | PostgreSQL accepts `0`/`1` input |
| `in 1,2,3` domain checks | not enforced | recorded in `schema.json` (`in_list`) only |
| foreign keys | created only with zero orphans | orphans recorded in `tpce_meta.orphans` |

The spec defines no `ON DELETE` actions; TPC-E foreign keys are plain
`NO ACTION`.  Cascade experiments on TPC-E would therefore need an explicitly
labelled modified schema; none is created by default.

## Testing status

* `tests/research/test_datasets_pg.py` exercises the loader with a tiny
  hand-written *format fixture* (`tests/research/fixtures/tpce_format/`,
  three tables, clearly not TPC-E data): validation, rejected-row capture,
  resumability, orphan detection, and the `partial / not TPC-E` label.
* The loader has **not** been run against real EGen output; the EGen file
  names are matched case- and underscore-insensitively
  (`AccountPermission.txt` ≙ `account_permission`) and unrecognised files are
  reported.  Verify the first real run's report (`missing_tables`,
  `unrecognised_files`, `rows_rejected`).
