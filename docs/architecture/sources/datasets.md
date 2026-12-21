# Files as data: datasets and archives

A file that states its schema read as a dataset, and an archive walked into,
made and taken apart. Every other way of opening a node is
[content.md](content.md); the explorer is [explorer.md](explorer.md).

Decisions here: D51, D53, D71, D551, D555.

## D51. A file that states its schema is a dataset

Parquet declares its columns, their types and its exact row count; a workbook
declares nothing as a whole, because it holds several sheets and one has to be
chosen before rows exist. The choice is made in the catalog rather than in the
request, so no generic contract learns that one file can hold several tables,
as a `sheet_title` parameter on every request would teach every caller.

- An `.xlsx` or `.xlsm` file has children: listing it opens the workbook once and
  answers with one node per worksheet, in workbook order, each declaring `table`.
  `FetchRequest` keeps its single opaque `node_id`.
- **It also opens as a table itself, which is its first visible sheet.** It used
  to open as nothing at all, so a spreadsheet was a folder somebody walked into
  before they could see a single figure — a file behaving like a directory
  because of how it is built rather than because of what it is. A node that says
  how it opens is opened; walking in is what is left for one that says nothing,
  which is still an archive. The tab it opens offers the other sheets along the
  foot of the grid, on the row the pager is on and marked like a tab strip —
  where a spreadsheet puts them, and where something about the whole page
  belongs. Choosing one switches the tab in place, and the tab keeps the name
  of the file: which sheet is being read is what the strip says, and renaming
  the tab made the file disappear from the screen the moment somebody looked
  at its second table. What is named after the sheet is the structure of it,
  which is one sheet's columns — and it is asked of the sheet being read
  rather than of the node the tab was opened on: a file that holds tables
  states no columns of its own, so asking it left the button missing until
  somebody had switched sheets. Only a node that was opened
  as one of several has them: the reading that answers "what else is in here"
  is the container's own listing, and a node with no container asks for
  nothing.
- `dataset` is the node kind for a tabular member of a container file.
  Deliberately not a `file`: it has no bytes of its own, so rename, delete and
  download are ruled out by the kind their `applies_to` already names.
- A sheet's id is the workbook's id plus the sheet's one-based position — a
  position, because a sheet title is written by a person and need not survive the
  containment rule of [D8](contract.md). A node id is split at most once, and only
  when the whole of it names nothing on disk, so a directory named `book.xlsx`
  holding a file named `1` keeps its ordinary meaning.
- A Parquet file is one dataset in one file, so it stays a `file` node declaring
  `table`.
- A CSV or TSV states no source types, but its header is addressable and its
  on-disk representation is safely rewritable within the upload bound. It
  declares editable, insertable and deletable rows with versioned handles; each
  rewrite stages a complete replacement beside the file and publishes it
  atomically, and a handle names the row position and the file version, so an
  external edit makes a stale write conflict. Its relation model offers only
  add, rename, drop and move of a text column (D555).
- What only a format knows travels typed in `RelationModel.dataset`: a
  discriminated union whose Parquet member states rows, row groups, compression
  codecs, writer and format version, and whose worksheet member states title,
  position, sibling count, hidden state and declared used range.
- `CatalogNode.describable` says which node can be described, instead of the
  client deciding from the kind. `schema_name`, `owner`, `persistence` and
  `Column.storage` are relational vocabulary a file does not have and are absent
  rather than filled with something plausible. `RelationKind` gains `dataset`.
- Nothing reads a whole file to answer a bounded question. A Parquet page is read
  from the row groups it falls in, located through the footer. A worksheet
  streams through the read-only iterator and stops one row past the page. Because
  XLSX is a zip, the central directory is read first and a workbook declaring
  more uncompressed bytes than the ceiling is refused before a byte is inflated:
  64 MB encoded, 512 MB declared, 10,000 entries, 1024 columns.
- Parquet columns keep their declared types; worksheet columns are text, because
  Excel types cells rather than columns, so a type read off one page would change
  with the page.

Known deviations:

- **A formula cell shows the value the spreadsheet last saved.** The workbook is
  opened with `data_only=True`, and no formula engine is run.
- **Paging deep into a sheet walks the rows before it.** XLSX has no row index.
- **`.xls` is not read.** The legacy binary format needs a different library; it
  stays opaque and downloadable.
- **A sheet's node id follows its position, not its title.** Reordering the sheets
  of an open workbook changes what a reopened tab shows.
- **The workbook's own id and its first sheet's id read the same rows.** Opening
  the file gives a tab on the file; switching sheets and switching back gives a
  tab on the sheet. Two ids for one page, which is the price of a file that both
  opens and holds nodes.
- **A workbook of nothing but hidden sheets opens the first of them.** They were
  hidden by whoever wrote the file, and refusing to show anything would be worse
  than showing what is there.
- **Merged ranges, formatting and formulas are not carried.**
- **A directory of Parquet part files is a directory.** One dataset over many
  files needs a decision about schema unification.
- **The page reads every column.** Parquet can prune columns, but the grid's
  visible-column choice does not yet reach the reader.

