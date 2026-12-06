# Moving rows in and out of a relation

Copying rows from one source into another, streaming every matching row out,
Copy, Cut and Paste in the catalog and pasting into another connection, and
copying tables with their structure. Files and folders between connections and
a file loaded as a table are [file-transfer.md](file-transfer.md). Reading a
relation and editing the rows in it are in
[relations.md](relations.md) and [row-edits.md](row-edits.md); the grid's own current-page download is in
[../grid.md](../grid.md).

Decisions here: D182, D168, D164, D166, D43, D44, D162, D74.

## D182. A table is copied with its structure, and its links are a choice

Kind `tables_copy`, "Copy tables": from tables of one source into a schema of
another or of the same one, both implementing `SupportsTableCopy` in one
dialect — PostgreSQL, MySQL with MariaDB (D239), and SQLite (D259). A transfer job (D168): planned in the request,
carried out in the background, stopped at once.

- **The whole table.** Columns with their exact types, required values,
  defaults, identity and serial columns, stored generated columns, collations
  and comments; primary key, unique, check and exclusion constraints; the other
  indexes; the table's comment and whether it is unlogged. The source reads it
  with only `pg_catalog` on the search path, so every name outside it arrives
  qualified. Triggers, row security, rules, inheritance, owner and grants stay
  behind, named per table in the window. A partitioned table, a partition and
  anything but an ordinary table are refused with the reason.
- **Types.** Within one database the tables use the types they had. Elsewhere
  an enum, domain or composite type the columns use, directly or through
  another, is made again under its own schema when that is there and in the
  place otherwise, and every text naming it is made to name the new one. A type
  an extension brings installs that extension when the server offers it.
  Anything else must already be there.
- **The window asks five things** and plans again at every change, through
  `POST /connectors/{destination}/paste/tables`: the schema the tables go
  into, chosen there whatever the catalog had selected — it starts where the
  catalog stood when that was one schema, then at `public`, then at the first;
  the new names (`name_copy` where the name is taken), structure and rows or structure only, one choice
  for every link to a table that was not ticked — copy those tables too, to the
  end of the chain; drop the links; or keep them on the originals, offered only
  where both ends are one database — and a tick for each table that points at
  a ticked one. It shows every statement and each problem; nothing runs before
  Copy. It opens once the first plan is there, or after 400 ms saying that it
  is planning, so it never appears empty.
- **One transaction at the destination.** Types and tables, then the rows
  through `COPY`, then keys and indexes, then links, then sequences set past the
  copied values. The rows of every table are read in one repeatable-read
  snapshot of the source. Any failure, a Stop included, rolls everything back.
- **Nothing reaches the destination that it did not plan.** The request and the
  job carry the choices, never statements; the job describes the source and
  plans again when it starts, and a set of tables that changed in between is
  refused. A default, check or index body is catalog text, and each one must be
  a single expression before it is composed; one that is not is left behind and
  said to be.
- **Paste opens it at once.** Where it can run it stands in for Create a
  table (`outranks`, D164): a table made again from its rows loses its keys,
  links and types. Add rows to a table keeps its own line in the menu.
- **Not in pipelines.** A link keeps a name and columns, not a choice about
  every link of every table (`PasteKind.pipelines`).

Known deviations:

- **Only within one dialect.** A second one would translate the source's
  described parts, never SQL text.
- **A default drawing from a sequence the column does not own** is kept within
  one database, where the sequence is shared, and dropped with a warning
  elsewhere.

Spec: [Tables copied with their structure](../../decisions/2026-09-27-table-copy-design.md)

## D168. A transfer between connections is an owned job

`file_copy`, `file_move` and `relation_csv` run as D81 jobs of kind
`paste.transfer`. The row kinds of D166 stay in the request up to one
request's ceiling and become such a job past it (D43). A kind says which by
the protocol it implements, `PastesNow`, `PastesAsJob`, or both with
`PastesBySize` to choose, and `/paste` — in `app/transfers`, above the jobs it
starts — answers `done` with the result or `started` with the job. A pipeline's
link chooses the same way.

