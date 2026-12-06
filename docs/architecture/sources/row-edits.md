# Changing the rows of a relation

How a source names a row it will change, inserts and deletes rows, takes a
pasted block, refuses to change what the server owns, and offers commands over
its own rows. Reading a relation, its cells and its references is
[relations.md](relations.md); its structure is [ddl.md](ddl.md); moving rows
between sources is [transfer.md](transfer.md).

Decisions here: D25, D26, D41, D70, D54.

## D25. A source issues a versioned row handle

Rejected: a special row-id column with every non-null cell as the fallback — a
predicate that can match several duplicate rows, ignores nulls, guesses value
types in the browser and has no version check.

- An editable fetched row carries an opaque handle beside its canonical values.
  The client returns that handle unchanged with one column name and one new
  canonical value; it never constructs a predicate, takes a node id apart or
  decides what identifies a row.
- The adapter validates the column against current metadata and builds every
  identifier with the driver's composition API.
- PostgreSQL's handle holds the fetched key values and `xmin`; an update matches
  both and returns the complete canonical row with a new handle. No match is a
  409, so a second tab cannot silently overwrite a row changed or deleted since
  it was read.
- Generated columns are explicitly non-editable; views, files and keyless tables
  state in the fetch result why their rows are read-only.
- An update is one cell and one transaction, but the full returned row matters:
  triggers and generated columns may change other cells, and a changed filter or
  sort value may move the row out of the page. The grid invalidates and rereads
  the server page rather than pretending a local patch preserves server order.

Known deviations:

- **`xmin` is PostgreSQL-specific and finite.** It stays behind the opaque
  handle and is sufficient for the interval between reading and saving; an
  adapter with an explicit revision column can issue a different handle.
- **A MySQL handle's version is a digest of the row as shown**, since MySQL
  keeps no version a client can read; it is checked under `FOR UPDATE` (D234).
