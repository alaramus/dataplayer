# Spanner

What a Spanner source is, how it signs in with a Google Cloud account and
reaches the REST API, how its sessions outlive a request, what its catalog
shows in either dialect, how its values and pages cross to the grid, and
how an instance's own backups are made, restored, copied and scheduled.
The contract every source type follows is in [contract.md](contract.md);
signing in with a cloud account is in [cloud-auth.md](cloud-auth.md). Read
this before changing the `spanner` adapter.

Decisions here: D527, D528, D529, D530, D531, D532, D533, D534, D540, D541, D542.

```
backend/app/adapters/spanner/
    options.py (account or emulator), session.py (REST,
    the token, kept sessions, refusals, transactions),
    sql.py (the dialect, names, parameters), ids.py,
    types.py (types and values), inspection.py
    (INFORMATION_SCHEMA), catalog.py, relation.py (model,
    summary, DDL), fetch.py, representations.py,
    statements.py, query.py, explain.py (console),
    edits.py, references.py, columns.py, design.py,
    vocabulary.py, new_tables.py (a table from rows),
    reports.py, search.py, actions.py, table_copy.py,
    metrics.py, samples.py (the lab), adapter.py
```

## D527. One type over REST, signed in with a Google Cloud account

One type, `spanner`, in `app/adapters/spanner/`, speaking Spanner's REST API
v1 with httpx; no client library, and google-auth stays in
`app.adapters.cloud.gcp`. The options are a union on `auth`:

- `account`: a Google Cloud account (D451), the project (empty: the project of
  the account's key, carried as `IssuedSecret.project`) and an optional
  instance that narrows the catalog to one;
- `emulator`: an address and a project, no credentials.

The token is asked for when the client is made and again with five minutes
left. An adapter is built per request, so what must outlive one — the httpx
client and one Spanner session per database — is a `Kept` object in the
resource store (D127), keyed by the connector and a digest of its options; the
store deletes the Spanner sessions when it closes the object. Where nothing is
kept (a draft), each call makes a session of its own and deletes it after. A
session Spanner dropped (idle for an hour) answers "Session not found" and is
made again once.

Refusals are read from Spanner's `{"error": {code, message, status}}` and the
emulator's `{code, message}` with gRPC's number (*checked*). A 404 means the
node is gone only when it says an instance, a database or a session was not
found: a missing parent row is `NOT_FOUND` too (*checked*). A 400's message is
shown, its escaped newlines restored, cut to 500 characters; 401 and 403 name
the roles, and a 403 whose `ErrorInfo` names a permission says that one
(*checked*); `ABORTED` is a conflict that may be tried again.

The emulator is `gcr.io/cloud-spanner-emulator/emulator:1.5.59`, REST on port
9020, under the `tools` profile and in CI. It keeps nothing between starts and
has no seed, so the tests make their own instance and databases
(`tests/adapters/spanner_stand.py`). It aborts — taking every database with
it — on a commit writing NULL into a table a change stream watches (*checked*);
the stand has no change stream. It also lists, with a project's instances, those of every project
whose id begins with it (*checked*), so the list is cut to the project's own.

Spec: [2026-12-01-spanner-source-design.md](../../decisions/2026-12-01-spanner-source-design.md)

## D528. Instances, databases, schemas, tables

The root lists the project's instances (or the one named) as folders, and
an instance its databases, folders too. A database's children are its schemas,
each a grouping, its own first — `""` in GoogleSQL, shown as the default
schema, `public` in PostgreSQL (*checked*). Groupings are one level deep in the
catalog and are where a new table, a CSV file or a copy is put, so a database
is not one: a named schema inside a database-grouping could be neither opened
nor offered as a place (found in the browser).

A node id is the parts joined by dots: `instance`, `instance.database`,
`instance.database.schema`, `instance.database.schema.table`. None may hold a
dot; a schema is always written, the default included (`i.d.` and
`i.d..Singers`, `i.d.public.singers`).

Tables, views, columns, keys, indexes, foreign keys and checks come from
`INFORMATION_SCHEMA`, which both dialects keep with the same columns; names
are written in lower case, which both take (*checked*). Every read says its
order: the emulator returns rows in none. `SPANNER_TYPE` is the column's type
in its dialect. The primary key is the index `PRIMARY_KEY`; a foreign key's
target is the table of the unique constraint `REFERENTIAL_CONSTRAINTS` names; a
NOT NULL is kept as a check `CK_IS_NOT_NULL_…` and left out; a
commit-timestamp column is a GoogleSQL column option or PostgreSQL's
`spanner.commit_timestamp` type. An interleaved table says its parent in the
summary. The DDL is `GET …/ddl` cut to the statements about the table: its
`CREATE TABLE`, `ALTER TABLE`s and indexes.

Spec: [2026-12-01-spanner-source-design.md](../../decisions/2026-12-01-spanner-source-design.md)

## D529. Values, pages and filters

A row arrives as a JSON list (*checked*): INT64 and NUMERIC as strings, a float
as a number or `"NaN"`/`"Infinity"`, BYTES as base64, a TIMESTAMP in UTC with
up to nine digits, an ARRAY as a list, JSON as its text. A cell is text:
numbers as written (a whole float without `.0`, as Spanner writes it), BYTES as
`0x…` hex as every source's bytes are (D23), ARRAY and STRUCT as JSON. A
TOKENLIST column is for search indexes only and is not selected.

A page is one `executeSql` in a strong single-use read-only transaction:
the columns, the filters, the reader's sort, then the primary key, `LIMIT
n+1 OFFSET m`, every value a parameter — `@p0` with its `paramTypes` entry in
GoogleSQL, `$1` in PostgreSQL, where NUMERIC and JSON carry the annotations
`PG_NUMERIC` and `PG_JSONB`. A filter's value is sent as the column's own type,
checked here first: an INT64 must be a whole number in range, a moment with no
offset is UTC. `contains` is `STRPOS(…) > 0` and `starts_with` is
`STARTS_WITH`, which both dialects have (*checked*), so `%` and `_` are
characters. An ARRAY and JSON are neither sorted nor compared. A download
reads the same statement in pages of 500.

Spec: [2026-12-01-spanner-source-design.md](../../decisions/2026-12-01-spanner-source-design.md)

## D530. Rows changed by their primary key, references both ways

Every Spanner table has a primary key, so a row's handle is its key's cells
and a digest of the whole row as the page showed it (`row_handles.py`). A
view's rows are not edited. A key column is not changed in place and a
generated one is Spanner's; every other readable column is.

A change is one read-write transaction (`SpannerSession.read_write`, tried
again up to three times when Spanner aborts it): each row read again by its
key, its digest compared — a difference is a `RowConflict` and nothing is
written — then mutations committed in the same transaction. A mutation names
the table as `schema.Table` and takes values in the JSON rows arrive in, in
both dialects, so no statement is composed for an update, a block of rows
inserted or a delete. A whole block is checked against its columns' types
first and refused with every cell that does not fit. One row inserted alone is
`INSERT … THEN RETURN` (`RETURNING` in PostgreSQL), so a key or a value filled
by a default — `GENERATE_UUID()` — comes back to the grid (*checked*). The
word `spanner.commit_timestamp()` writes the commit time into a column that
allows it. Deleting a parent row deletes the rows of a child interleaved with
`ON DELETE CASCADE` (*checked*); Spanner refuses it otherwise and says so.

References: a foreign key leads to its target's rows, and an interleaved
table's `INTERLEAVE IN PARENT` to its parent's, the parent's key being the
first columns of the child's by name. Arriving at a table are its interleaved
children and every other table's foreign keys that name it, each handle the
key's name and its table's node id.

Spec: [2026-12-01-spanner-source-design.md](../../decisions/2026-12-01-spanner-source-design.md)

## D531. The console in either dialect

The console runs in one database: the connection's **Console database**, found
in the instance it names (or any instance), or the project's only database;
with several and none named it refuses and says so. The console has no
schema context of its own to choose one with (`search_path` arrives empty).

A run has a Spanner session of its own, deleted when the run ends; **Stop**
deletes it, which cancels its statement, and so does a statement's timeout.
Statements are split by both dialects' lexical rules in `statements.py` —
strings, triple-quoted and raw strings, backticks, `--`, `#` and `/* */`
comments, PostgreSQL's dollar-quoted bodies — and classed by their first
word. `BEGIN`, `COMMIT` and `ROLLBACK`, `SET`, `EXPLAIN` and anything
unclassed are refused in words.

- **Read** runs reads only, each in a strong read-only transaction.
- **Auto-commit** runs DML in one read-write transaction begun with its first
  statement, which reads after it join to see their own writes; it commits when
  every statement succeeded and rolls back otherwise (*checked*: a duplicate
  key in the second insert undoes the first). DML with `THEN RETURN` or
  `RETURNING` gives rows.
- **Manual** holds a read-write transaction on a session of its own until
  Commit or Roll back; a failed statement leaves it able only to roll back.
- **DDL** runs only with other DDL, never in a held transaction, as one
  `updateDatabaseDdl` for consecutive statements. Spanner applies them in
  order and stops at the first it refuses; each statement applied has a
  commit time in the operation, so the run says which were kept (*checked*).
  The emulator instead refuses a batch whole when a statement names what is
  not there; real Spanner applies the ones before it.

Parameters are `@name` in both dialects and are sent untyped: Spanner infers a
type from where each stands (*checked*: `WHERE SingerId = @id` takes `"1"` as
INT64). PostgreSQL takes only `$1`, so its statements are rewritten from
`@name` before they are sent.

Rehearsal (D66) runs the DML in a read-write transaction and rolls it back,
saying each statement's rows; DDL is not run. Explain is `queryMode: PLAN`
(a DML statement in a read-write transaction rolled back): the plan's nodes
linked by index, node 0 without its index, scalar nodes said in their parent's
details (*checked* on the free instance; the emulator plans nothing and answers
one "No query plan" node). The editor is told the console database's schemas,
relations and the columns it asks for.

Spec: [2026-12-01-spanner-source-design.md](../../decisions/2026-12-01-spanner-source-design.md)

## D532. Columns, indexes, keys and the designer, by DDL

Each change is one `updateDatabaseDdl`, waited for, in the table's dialect.
What Spanner would refuse because of the rows is counted first (D37–D40): a
NULL before NOT NULL, repeated values before a unique index, a row with
nothing to point at before a foreign key, and in GoogleSQL a BYTES value that
is not UTF-8 (`SAFE_CAST(… AS STRING) IS NULL`) before BYTES becomes STRING.

- A column is added accepting NULL: Spanner fills no existing row for a new
  NOT NULL column. One is dropped once no index, STORING list or foreign key
  names it.
- A default is a literal of the column's type, written here (D2c).
- A type changes only between STRING and BYTES or to another length, as
  Spanner allows; a default of the old type is removed first, since Spanner
  checks it against the new one (*checked*).
- A key column changes in no way, and a column an index covers changes neither
  its type nor its NOT NULL (*checked*); the indexes are named.
- GoogleSQL's `ALTER COLUMN c <type>` drops the column's NOT NULL, default and
  commit-timestamp option unless written again (*checked*), so a GoogleSQL
  column change restates the whole column. PostgreSQL's `SET`/`DROP` forms
  keep the rest.
- An index is plain or, in GoogleSQL, `NULL_FILTERED`, unique or not; its
  name is derived (`IX_`/`UX_`, table, columns). PostgreSQL's `numeric`,
  JSON and arrays are not indexed (*checked*). A unique key is a unique index:
  Spanner has no other.
- A foreign key points into the same database and takes no action on update,
  and `CASCADE` or none on delete; a check is dropped, not added.

The designer (D117) composes the plan a person reviews and the statements
that run from one code: `CREATE TABLE` with its primary key and foreign keys,
then a `CREATE INDEX` per index and unique key, sent as one batch. One type
vocabulary serves both dialects (`vocabulary.py`), each code written as its
dialect's SQL. A check, a computed column, a default expression and
interleaving are written in the console and said so beside what asks for them.

Known deviations: a column is not renamed — Spanner has no `RENAME COLUMN` in
either dialect (*checked*), and drop-and-add would lose its values. Real
Spanner applies a DDL batch statement by statement and keeps those before a
refusal; the emulator refuses the batch whole.

Spec: [2026-12-01-spanner-source-design.md](../../decisions/2026-12-01-spanner-source-design.md)

## D533. Reports, search, a table from rows and the catalog's actions

**Reports.** A System section first at the root (D55), read whole and narrowed
here: Instances (edition, kind, processing units — a free instance says them
only per replica, *checked* — state, expiry), Databases (dialect, state,
version retention, drop protection, which the API leaves out when off,
*checked*), Operations (each database's own `…/operations`, one row per
DDL statement with its commit time, the refusal on the first one not kept; the
instance's `databaseOperations` is not in the emulator, *checked*; backups'
operations are D541's), and three
of `SPANNER_SYS` read in every database in its dialect: Queries by the hour,
Running queries, Table sizes of the last hour counted. The emulator keeps no
`SPANNER_SYS` (*checked*), so those three are empty there and say so.

**Search** walks the instances, their databases and each database's
`INFORMATION_SCHEMA` — free to read — under the walk's bounds: names of
instances, databases, schemas and tables; tables by their columns; every name
for a kept list (D213).

**A table from rows** (pasted, copied, a CSV file) is keyed by its first
column, as DynamoDB's is (D523): every value is checked against its type and a
key empty or met twice is named by its row before anything is made. The table
is one DDL statement and its rows commits of at most 20,000 values (Spanner
counts 80,000 mutations a commit, indexes included); a failed insert drops
the table again. A file's columns are all STRING.

**Actions.** A database is made in an instance in either dialect and dropped
after its tables are counted; drop protection blocks the preview (Spanner
refuses, *checked*). A named schema is made in a database and dropped only
empty, Spanner having no cascade (*checked*). A table is renamed by `ALTER
TABLE … RENAME TO`, GoogleSQL writing the new name with its schema (a bare one
is not found, *checked*). Tables and views are dropped in one DDL batch: each
table's indexes first, a table before what it needs — its interleaved parent,
the table its foreign key names — and refused when something outside the
selection still needs it. The index Spanner keeps behind a foreign key
(`spanner_is_managed`) is not the table's own: it is left out of the model and
dropped with the key (*checked*: dropping it by name is refused). Model as
code writes a database, a schema or tables (D73).

Known deviation: Spanner's PostgreSQL takes only a bare new name and moves a
renamed table into `public` (*checked*, real and emulator), so a table of a
named schema is not renamed there; the console can recreate it.

Spec: [2026-12-01-spanner-source-design.md](../../decisions/2026-12-01-spanner-source-design.md)

## D534. Copying tables, metrics and the emulator as a lab

**Copying tables** (D182) works between databases of either dialect. A table
is described in no dialect: each column by its code in the shared vocabulary
(`vocabulary.KINDS`), a length and whether it is an array, its key and
indexes by their columns. The destination writes `CREATE TABLE` and `CREATE
INDEX` in its own dialect, a table before its rows and its indexes and
foreign keys after them; a link keeps its original only in the same database.
Defaults, computed columns, checks, the commit-timestamp option and
interleaving are dialect text and are left behind, each said; a view is not
copied. Rows are read in key order in pages of 1,000, every read of a
database at the timestamp of its first, and travel as Spanner's JSON, which a
mutation takes back in either dialect (*checked* GoogleSQL → PostgreSQL and
back, NaN, NUMERIC, JSON, bytes and arrays included). A failure drops every
table the copy made, its keys and indexes first.

**Metrics** come from Cloud Monitoring, asked over HTTP with the account's
token (the Monitoring Viewer role): the newest point of the last ten minutes
of CPU per instance and database, storage, open sessions, queries a minute
and processing units (*checked* on the free instance). A dropped database
keeps a `query_count` series of fresh zeros (*checked*), so only the
databases there now are reported. One preset draws them. The emulator keeps
no measures and reports none.

**The lab** is a service template (D80): the emulator image the tests use, its
REST port, no credential, nothing kept. The emulator starts without an
instance, so `install_sample_data` makes `lab` and in it `lab_google` and
`lab_pg`, each with an interleaved child, a foreign key, an index, a view, a
named schema and rows. The connection's console database is `lab_google`.
Only an emulator is filled.

Spec: [2026-12-01-spanner-source-design.md](../../decisions/2026-12-01-spanner-source-design.md)

## D540. An instance's backups are its own objects, not copies taken out

Spanner's backups live inside the instance: Spanner makes, restores and
copies them and never hands their bytes out. So they are not D87's backups,
which run a dump program in a container and keep a file in the owner's
storage: `SupportsBackup` is not implemented. Taking that path would have
made a Spanner "backup" a full read of every row through here, restorable
only by replaying it, with none of Spanner's version time, retention,
encryption or copy between instances, and a second kind of backup beside the
one the console of Google Cloud shows.

An instance that keeps them shows a folder **Backups** first among its
databases (D533's System section is first at the root for the same reason).
Its id holds a slash, which no instance, database, schema or table id does:
`inst/backups`, a backup `inst/backups/name`. A backup is a node of its own
kind, `backup`, carrying its database, state, size, version time, expiry,
creation and encryption, its caption the database and the state. It opens as
a view (D419): an overview with the database as a link while it exists, and
what still uses it — a database being restored from it, a copy being made —
and **As JSON**, Spanner's own answer.

A free instance keeps none: it lists an empty answer and refuses a backup
with `FAILED_PRECONDITION` (*checked*). The emulator answers 501 with
`{"code": 12}` and no message to every backup request (*checked*), said as
"the emulator keeps no backups". Neither shows the folder. A ready backup
whose size is zero arrives without `sizeBytes`, which JSON leaves out
(*checked*).

Spec: [2026-12-05-spanner-backups-design.md](../../decisions/2026-12-05-spanner-backups-design.md)

## D541. Backups made, restored and copied as jobs; kept and deleted at once

Making a backup of a database of three rows took Spanner 25 minutes
(*checked*), so the three actions that wait for Spanner's long-running
operation are owned jobs of one target (D123), as Docker's pull is (D412):
reviewed, planned against the preview's fingerprint, the operation polled
until done, and on **Stop** cancelled in Spanner too, then waited for up to a
minute so reading back finds it settled. An operation that ends in an error
made nothing; a backup still being made when read back is neither done nor
undone and stays unknown.

- **Back up** a database: a name, days to keep it (Spanner keeps one from six
  hours to a year), and an optional moment for its data, checked against the
  database's `earliestVersionTime` and now before anything is sent. Spanner
  makes one backup of a database at a time and refuses a second while one is
  `CREATING` (*checked*), so that is said before anything is sent too.
- **Restore to a new database**: Spanner restores into no database that
  exists, so there is nothing to overwrite. The instance is the backup's own
  or another of the same configuration, offered as choices; Spanner then
  optimizes the database, which is usable meanwhile. A restore of either
  dialect, into its own instance and into another, took 21 minutes and
  reported progress on the way, which a backup does not (*checked*).
- **Copy to an instance** (`backups:copy`): this one or another that keeps
  backups, a name and days.
- **Change expiry** is a `PATCH` with `updateMask=expireTime`, refused past
  the backup's `maxExpireTime`. **Delete backup** is previewed, and blocked while
  `referencingDatabases` or `referencingBackups` says a restore or a copy
  still reads it, which Spanner would refuse. Both answer at once.

All five require structure access. An account that made and copied
backups on the paid instance was refused a restore for lacking
`spanner.backups.restoreDatabase` (*checked*), so the permission is named
rather than a role guessed. Restore asks `testIamPermissions` of the backup
and the instance it goes into first, so that refusal comes before the job
rather than after it (*checked*). Google's refusals are the action's words, never
a 500. On a free instance or the emulator Back up is not offered and the
menu says why; asked anyway, it is refused the same way before anything is
sent.

The Operations report (D533) carries the backup and copy operations of each
instance that keeps backups (`backupOperations`) beside the DDL rows, and a
restore and its optimization from the database's own operations: one row
each, with its kind, what it is, its progress, when it ended, its error or
that it was cancelled. Spanner says no percentage until it has one
(*checked*). What is still running comes first.

Known deviations: a unit's progress is not shown while it runs — the job
protocol carries outcomes, not percentages — so how far a backup has come is
read in the Operations report.

Spec: [2026-12-05-spanner-backups-design.md](../../decisions/2026-12-05-spanner-backups-design.md)

## D542. Backup schedules beside the backups, changed at once

A schedule belongs to a database, but it is shown where its backups land: a
folder **Schedules** first in the instance's Backups folder, holding every
database's schedules, one request a database. A paid instance gives every
new database one of its own, `default_daily_full_backup_schedule`, a full
backup at a time Spanner picks, kept seven days (*checked*), so the folder is
rarely empty. Its id carries the database, `inst/schedules/db/name`; the
folder is `inst/schedules`, which no backup id can be, since a backup's would
be `inst/backups/…`. A schedule is a node of its own kind, `backup_schedule`,
with its database, crontab, retention and whether its backups are
incremental, its caption the database and when it runs in words, "Every day
at 03:00 UTC". It opens as a view, saying the same and the crontab, and as
**As JSON**.

The crontab is read in UTC and only in UTC: a `timeZone` sent with it, real or
invented, is dropped without a word, and `CRON_TZ=` is refused as an invalid
crontab (*checked*). So the form says UTC and sends no zone; the time field
also says the same time by the browser's clock.

The form asks how often rather than for a crontab, which few people read:
**Repeat** is every day, twice a day twelve hours apart, once a week, once a
month or by a crontab, and a time of day picked from a clock. The day of the
week, the day of the month (1 to 28, which every month has) and the crontab
are in sight only for the choice that uses them (`layout(shown_when=…)`). The
server turns the words into the crontab and a crontab back into the words
(`cadence.py`); one the words do not cover, `*/5 * * * *` or a 31st, opens as
**By a crontab**. The form to change a schedule has no defaults, so it opens
on what the schedule holds rather than on every day at 03:00.

- **New backup schedule** on a database, or on the folder with the database
  chosen: a name, when, days to keep each backup, and incremental
  backups, which Spanner refuses below the Enterprise edition (*checked*) and
  this refuses before sending.
- **Change schedule**: when and the days, a `PATCH` with
  `updateMask=spec.cron_spec.text,retention_duration`; the form opens with
  what the schedule holds.
- **Delete schedule**: previewed, saying the backups already made stay until
  they expire.

All three answer at once, so none is a job, and all require structure access.
What is said before anything is sent: a name already taken, a database gone,
incremental backups on STANDARD, a crontab without five fields, a time not on
the clock. The rest is
Spanner's to judge, and its words are the refusal: more often than every
twelve hours, a retention past 8784 hours (*checked*). The emulator answers
501 to schedules as to backups (*checked*), and a free instance has none; on
either the folder is not shown and the menu says why.

Both folders are directories, and the menu judges a ticked node by its kind
without asking the server, so each carries the actions it admits: none for
Backups, New backup schedule for Schedules. Without that a ticked folder
offered a database's actions.

What a schedule makes is an ordinary backup in the folder beside it, and its
operation a row of the Operations report.

Known deviations: a schedule's backups are not linked to it in its view.

Spec: [2026-12-05-spanner-backup-schedules-design.md](../../decisions/2026-12-05-spanner-backup-schedules-design.md)