- **Planned at once.** `plan` makes every check that answers immediately: the
  ceilings, a taken name, access. D162's window still opens before anything
  starts. At most 1000 files and 10 GB per paste; a CSV stops at 10 GB.
- **Three at a time per person** (`TRANSFER_MAX_ACTIVE`). A fourth is refused
  with 429, "Three transfers are running — wait for one to finish", counted
  under an advisory lock on the owner (`jobs.crud.admit_within`). Eight run at
  once across the server, on worker threads of their own so a long copy takes
  none from the shared pool; one beyond them shows "waiting for a free
  transfer slot" until a slot frees.
- **The payload is the record.** `Transfer` holds both connections, the place,
  the conflict rule, each item with its size and outcome, the bytes moved and
  of how many, and the kind's own words (`doing`, `done`) so the screen names
  no kind. The row is written at most once a second, and at once at a Stop
  or the end (D169); every write is announced.
- **Both ends are checked again** when the job starts, as its owner sees them
  then: a connection gone, switched off or no longer granted enough fails it
  before a byte moves.
- **One file failing is that file's outcome**, in a sentence that names it; a
  connection that cannot be reached, or a destination folder gone, ends the
  rest as not attempted. Anything short of every item done fails the job, which
  then waits in Needs you (D115).
- **Stop is at once.** Every 1 MB piece is a short call on a worker thread that
  a Stop waits for (`in_worker`: a native cancel does not wait for a thread),
  then the file in hand is discarded. The handler says how far it got
  (`ExplainsStop`); a stopped transfer is news in Recent, not a question.
- **A file for an SSH server is written there as it arrives**
  (`Storage.incoming`), into a temporary name beside its target, and is never
  staged whole on this machine. A local folder keeps its staged file beside the
  target.
- **The screen follows it.** The footer says "Copying to SSH server · 45 MB of
  120 MB"; Processes names both connections, the item in hand and afterwards
  each item's outcome, the first ten and how many more. A table has no known
  total, so it shows the bytes written and no bar. The catalogs it writes into
  re-read as files arrive, at most every two seconds and once at the end, and
  the tab that started it says how it ended.

Known deviations:

- **A crash can leave a staged file.** A process that dies mid-file leaves its
  `.dataplayer-…` beside the target, locally or on the SSH server. It is never
  published under the real name; the startup sweep does not reach a
  connection's disk.
- **No folders, pause or resume.** An interrupted transfer is not continued;
  pasting again decides the files already there by the conflict rule chosen.

Spec: [Transfers as owned jobs](../../decisions/2026-09-25-transfer-jobs-design.md)

## D164. One paste answer for a pair of connections

A clipboard from another connection is pasted through three routes, whatever
it holds. `POST /connectors/{destination}/paste/offers` lists what it can
become here; `POST /connectors/{destination}/paste` runs one offer, at
once or as a transfer job (D168);
`POST /connectors/{source}/clipboard/offer` says whether a selection can be
held at all. Each kind of paste is an entry in the `connectors/paste`
registry. It names the capabilities it needs from each end and the clipboard
mode it serves, and is matched with `isinstance`, never by adapter type. There
are five: `file_copy` (D161), `file_move` (D163), `relation_csv` (D165),
`rows_new_relation` and `rows_into_relation` (D166).

- The pair names the place Paste was chosen in and, when exactly one node is
  ticked there, that node as `target_node_id`.
- Asking needs `read` on both ends. A kind states what it needs beyond that
  on each end — `write` or `structure` on the destination, `write` on the
  source of a move — and is listed unavailable with that reason; running it
  answers 403. A kind neither end matches is not listed, and an empty list
  reads "Nothing here can take what was copied".
- An offer names the window it opens (`workflow`), whether it converts,
  whether Replace is allowed, whether it changes the source and whether it
  makes a node of its own (`makes`), with what its window needs: a suggested
  file name, the source's columns, the target's insertable columns. The
  client picks a window by `workflow` and names no kind.
