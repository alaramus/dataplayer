# Files across connections

A file or a folder copied or moved between explorer connections, a table, a
Redis key or a database saved as CSV files, and a file loaded as a table.
Rows moving between relations, paste between connections and the transfer job
are [transfer.md](transfer.md); the explorer itself is
[explorer.md](explorer.md).

Decisions here: D171, D169, D165, D163, D161, D45.

## D171. A Redis key, folder or database is saved as CSV, and several are one file each

`relation_csv` (D165) takes any source with a relation model and a D44 export.
Redis keeps both for its keys, folders and databases (D195).

- **Redis implements D44** with the command each type reads itself in pieces
  by: `HSCAN` and `SSCAN`, index ranges for a list and a sorted set, and
  `XRANGE` from the id after the last for a stream. A string is read whole,
  being one value. The order is the source's. No filter or sort is taken; the
  grid offers neither.
- **A folder or a database** is its listing, refused "This folder holds more
  keys than can be listed" beyond the catalog's 5,000 names rather than saved
  short.
- **The file is named from the relation model** by the downloads' safe name
  (D49's): `session:42:token` becomes `session-42-token.csv`.
- **Several ticked are one transfer and one file each**, named after each, at
  most 100 at once — each is described at every change of a tick. The offer's
  `workflow` narrows to `run`, so no name window opens; any taken name makes it
  unavailable with `name_conflict`, and D162's window asks once, for all. Two
  of one name in the same paste are both kept, the second as `name (1).csv`.
- **One failing does not stop the next**: a refused node, a source failure or
  an unwritable file fails that file alone. The 10 GB ceiling is for all of
  them together, and crossing it stops the transfer, leaving the rest not
  attempted. This holds for PostgreSQL tables too.
- **The grid's "export all rows" follows**: D44's capability is the source's,
  so a Redis key, folder or database gains the whole download.

Known deviations:

- **A hash or a set changing while it is saved** may give an element
  twice or miss one: that is `SCAN`'s promise, and the alternative is reading
  it whole.
- **A string is read whole**, up to Redis's 512 MB.

Spec: [Tables declared over Redis, and Redis saved as CSV](../../decisions/2026-09-25-redis-tables-design.md)

## D169. A folder is carried whole between connections

`file_copy` and `file_move` take any mix of ticked files and folders. A
folder goes whole: every file and every folder below it, empty ones included,
under the same relative path.

- **Before anything starts** the request walks the folders, stopping as soon
  as a ceiling is crossed: 10,000 files and folders — D74's ceiling within one
  connection — and D168's 10 GB. The job walks again when it begins and carries
  the tree as it is then.
- **Links.** One inside a folder is skipped and listed; one ticked itself is
  refused, "Copy files and folders, not links", since resolved it would carry
  the tree it points at.
- **A taken folder name** offers Keep both, `name (1)`, and never Replace: the
  old folder would go before the new one had arrived. An offer says so by
  `can_replace`, narrowed for the selection.
- **Not into itself.** Where both ends are on this machine (`OnThisDisk`),
  a folder pasted into its own subtree is refused by comparing real paths.
- **A move removes its sources only at the end**, files included: each file
  that arrived and is still the version read, then each folder left empty,
  deepest first, through `Storage.remove_empty`, which refuses a folder that
  holds anything. A Stop or a failure before that leaves the source whole.
- **The payload holds what was ticked**, with files and bytes planned and the
  files arrived, failed, skipped and removed, the path in hand and the first
  hundred files that did not arrive. The row is written at most once a second,
  and at once at a Stop or the end.
- **Processes** shows "reports/2025/q3.csv — 312 of 4,211", then one line per
  ticked item — "reports — 4,208 copied, 3 failed, 1 skipped" — and the files
  that did not arrive, the first ten of each and how many more. A move shows a
  "removing the sources" step.

Known deviations:

- **Two SSH connections to one server are not compared.** A folder pasted into
  its own subtree through them is carried as walked at the start, so it cannot
  recurse, but it is not refused either.
- **A crash leaves a partial copy**, complete file by file.

Spec: [Folders carried between connections](../../decisions/2026-09-25-folder-transfers-design.md)

## D165. A table pasted into a folder becomes a CSV file

Kind `relation_csv`: from a source implementing `SupportsExport` and
`SupportsRelationModel` — a PostgreSQL table or view, a Redis key, folder or
database (D171) — into a folder of an explorer connection. Copy only;
nothing offers a Cut of it.

- One file per relation; several ticked are one transfer (D171). Columns come
  from the relation model in order, rows from one D44 export stream with no
  filter and the source's own ordering. The encoder is D44's
  (`downloads.write_csv`), so the bytes equal the grid's whole-relation
  download.
- Paste of one opens "Save as CSV" with `<table>.csv`. The name must be plain,
  and `.csv` is appended unless it already ends so. Not D45's rule, which keeps
  any delimited extension: a `.tsv` holding commas reads back as one column.
- A taken name opens D162's window with Keep both and Replace. Replace is
  allowed because the source is not a file.
- The stream is written where it is going as it comes (D168) and published
  after the last batch. At most 10 GB of CSV for the whole paste; crossing it
  stops it. A
  source failure, a refused name, the ceiling or a Stop discards the file, and
  the source's stream is closed at once rather than when collected.
- The destination's read cache is invalidated. The source is untouched and the
  clipboard keeps the table.
- `relation_parquet`, "Save as Parquet", is the same kind writing Parquet
  typed from the relation model, with `.parquet` in place of `.csv` and no
  pipeline link ([D547](downloads.md)).

Known deviations:

- **Whole relation only.** Copying from the grid with its filters, sort and
  visible columns is not offered.

Spec: [Paste offers, and a table pasted into a folder as CSV](../../decisions/2026-09-25-paste-offers-and-table-csv-design.md)

## D163. A file can be moved between explorer connections

Cross-connection Cut uses the same clipboard and Paste as Copy, but the
application asks for `write` on both connections. It publishes every complete
file at the destination first; only then does it remove each source file that
is still the version read (D169). A failed deletion leaves both copies and
reports that state. The server invalidates both connections' read caches; the client
refreshes both open catalogs. The clipboard is cleared when the move starts
(D168).

A name conflict offers Keep both in the same window as Copy. Replace is not
offered for cross-connection Cut because two connectors may name the same
backing file. Replacing it and then deleting the source could remove the new
destination. The existing same-connection Cut remains source-owned.

Known deviations:

- **A batch is not atomic.** A file that fails stays at the source while the
  rest move. A file whose destination was published but whose source could
  not be removed remains in both places; its outcome says so.
- **No directory moves.**

Spec: [Moving a file between connections](../../decisions/2026-09-25-cross-connector-cut-design.md)

## D161. A file can be copied between explorer connections

The first cross-connection interaction is a file copy between two sources that
expose the explorer's `Storage`, including local files and SSH. The application
resolves both connections, checks `read` on the source and `write` on the
destination, and asks each storage about its own opaque node ids. It is
D164's `file_copy` kind: the pair answer says whether the selected files can
be copied to the current folder, and execution checks again. The
same-connection Paste of D74 continues through the source's own action.

- Copy leaves the source in place. A folder is carried whole (D169); a
  ticked link is refused. A paste holds at most 1000 files and 10 GB (D168). Bytes are read in
  1 MB pieces and written where they are going; the destination publishes
  only after the whole file has arrived.
- Existing names are refused by default. The catalog has one Paste command;
  choosing it opens a conflict window with Keep both and Replace when the
  offer reports a taken name or execution discovers one. A batch checks its
  names before starting, but a source or
  destination can change during execution: a file that then fails is that
  file's outcome, and the files around it still arrive (D168). The destination
  catalog is invalidated even on failure.
- The offer is advisory. Both rights and connector states are resolved again
  at execution, and every node is checked by the source storage when read.

Spec: [Interactions between connections](../../decisions/2026-09-25-cross-connector-interactions-design.md)

## D45. A file becomes a table in one transaction

D43 moves rows into a relation that already exists; this is the half a reader
rarely has. It is a catalog action ([D9](actions.md)) rather than a route of its
own, so nothing on the screen learned anything about PostgreSQL.

- `SupportsCreateRelation` has two methods and is one capability because either
  alone is useless: `new_relation_options` says what a container will accept a
  new relation with — `supported`, a `reason` when not, and D27's
  `ColumnTypeOption` list — and `create_relation` makes it. Asking a *container*
  is what lets a schema the server owns say why it admits nothing.
- The rows travel with the request. With a separate create and insert, a value
  the column could not take would leave behind an empty relation nobody asked
  for, and this platform has no way to drop one. PostgreSQL rolls DDL back like
  anything else, so either the table arrives with its rows or nothing is made.
  `Transaction` gained `schema_change` for this: `change` fetches, and a
  statement returning no rows would fail inside the cursor.
- Every value is checked first by the same `pg_input_is_valid` pass D41 and D43
  make, and rejected cells come back in `ValuesRejected`.
- Every column is text. A delimited file states no types, and one read off its
  rows would depend on how many were looked at. A column takes another type
  afterwards through [D38](ddl.md), which counts the rows in the way first.
- `adapters/delimited` holds the delimiter rule, the naming of a header written
  by hand and the fitting of a short row. The file source pages a file through
  it and this action takes a whole one; neither adapter imports the other. A
  leading byte order mark — every CSV that Save as CSV writes has one, for
  Excel — is not read as part of the first column's name.
- Both ceilings refuse rather than truncate: at most 5000 rows and 16 MB. D43
  truncates because it samples a live source; here the reader handed over a whole
  file, and a part of one arriving would go unnoticed.
- **A file past either ceiling is loaded by a job.** The form sends the same
  file and choices to `/load-csv-job` in `app/transfers`, which keeps it in a
  hidden folder of its owner's storage (`.dataplayer-uploads`, under
  `MAX_UPLOAD_BYTES`) and starts the rows job of D43 with that file as its
  source in place of a connection (`Transfer.source_upload`): read a page at a
  time, written a block at a time, every column the source's `text_type`, the
  table taken back if it cannot be filled. The file is removed when the job
  ends, whatever the end. A new schema asked for is made through
  `SupportsCreateGrouping` once the file is in hand and readable, so a file
  refused before that leaves nothing behind.
