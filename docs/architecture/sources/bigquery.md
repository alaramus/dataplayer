# BigQuery

What a BigQuery source is, how it signs in with a Google Cloud account and
reaches the REST API, what its catalog shows, how its values and pages cross to
the grid, what a page or a run costs and how the person is asked, the
console, what is changed from the catalog and the designer, the reports,
search, downloads and metrics, rows loaded in, and the test stand.
The contract every source type follows is in [contract.md](contract.md);
signing in with a cloud account is in [cloud-auth.md](cloud-auth.md). Read
this before changing the `bigquery` adapter.

Decisions here: D480, D481, D482, D483, D484, D485, D486, D487, D488, D489, D490, D491.

```
backend/app/adapters/bigquery/
    options.py (account or emulator, the cost settings),
    session.py (REST, the token, refusals, jobs),
    ids.py, catalog.py, relation.py (tables.get: model,
    summary, DDL), types.py (values), cost.py (the
    guard), fetch.py, statements.py (classing SQL),
    query.py (pricing, jobs, scripts), explain.py,
    definitions.py (routines' and models' DDL),
    names.py, vocabulary.py, columns.py, actions.py,
    design.py (the designer), locations.py,
    representations.py, reports.py, search.py,
    metrics.py, loads.py (load jobs), adapter.py
```

## D480. One type over REST, signed in with a Google Cloud account

One type, `bigquery`, in `app/adapters/bigquery/`, speaking BigQuery's REST API
v2 with httpx; no client library, and google-auth stays in
`app.adapters.cloud.gcp`. The options are a union on `auth`:

- `account`: a Google Cloud account (D451), the billing project (empty: the
  project of the account's key, carried as `IssuedSecret.project` on the
  `GoogleAccessToken`), more projects to show, one per line, the cost ceiling
  (10 GB, at least 10 MiB — Google refuses less — at most 10 TB), the question
  threshold (1 GB), the price per TiB (6.25 USD; 0 says bytes only) and a
  default location (US);
- `emulator`: an address and a project, no credentials (D489).

The token is asked for when the session opens and again with five minutes
left; one httpx client per session, the token replaced in its headers. Every
job is labelled `dataplayer=grid`, carries `useLegacySql: false`, the table's
location and, on a real run, `maximumBytesBilled`.

A refusal is said by what it means: 401 the account's token; 403
`accessDenied` names the roles (Data Viewer, Job User, Data Editor),
`billingNotEnabled`, `quotaExceeded` and `rateLimitExceeded` a sentence each;
404 a node that is gone; `bytesBilledLimitExceeded` the ceiling; any other 400
shows Google's message, cut to 500 characters, since it is about the request
and names no secret. The check is `projects.list` and a dry run of `SELECT 1`.
There is no connection string: a REST API reached with an account has none
to paste or read back, so the window shows none, as Kubernetes's does not.

*Checked* on 2026-11-28 with the owner's project: the service account with
Job User, Data Editor and Resource Viewer runs `SELECT 1`, makes and drops a
dataset; `projects.list` names only projects the account holds a role in, so
public data is reached through "more projects".

Spec: [A BigQuery source](../../decisions/2026-11-28-bigquery-source-design.md)

## D481. Projects as folders, datasets as groupings, tables and views

The catalog's first level is the billing project and each of the more
projects, as directories. Inside a project are its datasets
(`datasets.list`; hidden ones, a query's anonymous results among them, are
left out), schema nodes whose `term` is `dataset`, so the
picker above the list says Datasets. Inside a dataset are its tables
(`tables.list`): a table, a snapshot, a clone and an external table are
`table` nodes, a view and a materialized view `view` nodes. Each level is cut
at 10,000. A project the account may not list says so when opened, naming it.
A dataset that holds a routine or a model shows a Routines and a Models folder
first (D486).

A node id is the project escaped as D229's database part (a project may hold
`.` and `:`), then the dataset and the table, neither of which may hold a dot.

`tables.list` counts nothing; `tables.get` gives the relation model (columns
with their modes, the description, `numRows`, `numBytes`), the summary
(created, modified, partitioning) and the DDL, generated here in GoogleSQL's
words — partitioning, clustering, labels, expiry and
`require_partition_filter` included — and shown read only (D57) without a
notice, as PostgreSQL's DDL written from its catalogs is; only a model's says
that BigQuery keeps no training query to make it again from (D486). A
table's and a clone's columns are changeable (D486); a snapshot's, an external
table's and a view's are not, and the model says why in its gate.