- **A kind also says what it makes, from a description rather than a node**
  (`made`), and answers an offer where either end is such a description
  (`foresee`): a pipeline's chain is drawn before anything along it exists
  ([D178](../pipelines.md)). What it made is told back: a row paste's
  `made_node_id`, a transfer item's `published_id`.
- The catalog has one Paste, and it opens the window that fits what was
  copied: a kind that can run stands in for the kinds it `outranks`, so a table
  from a database opens Copy tables rather than Create a table (D182). Adding
  rows into the one table ticked here is a line of its own, Add rows to a
  table, off with its reason until a table is ticked. Several usable offers
  still left open a list first; a conversion opens its window; a plain copy
  runs at once and opens D162's conflict window on a taken name. The source catalog is refreshed when the
  offer changes the source, after success or a partial failure alike.
- Copy and Cut are drawn for a source with its own Paste (D74) as before, and
  otherwise from the clipboard answer: a mode no kind serves for this source is
  not drawn, and a selection a kind refuses is drawn disabled with the reason.
  A PostgreSQL table has Copy and no Cut. A source declaring
  `catalog_clipboard = False` (`DeclaresCatalogClipboard`) draws neither, nor
  Paste (`takes_paste`): Docker's nodes are things, and its tables are copied
  from the grid.
- A request carries up to 1000 ids; a kind states its own smaller ceiling as a
  reason.
- The same registry answers what two connections can give each other
  without reading either ([D174](../pipelines.md)), and a pipeline's run
  carries each link out through the parts of the door Paste uses,
  `transfers/run.py`, inside its own job ([D177](../pipelines.md)).

Known deviations:

- **Same-connection Paste stays source-owned where the source has one.** A
  clipboard from the same connection goes through the source's own action
  (D74); a source without one is offered these kinds there too, which is how a
  PostgreSQL table is pasted beside itself (D182).

Spec: [Paste offers, and a table pasted into a folder as CSV](../../decisions/2026-09-25-paste-offers-and-table-csv-design.md)

## D166. Rows are pasted as a new table or into a ticked one

Two kinds read the clipboard as rows through `SupportsFetch`, one node at a
time: a CSV, Parquet or worksheet file on local disk or SSH, a PostgreSQL
table or view, a Redis key. Both are copies, both convert, and both run what
D43 and D45 run, from `connectors/imports`: the same bounded read, the same
check of every value, the same single transaction. The routes of D43 and D45
call the same two functions.

- `rows_new_relation`, "Create a table": into the place Paste was chosen in,
  of a source implementing `SupportsCreateRelation`, with `structure` there.
  Its window is D45's form with the connection and schema fixed. A source
  beyond 5000 rows is filled by a job (D43).
- `rows_into_relation`, "Add rows to a table": into the one ticked node, of a
  source implementing `SupportsInsert` and `SupportsFetch`, with `write`
  there. Its window is D43's form with the source fixed, same names paired to
  start with. Beyond 5000 rows the rows are added by a job (D43).
- A value the target cannot read is named — the first one, its row, and how
  many more — and nothing is written; the window stays open with it.
- A source that holds files is not a destination for either. A folder takes a
  file as it is (D161) or a table as CSV (D165); a delimited file made of rows,
  or rows appended to a ticked CSV, would be a second answer for one Paste.

Known deviations:

- **The forms live in the grid.** D45's and D43's dialogs are imported by the
  catalog from `features/grid`, where they were first written, with a mode for
  a destination or source that is already decided.

Spec: [Rows pasted into another connection](../../decisions/2026-09-25-paste-rows-design.md)

## D43. Rows move between sources through the platform

The first command naming two connectors. It lives in the `connectors` module
rather than in an adapter, because an adapter knows itself and nothing else, and
asking one to read another would be the first crack in that.

- Two connectors mean two permissions, checked separately against the grants of
  D33 — writing rows into the target, reading the node in the source. Neither
  implies the other.
- It is not an import of a file: the file source is one readable source among
  several and the relation one writable target among several.
- One request carries at most 5000 rows, read by paging the source at its own
  limit, in one transaction.