Spec: [Parquet files and workbook sheets as declared datasets](../../decisions/2026-08-31-parquet-and-workbook-datasets-design.md)

## D555. A delimited file's columns and rows can be dragged to a new place

Dragging a column heading left or right, or a row's selector up or down,
rewrites the delimited file in the order it was dropped in. A column move is
a structure operation beside add, drop and rename: the header and every
row's cells take the new position in one rewrite. A row move lifts the
dragged rows — every ticked row when the dragged one is ticked, that row
alone otherwise, in the order they were read — and lands the block at the
drop position counted in the file as read.

- One drop is one whole-file rewrite through the same staged publish and
  version check as every delimited edit (D51): a handle read before an
  external edit is a 409 and nothing is written. A drop that leaves
  everything where it stood is worked out on the client and never sent.
- The capability arrives on the page, beside update and delete:
  `move_rows_supported` and `move_columns_supported`, true only for a
  delimited file held within the rewrite bound. A Parquet file, a
  worksheet, an archive member and every non-file source answer false, and
  a direct call on one is refused by the source. Moving rows asks for
  write access and moving a column for structure access, and the fetch
  route withdraws the column move from a caller who holds only write, as
  it withdraws row writes from a reader.
- A row drag is offered only with neither filter nor sort on the page:
  under either, a row's place on screen is not its place in the file, and
  a drop counted from the screen would move it somewhere other than where
  it was let go. The file source cannot sort in any case; a column drag
  has no such rule, because column order on screen is the file's order
  being asked about.
- The view's own column order stays a view: the column manager reorders
  what is drawn for every source and touches no file. A structural drop
  is the opposite direction — the file takes the new order and the view
  takes the file's, widths, visibility and pinning by name kept.
- The drop writes at once, with no confirmation: the gesture is the
  instruction, its indicator is drawn while it travels, and a refusal
  puts the view back and says why.

Known deviations:

- **The drop target must be drawn.** Only the rows and columns in the
  grid's window can be aimed at; there is no scrolling while dragging and
  no moving across a page boundary in one gesture. Ten rows down a page
  is the gesture this exists for.
- **No keyboard move.** Ordering columns from the keyboard still goes
  through the column manager, which is view-only, and moving a row from
  the keyboard does not exist.

