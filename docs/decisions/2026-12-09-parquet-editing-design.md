# Editing a Parquet file by rewriting it

Date: 2026-12-09. Decision: D551. Builds on D51 (a Parquet file is a declared
dataset, read as rows), D23 (a cell crosses as canonical text), D25/D26/D41
(handles, insert, paste), D27/D37/D38 (the column vocabulary, counted
nullability and type changes), D48 (a change publishes against the version
it was read with) and D547 (rows written out as Parquet).

## The problem

Reading Parquet is here and writing it out is here (D547), but a Parquet file
itself could not be changed: no cell edits, no inserted or deleted rows, no
column changes. A delimited file could do all of that (D51) because its text
representation is safely rewritable whole. Parquet was left read-only on the
strength of the same sentence — neither format is written — which was a
statement about the first slice, not about the format.

## D551. A Parquet file is rewritten to be changed

There is no in-place update in a columnar container. Every change rewrites
the file: the old file is streamed in batches, the change is applied batch
by batch, and the result is written to a staged file beside the original
and published against the version that was read. A refusal at any point
leaves the original untouched.

Streaming rather than holding the table whole is what makes the size
question disappear: a delimited rewrite holds every row, so it is bounded
by the upload ceiling; a Parquet rewrite holds one batch (65,536 rows), so
a file of any size rewrites in bounded memory and needs no ceiling.

### Rows

- The contracts are the shared ones: one cell, a pasted block
  (`update_cells`), one inserted row, a mapped block (`insert_rows`), and
  bulk delete. A handle names the row's position in the file and the
  file's version, exactly as a delimited file's does — positions are real
  positions, so a filtered page's handle still lands where the row is
  (D109).
- Values arrive as canonical text (D23) and are read back as the column's
  declared Arrow type. `arrow.read_value` is the inverse of the existing
  `encoder`: numbers range-checked to their width, decimals at their
  precision and scale, binary from `0x…`, timestamps with the zone the
  type declares, and nested values from their JSON against the nested
  type — a decimal or a date inside a struct arrives in that JSON as a
  string, because that is what the encoder's `plain` made of it.
- A value the type cannot hold, and a null for a column that may not be
  empty, are refused by name (column, type, value cut short) before
  anything is written. A pasted or moved block instead answers with every
  rejected cell named (D41), and writes nothing.
- A column whose type has no text to read back — an interval, a union —
  is not editable or insertable; its neighbours still are. The fetch says
  so per column, as it says nullability from the file's own schema.

### Columns

- Add, drop and rename, as a delimited header offers, plus the two a
  delimited file does not have: changing a column's type and whether it
  may be empty. The type vocabulary is this source's closed list of
  scalars — text, integer, float, boolean, date, timestamp, binary —
  mapped to Arrow types here, never to client SQL (D27).
- A type change is a safe cast: a conversion with no pathway is refused
  by name, and rows the target cannot read are counted (to the 1,000-row
  ceiling other sources count to) and answered as blocked, changing
  nothing (D38). A nullability change to required counts the rows
  holding no value the same way (D37).
- Adding a column that may not be empty requires an empty file — there
  are no existing rows to hold a null — and a file must keep at least one
  column. Defaults, indexes and constraints are not offered: a Parquet
  schema has none of them, and the relation model says so per gate.

### What the rewrite does not preserve

- The file is new: pyarrow writes it with Snappy, its own writer and
  format version in the footer, and row groups recomposed at batch size.
  Page statistics and the old writer's identity go with the old file.
  Unchanged values keep their types and spellings, because batches pass
  through as Arrow — that is also what preserves a nested column's type,
  which the export writer (D547) writes as text.
- SQL over the file source stays read-only (D77). The grid owns changing
  a file's rows, as it does a delimited file's. Writing through SQL
  would mean materialising a file into the disposable sandbox and
  publishing it back at the end of a run — worth deciding separately.
- A Parquet entry inside an archive stays read-only with everything else
  in an archive (D53): the entry is a temporary expansion, not the file.

### Rejected alternatives

- **Holding the table whole**, as the delimited rewrite does: simpler,
  and bounded by a size ceiling a Parquet file's compressed size cannot
  honestly justify — it says nothing about the rows inside.
- **Editing through the export writer** (`parquet_out`): it reads values
  as the *target* type it chooses from a column's category, and writes
  nested and JSON columns as text. An edit must keep the file's own
  declared types, so the value reader here is per Arrow type, and the
  writer is a plain `ParquetWriter` over the original schema.
- **A new route or a Parquet-only screen**: the grid and the structure
  screen already drive every capability this needs from what the fetch
  and the relation model declare. Nothing on the client changes.