- **Past that ceiling it is a job** (D168), and carries every row:
  `imports.carry_rows` pages the source and writes blocks of 5000, each its
  own transaction. What arrived before a refused value, a failure or a Stop
  stays, and the job's sentence says how many rows that was; a refused value is
  named by its row in the source. A new table is made by its first block and
  filled by the rest, and taken back through `SupportsDropCreated` when it
  cannot be filled — part of a source under a name that claims all of it is
  worse than none. One row read past the ceiling decides which, so nothing is
  counted. Paste and the grid's two forms decide alike: `/import` and
  `/relations/from-source` live in `app/transfers` beside `/paste`, where a
  job can be started, and answer `started` with it. A folder takes the rows
  as a file written by a job of `rows_new_file`: the columns its window chose
  and named, written where the file is going as they arrive and published
  only whole, as D165 writes a table, so a Stop or a failure leaves no file.
  Paste never offers that kind; only this route starts it.
- Columns are paired explicitly, source column to target column, and both sides
  are validated against what each says it has before anything is read. Matching
  by position or by equal names would turn a wrong import into one that looks
  right.
- The target checks every value against its column's type before writing, the
  same pass D41 makes, and answers with the cells that cannot be read: row,
  column and the value itself, cut short. Then one transaction; a partial import
  is impossible, which is why there is no downloadable error report.
- `preview` reads the first rows through the same mapping and hands them back.
  It answers "have I paired these columns correctly" and deliberately does not
  validate against the target.
- The same bounded read can prepare a relation that does not exist yet: the
  route asks the target container's `SupportsCreateRelation` for its type
  vocabulary, then passes an explicit mapping to `create_relation`. Creation
  refuses a source beyond the ceiling, because a new table made from only the
  first part of one would carry a false identity.

Known deviations:

- **No transformation.** A value crosses as the text the source gave or it does
  not cross. Trimming, date formats and decimal separators need a vocabulary.
- **No upsert and no key matching.** Existing targets receive inserts; a new
  target receives plain columns and rows, with constraints left to
  [D40](ddl.md).

Spec: [Bringing rows from one source into another](../../decisions/2026-08-30-row-import-design.md)

## D44. An export is a source-owned row stream

The current-page download of D28 repeats one bounded `FetchRequest`; an export of
every matching row does not. Paging `SupportsFetch` until it stops would make a
changing source several snapshots and put offset cost in the platform rather
than in the driver.

- `SupportsExport` takes the node, committed filters, ordered sort and visible
  columns, and yields `ExportBatch` objects of at most 500 rows. There is no
  limit or offset in that request.
- A source either has a real streaming read or does not implement the capability.
- PostgreSQL keeps one validated query open through a server-side cursor; each
  batch crosses as D23's lossless text cells, the sort keeps its source-owned
  tiebreaker, and only requested visible columns are selected.
- Redis reads each kind of node with its own bounded command and takes no
  filter or sort (D171).
- The file source deliberately does not opt in: [D49](actions.md)'s node
  download and exporting a tabular interpretation are different operations.
- CSV stays outside the adapter. The connector layer encodes one batch at a time
  with D28's null and quoting rules and writes a `.part` under the caller's
  personal `downloads/<connector-id>` directory; a clean end renames it
  atomically, failure or cancellation removes it. The request returns a row
  count, filename and one-minute signed ticket for that exact stored path, so
  neither side of the HTTP boundary assembles a whole Blob.
- A source that charges by the byte may ask before it reads anything: it raises
  `ExportCostQuestion`, the route answers 409 of kind `cost` with the bytes,
  and the grid asks and sends the export again with `spend_bytes` (D490).

Known deviations:

- **It is a long request, not a job.** No durable progress, resume or background
  completion; an upstream timeout or full disk refuses the export rather than
  returning a truncated success.
- **A ticket is reusable until it expires.** It is a bearer capability for one
  already-created file. One-time redemption would require shared state across
  backend processes.

Spec: [Exporting every matching row](../../decisions/2026-08-30-streaming-export-design.md)