- The schema being looked at is the initial destination, not a hidden constraint;
  the workflow can request a new one, and PostgreSQL may refuse for privilege.
  The table name starts as the filename without its extension, and columns may
  be omitted or renamed before the file is sent.
- **A source that keeps files takes one too, and it is a delimited file.** A
  folder has no CREATE TABLE and needs none: rows under named columns are a
  CSV. The same capability, the same route and the same form — only the
  container is a folder, the type vocabulary has the single entry a delimited
  file can honestly offer, and the extension is added when the name carries
  none, because `orders` alone opens as a document.
- **Atomic by the means the source has.** The file is built beside its
  destination and linked into place, so a failure leaves nothing half-written
  and a name already taken is refused by the link rather than by a check that
  something could slip past. It is what the transaction is for the database
  half, stated in the only terms a filesystem has.
- **The form is worded by the destination, never by the type of the source.**
  A schema takes a table and a folder takes a file, and the catalog already
  says which of the two a node is; the heading, the labels and the button read
  off that. Which connections are offered at all is read off the capability's
  code, so a source that would answer 501 is not in the list. Where a source
  publishes one column type, the column's type control is not drawn: a list of
  one is a control that does nothing.

Known deviations:

- **No inferred structure beyond names.** No inferred type, NOT NULL, default,
  key or index; each has a command of its own against an existing relation.
- **A taken name is refused, never replaced.** Removing a relation is
  [D46](actions.md).
- **Only the top level of a destination is offered.** Its groupings, or its
  folders and itself — a folder two levels down cannot be chosen yet, and
  walking a destination catalog inside this form is a later slice.
- **A file destination is written at 0600**, as everything this source creates
  through a temporary file is.
- **The file is held whole in memory** while it is parsed, which is what the
  16 MB ceiling is for.
- **A crash leaves an upload behind.** A job that dies with the process does
  not remove its file from `.dataplayer-uploads`; nothing sweeps that folder.

Spec: [Loading a CSV as a new table](../../decisions/2026-08-30-relation-create-design.md)