Spec: [A BigQuery source](../../decisions/2026-11-28-bigquery-source-design.md)

## D482. A page without a filter or an order costs nothing

A table's or a snapshot's page with no filter and no order is
`tabledata.list` (`startIndex`, `maxResults`), which is free. Anything else —
a filter, an order, a view, a materialized view, an external table — is a
query built from the closed set of predicates: every column checked against
`tables.get` and quoted with backticks, every value a named parameter typed by
its column, `LIMIT` and `OFFSET` written from integers. Containment and prefix
are `STRPOS` and `STARTS_WITH`, so `%` and `_` are characters. The grid edits no
row unless paid queries are allowed and the table declares a key (D491);
every other gate says the console is where a change is written.

*Checked*: `tabledata.list` serves a table and a snapshot and refuses a view
and a materialized view ("Cannot list a table of type …"). It serves a table
with `requirePartitionFilter` too; a query of one without a partition filter
is refused by Google even as a dry run, so the adapter refuses it first,
naming the partitioning column.

Spec: [A BigQuery source](../../decisions/2026-11-28-bigquery-source-design.md)

## D483. Values cross as text, nested ones as JSON

`tables.get` names types in the legacy spelling (`INTEGER`, `FLOAT`,
`BOOLEAN`, `RECORD`) and an array by `mode: REPEATED` (*checked*); both are
written here as GoogleSQL does. Every scalar is Google's string: an INT64,
NUMERIC and BIGNUMERIC to the last digit, FLOAT64's `NaN` as the word, BYTES
as base64, DATETIME without a zone, INTERVAL and RANGE as BigQuery writes
them, GEOGRAPHY as WKT. A TIMESTAMP is asked for as microseconds
(`useInt64Timestamp`) and shown as an ISO instant with `Z`. A STRUCT and an
ARRAY are JSON built from the nested `f`/`v` and the schema, numbers as
written; they and JSON open as a tree (category `json`).

Filters take a column's category's operators; STRUCT, ARRAY, JSON, GEOGRAPHY,
INTERVAL and RANGE take only null tests or none, and sorting on them is
refused, as Google refuses it. A TIMESTAMP filter without an offset is UTC.

Spec: [A BigQuery source](../../decisions/2026-11-28-bigquery-source-design.md)

## D484. A query's cost is said before it runs

Every query is first a dry run, which is free. Its bytes are billed as Google
bills them: rounded up to a MiB, at least 10 MiB a table read (*checked*:
`maximumBytesBilled` of 1 is refused with "10485760 or higher required").
Above the ceiling the page is refused here, naming the bytes and the money;
the real run carries the ceiling as `maximumBytesBilled`, so Google refuses
whatever the estimate missed. Above the question threshold the page comes
back without rows and with `FetchResult.cost.question`, the bytes and the
price ("about 3.2 GB, ≈ 0.02 USD at 6.25 USD per TiB"); the grid shows it
with **Read it**, which reads the page again with `FetchRequest.spend_bytes`.
A read the person accepted runs while its estimate stays within what was
accepted; another page, filter or order is another query and is asked again.
A page read by a query says what it billed, or that the cache answered, in
`cost.note`: a mark at the left end of the pager's row whose words show on hover.

The question is a banner over the grid rather than D66's dialog: a page is a
read the grid makes by itself, and a dialog would open on every page turn.

In the console the question is D66's own. A source that charges by the byte
implements `SupportsCostEstimate` (`app/adapters/query.py`), which the
profile says as `supports_cost_estimate`; at Run the console asks
`POST /queries/connectors/{id}/estimate` for a `QueryCost` — the bytes, a
refusal above the ceiling, or a question above the threshold — and folds the
question into the one confirmation Run already asks. The run carries the
accepted bytes as `RunStart.spend_bytes`, part of the run's fingerprint, and
the source prices it again: a run above what was accepted fails at its first
statement with `dp_cost` and nothing is billed.

*Not checked*: whether `maximumBytesBilled` applies under capacity pricing;
the project has no reservation, and buying one to find out costs money.

Spec: [A BigQuery source](../../decisions/2026-11-28-bigquery-source-design.md)

## D485. The console: GoogleSQL as jobs, several changes as one script

GoogleSQL only, `useLegacySql: false`, classed by sqlglot's `bigquery`
dialect (`statements.py`). A parameter is `@name` (`parameter_syntax:
named_at`); `@@name` is a system variable. Every value travels as a STRING
parameter and NULL as a value left out (*checked*), so a statement casts where
it needs another type: the console has no type language (D62).