## D162. Paste asks about a taken name in a window

The catalog offers one Paste command for either a same-connection or a
cross-connection clipboard. A taken destination name opens a window with
Cancel, Keep both and, where safe, Replace. D163 withholds Replace for a
cross-connection Cut. An offer may know about the conflict before
the command runs; a concurrent change may reveal it only when execution is
attempted. Both paths open the same choice, rather than adding Paste variants
to the action menu. The source-owned and application-owned transports retain
their own execution paths and recheck availability when a choice is made.

Spec: [Paste conflict window](../../decisions/2026-09-25-paste-conflict-window-design.md)

## D74. Copy and Cut are the client's, and Paste is the source's

Every way of naming a destination in a form is bad: typing a path somebody is
looking at, a select the source would walk its whole tree to fill, or a tree
picker that is a second catalog inside the first. The shape people already know
avoids all three — pick things up here, walk to where they go, put them down —
and its destination is the place being looked at, which an action already knows
how to be told (`acts_on: "children"`).

So Copy and Cut change nothing and belong to the client: they remember a
selection and a verb in `features/catalog/clipboard.ts`, nothing is sent, and
somebody who changes their mind has changed nothing. `paste` is an ordinary
declared action of the source, and what was picked up travels in the request —
a selection held for ten minutes in a browser is not state the source should be
keeping.

Consequences:

- **The form fills itself by purpose, never by name.** The action declares two
  hidden fields, `clipboard-nodes` and `clipboard-mode`, and the dialog fills
  them from what is held. The client learns that a field wants the selection,
  not that the action is called paste — the arrangement `node-name`,
  `grouping` and `file-conflict` already use.
- **Copy and Cut are drawn only where a source has somewhere to put things**,
  which is where its vocabulary holds a command with a `clipboard-nodes` field.
  A database offers neither.
- **They are lines of the same menu the source's actions are in**, together
  with Details ([D75](contract.md)), rather than icons beside it: what can be
  done with a ticked row is asked in one place, and a row of icons grows with
  every verb the client gains. A client line carries a `client:` prefix, which
  a source's identifier-named action cannot collide with.
- **A command needing the clipboard is disabled while it is empty** and says
  what it would paste while it is not.
- **Paste opens no window.** A form whose every field is hidden, that is not
  destructive, takes no file and previews nothing has nothing to ask, and the
  window it opened was an empty confirmation of a gesture already made twice —
  pick up, walk, put down. Such an action runs the moment its line is chosen;
  the window comes up only when the source refuses, because the refusal is
  read there. The rule is about the form and not about paste: any action that
  asks nothing behaves the same way.
- **Every id is judged on arrival**, by the containment rule of D8, exactly as
  a path typed into a form is.
- **A move names both ends** in `reload_node_ids`, and the clipboard is
  forgotten once its contents land: offering to paste a file that has just been
  moved away is offering a refusal.
- **The ceilings are the archive's** — ten thousand entries and two gigabytes,
  counted before anything is written ([D71](datasets.md)).
- **What was acted on is unticked.** Copy and Cut let the ticks go and say what
  was taken: left on, the tick was the only sign anything had been, and Paste
  aimed at the copied file rather than at the folder. The same holds for every
  action that was carried out — from the menu, a form, a download or a pair's
  bar — except that what it failed on stays ticked for another try
  (`ticksAfter` in `actions.ts`). What only shows something, and a form closed
  with Cancel, leave the ticks alone.

Known deviations:

- **A tree's pick is not let go.** In a catalog drawn as a tree, the one node
  acted on is where the tree stands rather than a tick, and stays picked.
- **The source-owned action still takes ids from its own connection.** D161
  lets the application copy files between two connections while keeping each
  node id paired with the connection that issued it.
- **A large copy has no internal progress or cancel.** D95 shows its request as
  an indeterminate process; the request still has no filesystem checkpoints.
- **There is no undo.** A move is a move.
- **The clipboard does not survive a reload**, and says so by being empty.

Spec: [Copying and moving files](../../decisions/2026-09-02-file-clipboard-design.md)
