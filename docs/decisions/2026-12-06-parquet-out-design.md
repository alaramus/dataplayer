# Rows written out as Parquet

Date: 2026-12-06. Decision: D547. Builds on D28 (a download and a kept copy),
D44 (every row exported in batches), D64 (a query result downloaded from its
snapshot), D165 (a table pasted into a folder becomes a CSV file), D168 (a
transfer writes where it is going) and D23 (a cell crosses as canonical text).

## The problem

Every table written out of DataPlayer is CSV: a page or every row from the
grid, a captured query result, a table pasted into a folder. CSV keeps the
text and drops the types — a number, a moment and a string that happens to
look like either read back the same — and it is the largest way to keep a
column of numbers. A person moving a table into an analytics tool, a data
lake or DuckDB asks for Parquet, which keeps the types, compresses, and is read
everywhere those tools are.

Reading Parquet is already here: a `.parquet` file in a file source opens as a
table (D51) and pastes into a database (D166). Writing it is not.

## D547. A table is written out as Parquet too, typed from its columns

### Where a person chooses it

- **The grid's Download window** gains a format: CSV, the default, or Parquet.
  Both scopes and both destinations take either: the page or every row,
  Download or Save to my files. A query result's window (D64) is the same
  window and takes both too.
- **Paste of a table into a folder** offers a second kind beside Save as CSV:
  `relation_parquet`, "Save as Parquet". It is D165 in every respect but the
  bytes: the name window with `<table>.parquet` suggested and `.parquet`
  appended, one file per table for several, Keep both and Replace, the 10 GB
  ceiling, Stop, publish only whole. Paste already lists every usable offer,
  so the client names no kind.

Rejected: the format chosen by the extension typed into Save as CSV's name. It
cannot be found without being told, and a window titled CSV that writes
something else says one thing and does another.

### Types

The values arrive as canonical text (D23) with each column's `ColumnType`
beside them. The writer reads each value back as the type its column's
category and spelling name, and writes that:

| Column | Parquet |
| --- | --- |
| boolean | `bool` (`true`/`false`, `t`/`f`, `1`/`0`) |
| number with a declared precision up to 38 / up to 76 | `decimal128(p, s)` / `decimal256(p, s)` |
| number spelled as an integer (`int`, `bigint`, `INT64`, `Int32`, `UInt32`, `serial`, …) | `int64` |
| a 64-bit unsigned integer (`UInt64`, `bigint unsigned`) | `uint64` |
| number spelled as floating point (`real`, `double`, `float`, `FLOAT64`, …) | `float64` |
| any other number (`numeric`, `NUMERIC`, `decimal`, `varint`, 128-bit) | `string` |
| datetime spelled `date` | `date32` |
| datetime spelled `time` without a zone | `time64[us]` |
| any other datetime | `timestamp[us]`, in UTC when its values carry an offset |
| binary written as `0x…` | `binary` |
| everything else — string, JSON, UUID, enum, network, range, array, composite | `string` |

A number of no stated precision is kept as text rather than as a double: a
PostgreSQL `numeric` holding money would otherwise be rounded in a file that
claims to be typed. JSON and UUID stay strings, which every Parquet reader
reads; the logical types Parquet has for them are not read by all.

A timestamp column is in UTC when its first value carries an offset and
without a zone when it does not; the spelling of a type cannot say which —
DuckDB's `TIMESTAMP` has no zone and BigQuery's does. Fractions finer than a
microsecond are cut to one.

### A value that does not read as its type

It is named — the column, the row and the value, cut to forty characters —
and nothing is kept: the download answers 422, the paste fails that file and
goes on to the next. The sentence says CSV keeps the value as text. A column
of mixed moments, with and without an offset, is refused the same way.
Writing such a value as null would lose it in a file nobody reads back
here, and turning the whole column into text afterwards is impossible once its
first row group has been written.

### Writing it

- **pyarrow stays in the explorer** (`file-format-sdks-are-contained`). The
  writer is `adapters/explorer/parquet_out.py`; `adapters/table_files.py`,
  which imports no format library, is the seam: the writer registers itself on
  import and the seam imports it by name when first asked, as the registry
  loads a driver (D1). Connectors, transfers and queries ask the seam.
- **Row groups of up to 64 Ki rows or 64 MB of text.** Rows arrive in batches
  of 500 (D44); a row group that small makes a file mostly metadata. A batch is
  read into typed values as it arrives, so a refusal names the right row, and
  the bytes are handed on whenever a row group is written. The footer is the
  last piece. A download staged in a file and a paste writing into a remote
  folder (D168) take the same pieces.
- **Compression is Snappy**, pyarrow's default and the one every reader has.
- **Column names are made unique.** A query result may repeat a heading or
  leave one empty (D64); Parquet readers refuse both, so a repeat becomes
  `name_2` and an empty one `column_3`.
- **The types of every row exported** come from the source before any row is
  read: the relation model when the source describes the node, otherwise one
  page of one row read with the same request. A page or a query result already
  carries its columns.
- **The file is named `.parquet`** and served as
  `application/vnd.apache.parquet`. The redemption ticket of an export (D28)
  accepts either name.

### Known deviations

- **Save as a file (D45) and pipeline links stay CSV.** Saving chosen columns
  of rows as a file has its own window, and a link's kinds are planned on what
  a file reads back as (D174).
- **Parquet's own JSON, UUID, interval and nested types are not written.**
  Arrays and composites are their canonical text.
- **A file a person opens in a spreadsheet** is still better as CSV; the
  window keeps CSV first and as the default.