Refused by their leading words: `EXPORT DATA`, `LOAD DATA`, external tables,
connections, `GRANT`/`REVOKE`, capacity, reservations and assignments,
`BEGIN`/`COMMIT`/`ROLLBACK` written by hand, `DECLARE`/`SET` (each statement
is its own job, so a variable would not reach the next), procedures (whose
bodies hold semicolons the splitter cannot see past) and a statement after a
`#legacySQL` comment. `CALL` and what the parser cannot read are `unknown` and
run alone as the owner (D383).

Read and Auto-commit only. A read admits only reads, and each statement's dry
run must answer `SELECT`; BigQuery has no read-only transaction to hold one
to. In Auto-commit a run of several statements that change rows is one script
job, `BEGIN TRANSACTION; … COMMIT TRANSACTION;`; its children are the jobs of
its statements in order, read for each statement's type, count and rows. When
one fails Google rolls the transaction back (*checked*) and adds a ROLLBACK
child of its own, which is not read as a statement; those before it say they
were undone. DDL is refused inside a transaction (*checked*), so a structure
change or an unclassified statement runs alone. Any other run is a job per
statement.

A job has an id made here (`dataplayer_<hex>`), the location its dry run
reported, `maximumBytesBilled`, and the label `dataplayer=console` (the grid's
are `grid`). It is waited for on Google's side (`getQueryResults` with
`timeoutMs`), and a failed or cancelled job answers that wait with its own
error or 499, so the job's status decides. Stop is `jobs.cancel`; the job
ends `stopped`. Each statement's line names the job, what it billed and its
slot time, or that the cache answered. Results are read page by page up to
D64's ceilings; a DML statement's count is `numDmlAffectedRows`. A structure
change names the dataset or table it touched (D66).

Explain is the dry run: the statement's type, the bytes processed and billed,
the price, the location, the result's columns and the tables it reads.
**Known deviation**: the spec's `queryPlan` stages exist only for a finished
job, and reading them would mean paying for a run; they are not shown. No
editor metadata is offered yet.

Spec: [A BigQuery source](../../decisions/2026-11-28-bigquery-source-design.md)

## D486. Structure from the catalog, each statement rehearsed by Google

Every change is DDL run as a job labelled `dataplayer=structure` in the
location of what it changes, first sent as a dry run: free, checked by Google
against the dataset, and what it refuses is the action's refusal before
anything happens (D46). BigQuery changes structure without a transaction, so
a set is changed one statement at a time and the preview says so.

- **Datasets**: New dataset on a project (`CREATE SCHEMA` with a location from
  BigQuery's list, a default table expiry in days and a description; its job
  runs in that location, *checked*: another is refused); Drop dataset counts
  its tables, routines and models and is blocked until Also drop everything
  is ticked, which sends `CASCADE`.
- **Tables and views**: Rename (`ALTER TABLE … RENAME TO`, a table or a clone
  only: `ALTER VIEW` has no RENAME, *checked*); Drop, by the statement each
  kind takes (`DROP SNAPSHOT TABLE`, `DROP MATERIALIZED VIEW`, …; *checked*:
  `DROP TABLE` of a snapshot is refused); Copy table, a copy job into a
  dataset of the same project and location, free and with no dry run
  (*checked*), so the preview checks the names and locations here, and
  `WRITE_EMPTY` refuses a table with rows; Description, expiry and labels,
  set together by `SET OPTIONS`, an empty one cleared with `NULL`, the form
  opening with what the table holds.