- **A SQLite handle's version is a digest too**, checked inside `BEGIN
  IMMEDIATE`; the row is named by its primary key or its rowid (D254).
- **A ClickHouse row is named by its whole row**, with no transaction around
  the check: no key is unique, and rows the same in every value are changed and
  deleted together (D272).
- **A DuckDB handle's version is a digest too**, checked in the change's own
  transaction, and the row is named by its primary key alone: an update moves a
  DuckDB row, so a table without a key is read only (D395).

Spec: [Editing data](../../decisions/2026-08-27-data-editing-design.md)

## D26. Insert names columns, and bulk delete is atomic

A selection is one destructive user action, so a half-applied delete would leave
the grid unable to say what still needs consent.

- Insert and delete are independent capabilities beside update. Relation-level
  support and its reason arrive in `FetchResult`. PostgreSQL inserts into
  tables including keyless ones, and deletes only from tables with a primary
  key. Views and files keep the commands visible but disabled with the source's
  explanation.
- An insert request is a list of `{column, value}` objects, not a dictionary and
  not a complete row. Absence means "let the source use its default", an object
  whose value is null means SQL `NULL`, and text remains canonical boundary text.
- Metadata marks columns `insertable`, `insert_required` and `has_default`, so
  the form omits identity, generated and defaulted fields without copying
  PostgreSQL rules. The adapter rereads metadata, rejects unknown or
  non-insertable identifiers, and uses `DEFAULT VALUES` when the list is empty.
  `RETURNING` produces the same canonical row and handle as fetch.
- Delete accepts one to 500 opaque handles and is one statement. PostgreSQL
  counts rows matching every key plus fetched `xmin` and runs the `DELETE` only
  when that count equals the requested count, so one stale row produces 409 and
  removes nothing. Duplicate handles are rejected, so the equality cannot be
  satisfied accidentally.

Known deviations:

- **Insert is one row at a time.** Multi-row insert needs row-local validation
  and a deliberate choice between atomic and partial success.
- **Delete is limited to loaded rows.** Selection stops at the current page;
  deleting a server-side filter needs a separate previewable command.

Spec: [Inserting and deleting rows](../../decisions/2026-08-27-row-insert-delete-design.md)

## D41. A pasted block is one atomic edit

The mirror of the DDL commands in [ddl.md](ddl.md): there the source counts what
is already in it that contradicts the request, here the rows are fine and the
arriving values may not be readable.

- Pasting travels as rows, not as cells: a handle carries the key and the `xmin`
  it was fetched with, and the changed cells hang off it. Every row must still
  hold that version or nothing is written.
- Bounded at 500 rows, 100 cells in a row and 2000 cells altogether.
- Before anything is written, one query checks every value against its column's
  type with `pg_input_is_valid`, and failing cells come back named by request row
  and column rather than counted — the reader is looking at those values and
  there are at most two thousand. The query carries the area's SQLSTATE mapping,
  so a type whose input function still raises degrades to one honest sentence
  instead of a 502.
- All-or-nothing is a transaction. `PostgresSession` gained one that runs several
  statements on one connection and rolls back unless all of them did what they
  said; each row is one `UPDATE … WHERE key = … AND xmin = …`.
- The block lands from the top-left of the selection and is refused before it is
  sent if it would run past the loaded rows or the visible columns, or across a
  column the source calls uneditable. Nothing is truncated and no row invented.
- The grid's TSV is lossless: an unquoted empty field means null and a quoted one
  means the empty string, in both directions.
- A copied line also fills the row being inserted, positionally and exactly so:
  the grid and the insert row are built from the same ordered list of visible
  columns. Values landing on a column the source fills itself are left out and
  named.

Known deviations:

- **No fill, no new rows in a block paste, no file.** A block taller than what is
  loaded is refused rather than appended; inserting is D26 and importing a file
  is D43.
- **The single-cell route stays separate.** It shares the type check, so its
  refusal names the type, but merging the two paths is a tidy-up.

Spec: [Pasting a block of cells](../../decisions/2026-08-30-cell-paste-design.md)

## D70. A relation may declare commands over its own rows

An action is about a catalog node (D9), and a process is not a node. The
Processes report (D55) lists what is connected and what each backend is doing,
and until now there was nothing to do about it: the grid's delete button
belongs to a relation that can be written to, and a report is a subquery with
no row to write back to (D42), while an action with a `pid` field asks somebody
to type in a number that is already on their screen.

So a relation may declare commands of its own, and the grid offers each of them
in the corner of the row it is about — the place a row's own way in already
lived ([D111](../grid.md)).

Consequences:

- **A command names the column that names a row.** `identified_by` is one
  column — `pid` here — and the key the client sends is that column's value in
  the row the button was pressed on. One column, because that is what every
  command that exists needs; a compound key is a different contract and is not
  invented before somebody has one.
- **The row is the subject, so nothing is ticked first.** The buttons stood in
  the toolbar and were dead until a row was selected, which made every use of
  them two gestures and put the command a table's width away from the row it
  was about. The pid is on screen; a button that asks for it to be ticked is a
  button asking for what it can already see.
- **Two questions, one driver.** `SupportsRowCommands` answers what a node
  offers and runs one of them, so there is no third place a name could resolve
  differently, and what a client may do is decided by what the node offers
  rather than by the vocabulary existing. The same shape `SupportsActions` has.
- **They travel on the fetch result**, filled in by the route from the composed
  adapter, exactly as `export_supported` is: a capability belongs to the source
  rather than to the module that read the page. They are filtered by the level
  the caller holds, so a command nobody may run is never drawn.
- **The level is the command's own statement**, checked after the name has
  resolved. PostgreSQL's two need `structure`, the strongest level that can be
  given away: stopping somebody else's work is not what "may write rows" was
  granted for.
- **The keys are the source's to read.** Nothing in the route knows what a
  process id is; a key that means nothing to the source is refused by the
  source. A key that is not an integer is refused beside the others rather than
  stopping them.
- **A refusal is an answer.** `pg_cancel_backend` returning false about a pid
  that has gone is reported as a refusal with a count, not raised as a failure
  of the server. The connection carrying the request is skipped, so a request
  cannot kill the connection running it.
- **The client is told what to draw, never what it means.** The corner of a row
  has room for a picture and none for a sentence, so the source names the
  picture as well: `icon` beside `title` and `description`, which become what
  the button says on hover. Choosing the picture on the client would be a table
  of command names on that side — the thing declaring commands on the source
  exists to avoid.
- **A command may belong on some rows only.** An extension is installed or
  removed, never both, and the row already says which; offering the other is
  offering what the server refuses. `applies_when` is one column and one value,
  compared against the cell exactly as the source's own answer spelled it, so
  the client stays ignorant of what `installed` means. A command that says
  nothing belongs on every row it can name.
- **A relation may ask to be re-read.** `refresh_seconds` on the fetch result
  is what the source thinks the relation is worth — five seconds for the
  Processes report, nothing for anything else — and the grid takes it as its
  starting interval only where nobody has chosen for that relation (D67).
- **A command may say it changes more than its page.** Installing an extension
  brings schemas, types and functions with it; cancelling a query brings
  nothing. `changes_structure` is the command's own answer, and the client
  reads it to decide whether the catalog column has to re-read as well (D66) —
  the same nudge a console gives after running DDL.
- **Extensions are installed and removed on the rows that list them.** They
  were a pair of actions whose form asked for a name, standing next to a table
  that already held every name there is: the same value typed a second time.
  Each row is one DDL statement, so each is refused for its own reason and the
  refusals come back per key. The name in the row selects a row of
  `pg_available_extensions` or `pg_extension`, and the identifier that reaches
  the statement is the one that came back.
- **The page is read again where a command ran.** The row the button is drawn
  from is the row that changed, and an extension that has just been installed
  must stop offering to be installed. The Processes report re-read itself
  anyway (D67); the others did not.

Known deviations:

- **Only two reports of one source have any.** The vocabulary has now been
  used twice, which is the first evidence that its shape is right; the second
  source to want one is still the real test.
- **An extension is installed with a cascade and removed without one.**
  `CREATE EXTENSION … CASCADE` adds what the chosen extension is built on,
  which is what a person asking for it wants; a cascading drop would reach
  whatever anyone ever built on its types, so the server refuses instead and
  says what is in the way.
- **The rehearsal is gone with the form.** The action could ask the server
  what installing or removing would do and show the answer before doing it; a
  row command has no form to show it in, and nothing has been designed to
  replace it.
- **One row at a time.** The request carries a list of keys and the source
  answers per key, so several were once sent together from a selection. The
  corner of a row can send one, and "every idle backend" is now one press per
  row. Bringing a set back means a second gesture beside the per-row one, and
  nothing has been designed for it.

Spec: [Commands over the rows of a relation](../../decisions/2026-09-02-row-commands-design.md)

## D54. A server-owned relation is read, never changed

Every catalog stored as a real table has `relkind = 'r'`, so the only question
fetch asked — "is this a table?" — answered yes, and the grid offered to edit
cells, insert rows and delete them. A superuser can in fact write
`pg_catalog.pg_tablespace`, and this tool connects as an administrator more often
than not.

- The predicate already existed: creating a table in `pg_catalog` has been
  refused since D45 with the words `"pg_catalog" belongs to the server`.
  `is_system_schema` is public in `postgres/catalog.py` and imported by fetch and
  by the relation model rather than restated in each.
- The refusal is the source's, not the route's, and it is a capability rather
  than an error: `update_supported`, `insert_supported`, `delete_supported`,
  `column_changes_supported`, `index_changes_supported` and
  `constraint_changes_supported` all become false with a reason. Per-column
  `editable` and `insertable` derive from those, so nothing else had to learn the
  rule.
- Reading is untouched: paging, sorting, filtering, charts and export over
  `pg_stat_activity` or `pg_settings` work exactly as before.
- The predicate is the schema's name — `pg_%` and `information_schema` — not a
  privilege check. Where a catalog lives is stable; what this connection is
  allowed to do is not.

Known deviations:

- **A user's own table inside a schema named `pg_something` is refused too.** The
  name is reserved by PostgreSQL for exactly this reason, and a rule that asked
  the server instead would be a query per relation.
- **`pg_temp` and `pg_toast` are not listed at all**, so the rule never reaches
  them.

Spec: [What the PostgreSQL adapter does beyond the table rounds](../../decisions/2026-08-31-postgres-system-operations-design.md)