Spec: [Dragging a delimited file's rows and columns](../../decisions/2026-12-21-delimited-drag-move-design.md)

## D551. A Parquet file is rewritten to be changed

Parquet was read only because nothing wrote it: D51 gave the format readers
and said neither it nor a workbook would be written. A cell, a row and a
column can now be changed, by rewriting the file whole — there is no other
way to change a columnar container — and the rewrite streams in batches, so
it holds in bounded memory at any file size and needs no ceiling of the kind
a delimited file's whole-table rewrite has (D51).

- Rows travel the contracts every source uses: update one cell, paste a
  block, insert one row or a mapped block, delete ticked rows. A handle
  names the row's position and the file's version, as a delimited file's
  does, so a file changed underneath is a conflict rather than an
  overwrite. Values are read back from canonical text as the column's
  declared Arrow type (`arrow.read_value` is the inverse of `encoder`),
  nested values from their JSON against the nested type; a value the type
  cannot hold is refused by name before anything is written, and a pasted
  or moved block answers with the rejected cells named (D41).
- Structure offers add, drop and rename, and the two things a delimited
  header does not have: a column's type and whether it may be empty. The
  type vocabulary is the source's closed list of scalars (D27); a type
  change is a safe cast, counted first against the rows it cannot read,
  and a nullability change counts the rows holding no value, both stopping
  at the same ceiling other sources count to (D37, D38). Adding a column
  that may not be empty is refused unless the file has no rows, and a file
  must keep at least one column. Defaults, indexes and constraints are not
  offered: a Parquet schema has none of them.
- The rewrite streams batches from the old file to a staged file beside it
  and publishes against the version that was read, so a refusal midway
  leaves the file as it was. Unchanged batches keep their typed values —
  that is what preserves a nested column's type, which the export writer
  (D547) writes as text. The new file is pyarrow's: Snappy, its writer and
  format version in the footer, row groups recomposed at batch size. Those
  footer facts describe the file that is there now, not the one replaced.
- SQL over the file source stays read only (D77): the grid owns changing a
  file's rows, as it does a delimited file's. Writing through SQL would
  mean materialising a file into the disposable sandbox and publishing it
  back per run — a promise worth making separately, not smuggled in here.
- A column whose type has no canonical text to read back — an interval, a
  union — is not editable or insertable while its neighbours are. A
  Parquet entry inside an archive stays read only with everything else in
  an archive (D53).

Known deviations:

- **A rewritten file is a new file** even when one cell changed: page
  statistics, row-group layout and the writer's identity are the new
  writer's. Parquet has no in-place update to preserve them with.
- **Adding a column offers scalars only.** A nested or decimal column
  cannot be added or changed to, for want of typed parameters in the
  request (D27); existing nested columns keep their type.
- **A type change casts safely or not at all.** A conversion that would
  truncate or overflow counts as rows the target cannot read, where
  PostgreSQL's cast would round (D38).

Spec: [Editing a Parquet file by rewriting it](../../decisions/2026-12-09-parquet-editing-design.md)

## D53. An archive is a container of entries

A `.zip` is a directory that happens to be one file, so it is a container in the
sense D51 gave the word.

- Walking into it lists its children, and each entry is a node whose id is the
  archive's id plus the entry's path. Resolution splits an id at the longest
  prefix naming a container file on disk, so a directory called `backup.zip`
  keeps its ordinary meaning.
- An entry name goes through the containment rule of [D8](contract.md) — the same
  rule a name typed into a form and a filename inside a multipart upload go
  through, because zip-slip is an entry called `../../etc/passwd` and the whole
  value of that rule is that there is one of it. An archive holding a name that
  fails it is refused whole, with the name in the message: listing the rest would
  be a second rule, "mostly contained", and a reader could not tell that what
  they see is not what the file holds.
- Listing reads the central directory, which is metadata, so nothing is inflated
  and the only bound listing needs is the entry count — 10,000, the number
  [D49](actions.md) refuses to archive past.
- Reading one entry expands it into a temporary file bounded at 32 MB, and the
  viewer that asked reads that file under its own ceiling. Both ends are checked:
  the declared size before anything is read, and the bytes as they are written.
  Expanding rather than streaming is deliberate — every reader here reads a path,
  so one bounded temporary file lets text, Markdown, JSON, JSONL, the image
  viewer and the table projection all work inside an archive with no second
  implementation. It costs one write per open.
- A zip entry that says it is a symbolic link is listed, because it is in the
  archive, but declares no viewer and cannot be read: a source that will not
  follow a link out of its root on disk does not follow one written inside a
  file either. An encrypted entry is listed the same way.
- `entry` joins `dataset` as a kind of member, with `has_children` telling a
  directory inside the archive from a file inside it. Rename, delete, new folder
  and upload name `file` and `directory`, so an entry is out of all four without
  a rule of its own; download names `entry` and streams one entry's decompressed
  bytes.

Known deviations:

- **Only ZIP.** A tar has no index, so listing means reading it end to end and
  every entry read means reading it again.
- **Parquet, workbooks, media and PDF have no viewer inside an archive.** The
  first two seek around their own bytes and the others are streamed by range
  (D52); expansion answers neither.
- **A nested archive is not walked into.** It is an entry with no viewer.
- **Nothing is written into an archive**, and nothing is extracted out of one into
  the personal directory. An entry still opens in the editor as an unwritable
  document carrying the reason — the channel D48 already uses — because refusing
  it would take the reading away with the writing.
- **A directory inside an archive cannot be downloaded.** Building a zip out of a
  zip is a different result, and the action refuses rather than guessing.
- **An archive claims children by its name.** Bytes that are not an archive under
  a `.zip` name are found when the node is walked into, as D47 says of every
  misleading suffix.

Spec: [Walking into an archive](../../decisions/2026-08-31-archive-browsing-design.md)

## D71. An archive is made and taken apart by the same containment rule

Browsing an archive is ZIP only, and stays that way for the reason
[D53](#d53-an-archive-is-a-container-of-entries) gives. Packing and unpacking
are one pass over the whole file and have no such requirement, so the tar
family joins ZIP there: `zip`, `tar`, `tar.gz`, `tar.bz2`, `tar.xz` to make one,
and those plus the short spellings and the single-stream compressions — `.gz`,
`.bz2`, `.xz`, which are one file rather than a container — to expand one. All
of it is the standard library; nothing is added to the dependency list to open
what somebody received by email.

Consequences:

- **A name inside an archive is judged by the one rule.** Every member goes
  through `stays_inside_root`, and an archive holding one that escapes is
  refused whole — every member is judged before a byte is written, because
  somebody told "that was refused" must not wonder what landed first.
- **A link is not expanded and not packed.** A tar holding one is refused, as
  is anything that is not a plain file or a directory; `tarfile`'s own `data`
  filter runs beside this source's walk rather than instead of it.
- **The ceilings are the download's ceilings**: ten thousand entries and two
  gigabytes, applied to what an archive declares before it is expanded.
- **Packing takes a set and expanding does not.** Five files chosen for one
  archive are one archive ([D68](actions.md)); three archives to expand are
  three expansions, and one refused says nothing about the other two.
- **A refused expansion takes its folder with it.** Nothing half-extracted is
  left wearing the name somebody will look for, which is the same statement
  every other write in this source makes by staging beside its destination.
- **The client needed no code at all.** The menu, the form with its format
  select, the confirmation and the set transport all followed from what the
  source declares — which is what D9 and D56 are for.

Known deviations:

- **Encrypted archives, RAR and 7z are not opened.** None of the three is in
  the standard library.
- **An expansion goes here or into a folder of its own, and nowhere else.**
  There is no way to say which folder.
- **A `.gz` that is not a tar is classified as opaque in the catalog** but is
  still expandable: `formats.py` calls it a binary file, and `packing.py` knows
  it holds one stream. Two answers about one name, which agree today because
  they answer different questions.

Spec: [Making an archive, and taking one apart](../../decisions/2026-09-02-archive-packing-design.md)