- **Columns** (D27–D40): add a nullable column, drop, rename, set or drop a
  literal default (written as a literal of the column's type), drop NOT NULL,
  and widen a type (`INT64` to `NUMERIC`, `BIGNUMERIC` or `FLOAT64`, `NUMERIC`
  to `BIGNUMERIC` or `FLOAT64`). What BigQuery refuses is refused here in
  words before it is sent (*checked*): a required column added, a column made
  required, any other type change, a partitioning or clustering column
  dropped.
- **The designer** (D117): one `CREATE TABLE`. How the table is kept is the
  designer's engine: not partitioned, partitioned by a DATE, DATETIME or
  TIMESTAMP column's day, hour, month or year, or by the day rows were
  loaded; each takes up to four columns to cluster by. Types are BigQuery's,
  STRING and BYTES with a length, NUMERIC and BIGNUMERIC with a precision and
  scale, any of them as an ARRAY; a default is a literal or `CURRENT_*`,
  `GENERATE_UUID()` or `SESSION_USER()`; descriptions are kept as options.
  Keys, indexes, checks, computed and identity columns are problems in the
  plan.
- **Routines and models** are read, never changed: a dataset's Routines and
  Models folders, there only when it holds one (each probed with one item;
  a refusal leaves the folder out), list `routine` and `ml_model` nodes whose
  caption is their kind (`Function · SQL`, BigQuery's model type) and whose
  content is their DDL written back from `routines.get` and `models.get`. A
  model's says that BigQuery keeps no training query.

A table takes about five changes in ten seconds; the sixth `ALTER TABLE`, a
dry run among them, answers 400 `jobRateLimitExceeded` (*checked*). A
structure statement and its rehearsal are sent again after 2, 4 and 8
seconds, then said to be over the limit.

**Known deviations**: integer-range partitioning, a table's expiry, STRUCT
columns and a collation are not in the designer (the designer's model has no
place for them; expiry is set afterwards with Description, expiry and labels);
a column's description is set in the console, since a column change carries
none; a view is renamed by making it again in the console.

Spec: [A BigQuery source](../../decisions/2026-11-28-bigquery-source-design.md)

## D487. Reports, search, downloads and metrics from free APIs

A **System** section before the projects (`\system`, which no project id can
be) holds reports read like tables (D55), each from an API that costs
nothing, never from `INFORMATION_SCHEMA`, whose every query bills 10 MB:

- **Jobs**: `jobs.list` of the billing project for the last day, everybody's
  when the account may (`allUsers`) and its own otherwise; kind, state, who,
  statement, start, seconds, bytes processed and billed, slot time, cache,
  error, location; the newest 2,000.
- **Datasets**: every dataset of the shown projects, by `datasets.get` and a
  `tables.list` of one item for its `totalItems`, eight at a time; location,
  tables, default expiry, created and changed; the first 500.
- **Locations**: the list the New dataset form offers.

Rows are read whole and narrowed here (`listed.py`).

**Search** by name walks `datasets.list` and `tables.list` under the search's
bounds, the tables of eight datasets at once (*checked*: every project of
`bigquery-public-data` in about 19 seconds); `search_cost` says names are
costly. By column it reads only the tables described this session (the last
2,000 `tables.get` answers kept by the relation), never every table, and says
so. The kept list (D213) is every dataset and table of the shown projects.

**A download** (D44) of a table or a snapshot with no filter or order is
`tabledata.list` pages, free; with one it is the grid's query through the
guard, and since a download cannot stop to ask, a query above the question
threshold is refused with its cost (*checked*). A report downloads what it
shows.

**Metrics** (D125): one `jobs.list` per poll, the hour before it: jobs done
and failed, bytes billed and processed, slot seconds, and jobs and bytes per
user; the preset is **BigQuery jobs**.

**Known deviation**: the spec's metrics were since the last poll; a source is
built afresh for each poll and keeps nothing between them, so each reading is
of the last hour, which reads the same at any interval.

Spec: [A BigQuery source](../../decisions/2026-11-28-bigquery-source-design.md)

## D488. Rows come in by load jobs; tables go out as rows

**Out of BigQuery**, a table is read as rows through `SupportsFetch` (free
`tabledata.list` pages) by every paste and transfer that reads rows (D166,
D43), so it can be pasted into another connection as a new table or into a
ticked one.

**Into BigQuery**, rows pasted or copied from another connection and a CSV
loaded (D45) are each one **load job**: newline-delimited JSON in a multipart
upload, free and not streamed. A new table (`SupportsCreateRelation`) is made
by the same job from its schema with `CREATE_IF_NEEDED` and `WRITE_EMPTY`, so
the table and its rows arrive together or neither does (*checked*: a failed
load leaves no table); one with no rows is `CREATE TABLE`. Rows into a table
that is there (`SupportsInsert`) are appended with `WRITE_APPEND`; its
columns say they take rows; the grid inserts one only as D491 allows.
Every value is checked here first as its column reads text, so Google's
refusal of a row is named by row and column before anything is sent; a JSON
value and a nested one cross parsed, and a NULL is a key left out (*checked*:
as text a JSON column keeps a string, and a JSON `null` is a value). Beyond
5,000 rows the generic job of D43 loads a block at a time and takes a table
back with `SupportsDropCreated`; Load from CSV on a dataset, or a new dataset
for it (`SupportsCreateGrouping`, at the connection's location), makes every
column STRING.

**Known deviation**: tables are not copied with their structure (D182)
between BigQuery connections: that copy is within one dialect, and a table is
copied within its project by Copy table (D486) for nothing; across
connections its rows are pasted.

Spec: [A BigQuery source](../../decisions/2026-11-28-bigquery-source-design.md)

## D490. Paid queries for convenience, where the connection allows them

A connection with a Google Cloud account has **Allow paid queries for
convenience**, off by default. Off, everything is as D481–D488 say: what costs
nothing is the only way. On, the source may run paid queries of its own for
things a person would otherwise have to write, each of which reads
`INFORMATION_SCHEMA` and bills at least 10 MB (*checked*). The ceiling holds
either way, and a query above the question threshold is asked about; where
nobody can be asked, the free way is taken instead.

- **The DDL BigQuery keeps** (`INFORMATION_SCHEMA.TABLES.ddl`, `ROUTINES.ddl`)
  replaces the one written here from `tables.get`; a model has none and
  keeps the written one.
- **Reports** in the System section: **Jobs, 30 days** (`JOBS_BY_PROJECT` of
  the connection's location) and **Table storage** (`TABLE_STORAGE`, which a
  project must enable first: Google's refusal says how, *checked*). A report
  is asked about like a page (D484), read once and narrowed for two minutes,
  so another filter is not another bill.
- **A search by column** reads `COLUMNS` joined with `TABLES` of the billing
  project's location rather than only the tables described this session.
- **A download above the question threshold asks** rather than being refused:
  the source raises `ExportCostQuestion` before reading anything, the route
  answers 409 with kind `cost` and the bytes, and the grid asks and sends the
  export again with `ExportRequest.spend_bytes`.

Spec: [A BigQuery source](../../decisions/2026-11-28-bigquery-source-design.md)

## D491. Rows edited in the grid, for a table with a declared key

Where a connection allows paid queries (D490), a table or a clone that
declares a primary key (`PRIMARY KEY … NOT ENFORCED`, read from
`tableConstraints` of `tables.get`, *checked*) is edited in the grid; one
without a key, and every table of a connection that does not allow paid
queries, says why in each gate. BigQuery's rows have no identity of their
own, so the key is the only way to name one.

- A row's handle is its key and the cells it was read with, as JSON, so an
  edit answers with the row as it is now without reading it again. The key's
  columns are not edited; a cell of a type a form cannot write (BYTES, JSON,
  GEOGRAPHY, STRUCT, ARRAY, INTERVAL, RANGE) is not either.
- A batch of edits or deletions is one script in one transaction, each
  statement followed by `ASSERT @@row_count = …`: a row that changed key or
  was removed fails the assertion, Google rolls the transaction back
  (*checked*), and the grid is told the row is gone (`RowConflict`).
- The script's dry run is its price, at least 10 MB a statement. Above the
  ceiling it is refused; above the question threshold too, since the grid
  cannot stop to ask, with the console named, where the cost is asked about.
- A row inserted in the grid is a load job (D488), named by its key.

Spec: [A BigQuery source](../../decisions/2026-11-28-bigquery-source-design.md)

## D489. The emulator is the test stand; Google is checked by hand

`ghcr.io/goccy/bigquery-emulator:0.8.1` runs as `bigquery` under the `tools`
profile (127.0.0.1:9050) and in CI, project `test` seeded from
`backend/tests/adapters/bigquery_stand.yaml`; its entry in
`tests/utils/services.py` skips without it. The cost guard and the refusals
are tested against stubbed answers recorded from the real API.

Its gaps, *checked* against 0.8.1: `tables.list` and `tabledata.list` ignore
`maxResults`, `startIndex` and `selectedFields` (the adapter cuts a page to
what it asked for); `tabledata.list` serves a view; a dry run runs the query
and reports no bytes; `maximumBytesBilled` is ignored; a NUMERIC parameter
compared with a NUMERIC column is refused; errors are `jobInternalError`
rather than `invalidQuery`; `routines.list` answers 500; a YAML seed loses
`mode: REPEATED`; `datasets.get` names no location; a dry run names no
statement type (a read then rests on the classifier alone); every job leaves
a dataset named after it holding its result; script children are not listed;
`CREATE SCHEMA` makes no dataset it lists, `ALTER TABLE` answers 200 and
changes nothing, `RENAME COLUMN`, `SET DATA TYPE` and `DROP SCHEMA` are
refused, and a copy job is not understood; a load job is, but a failed one
leaves its new table behind. The structure slice is therefore
tested against a stub that keeps datasets and tables and records every
statement, and was checked against the owner's project by hand.

Spec: [A BigQuery source](../../decisions/2026-11-28-bigquery-source-design.md)
