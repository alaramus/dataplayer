# A Spanner source

Google Cloud Spanner as a source type of its own: a relational database
reached over its REST API, read as instances, databases, schemas and tables,
queried from the console in either of its dialects, its rows edited by their
primary key and its structure changed by DDL. It signs in the way BigQuery
(D480) does: with one of the owner's Google Cloud accounts (D451).

Decided with the owner on 2026-12-01:

- **Both dialects**: a GoogleSQL database and a PostgreSQL-dialect database
  are one type; the dialect is read from the database and every statement
  this source writes is written in it.
- **Test stand**: Google's own emulator (`gcr.io/cloud-spanner-emulator/emulator`)
  for pytest and Playwright; live checks against a free trial instance
  (`dp-spanner`, 90 days, no charge) in the owner's project.
- **Sign-in**: a Google Cloud account only, or the emulator's address.
- **Pace**: every slice on the branch `spanner-adapter`, committed after
  green checks, the owner shown the result at the end.

Facts marked *checked* were probed on 2026-12-01 against the free trial
instance (Enterprise edition, regional-europe-west1) and the emulator image
of 2026-10-14; the emulator answered every probe the way Spanner did, both
dialects included.

## One type, REST over httpx, a Google Cloud account (D527)

One type, `spanner`, in `app/adapters/spanner/`. **No client library**:
`google-cloud-spanner` is synchronous gRPC with its own session pool and
protobuf; Spanner's REST API v1 gives sessions, `executeSql`,
`executeBatchDml`, transactions, mutations and the admin API as JSON, read
with httpx as BigQuery's is. The token is the account's `GoogleAccessToken`,
asked for when the session opens and again with five minutes left.

The options are a union on `auth`:

- **account** — a Google Cloud account, the project (empty: the key's own)
  and an optional instance that narrows the catalog to one;
- **emulator** — an `http(s)://host:port` address and a project, no
  credentials: the emulator takes any request.

Spanner's sessions are server objects: one is made per database when it is
first read, kept for the life of the adapter, made again when Spanner says it
is gone (it drops a session idle for an hour), and deleted on close.

Refusals are said by what they mean. Spanner answers an error as
`{"error": {code, message, status}}`, the emulator as `{code, message}` with
gRPC's number (*checked*); both are read. A 404 is not always "gone": a
missing parent row of an interleaved table is `NOT_FOUND` too (*checked*), so
only a 404 about an instance, a database or a session means the node is
gone, and the rest are shown. A 400's message — about the SQL a person wrote
— is shown, cut to 500 characters; 401 and 403 name the roles: Spanner
Database Reader to read, Database User to write, Database Admin to change
structure.

## Instances, databases, schemas, tables (D528)

The connection's root lists the instances of the project (or the one named)
as folders, each a database's parent; a database is a grouping called a
database, its caption the dialect. A database's own schema — `""` in
GoogleSQL, `public` in PostgreSQL (*checked*) — is not a level: its tables
and views are the database's children, and every named schema is a grouping
called a schema beside them.

A node id is dotted: `instance`, `instance.database`,
`instance.database.schema`, `instance.database.schema.table`, the default
schema written as its own name (`""` making `i.d..Singers`). No part may hold
a dot: an instance id and a database id are lowercase letters, digits, `-`
and `_`; a schema's and a table's name are identifiers (*checked*: the
emulator refuses `g` for being short, not for any character).

Tables, views and their columns, keys and indexes come from
`INFORMATION_SCHEMA` (upper case in GoogleSQL, lower in PostgreSQL), which
both dialects keep with the same columns: `TABLE_TYPE`,
`PARENT_TABLE_NAME` and `ON_DELETE_ACTION` for an interleaved table,
`SPANNER_TYPE` for a column's own type, `INDEXES` with `PRIMARY_KEY` as an
index, `INDEX_COLUMNS` for its order (*checked*). An interleaved table is
said in its caption, `in Singers`. The DDL is `GET …/ddl`, the database's
statements as Spanner keeps them, cut to the table's own and its indexes'.

## Values, pages and reads (D529)

A row arrives as a JSON list (*checked*): INT64 as a string, a FLOAT as a
number or `"NaN"`/`"Infinity"`, NUMERIC as a string, JSON as its text, BYTES
as base64, DATE as `YYYY-MM-DD`, TIMESTAMP in UTC with up to nine digits, an
ARRAY as a list. A cell is text: numbers as written, BYTES shown as hex the
way PostgreSQL's are (`\x0102`), an ARRAY as its JSON.

A page is one `executeSql` in a strong single-use read-only transaction:
`SELECT` of the columns, the filters as typed parameters (`@p0` with a
`paramTypes` entry in GoogleSQL, `$1` in PostgreSQL), the reader's sort, then
the primary key, `LIMIT n+1 OFFSET m`. A primary key makes the order total.
Filters are the closed set every source has; a value is sent as a parameter
of the column's own type (`PG_NUMERIC` and `PG_JSONB` are annotations of
NUMERIC and JSON), so Spanner parses it and refuses what does not fit.

## Rows changed by their primary key (D530)

Every Spanner table has a primary key, so a row's handle is its key's values
as Spanner gave them. A change is one read-write transaction: the row read by
its key, its digest compared with the one the page showed, then a mutation
(`update`, `insert`, `delete`) committed in the same transaction — Spanner's
locks make the read and the write one. Mutations take values in the same
JSON as rows arrive in, in both dialects, so no statement is composed for an
edit. A generated column and a key column are not edited; a TIMESTAMP that
allows the commit timestamp takes `spanner.commit_timestamp()` when written
as that word. Deleting a parent row deletes its interleaved children when the
table says `ON DELETE CASCADE`, and is refused by Spanner otherwise; both are
said before the delete runs.

Foreign keys are read from `REFERENTIAL_CONSTRAINTS` and
`KEY_COLUMN_USAGE`, so references open both ways.

## The console (D531)

The console runs either dialect: the profile says GoogleSQL or PostgreSQL
from the database the console is opened on. A script is split into
statements by the dialect's own lexical rules (strings, quoted names,
comments, `$$` bodies in PostgreSQL). Each statement is a query, DML or DDL:

- a query runs in a strong read-only transaction and returns its rows;
- DML (and `SELECT … FOR UPDATE`) runs in a read-write transaction begun
  inline with the first statement; Auto-commit commits after each, a held
  transaction (D66) commits or rolls back when the person says so. Spanner
  refuses DML outside one (*checked*);
- DDL is sent with `updateDatabaseDdl` and waited for; consecutive DDL
  statements go in one call, which Spanner applies as one batch. DDL is not
  transactional and is refused inside a held transaction.

Rehearsal (D66) runs DML in a read-write transaction and rolls it back.
Explain is `queryMode: PLAN`, the plan's nodes as a tree; Stop deletes the
session the run uses, which Spanner answers by cancelling its statement.

## Structure and the designer (D532)

Columns, indexes and foreign keys are changed by DDL, each change one
`updateDatabaseDdl` waited for: add and drop a column, set and drop a
default, NOT NULL both ways (refused by Spanner while a row holds NULL, counted
first), a type changed where Spanner allows (`STRING` ↔ `BYTES`, a length),
an index made (unique, NULL_FILTERED, STORING) or dropped, a foreign key and a
check constraint added or dropped. A column cannot be renamed in Spanner;
that is a known deviation in ddl.md. The designer writes `CREATE TABLE` in the
database's dialect with its primary key and, optionally, `INTERLEAVE IN
PARENT`. A table made from rows (D72) takes its first column as the key.

## Reports, search, export and catalog actions (D533)

A System section of reports read like tables: the instances with their
capacity and edition, the databases with dialect, state and retention, the
DDL operations of a database, and Spanner's own statistics where the
instance keeps them (`SPANNER_SYS.QUERY_STATS_TOP_HOUR`,
`OLDEST_ACTIVE_QUERIES`, `TABLE_SIZES_STATS_1HOUR`); the emulator keeps none
and says so. Search reads names from `INFORMATION_SCHEMA` per database;
export reads by key pages. Catalog actions: make a database in either
dialect, drop one (refused while drop protection is on), make and drop a
schema, rename a table (`ALTER TABLE … RENAME TO`), drop a table and its
indexes, load a CSV file as a table, write tables as code.

Corrected while building it (*checked* on both the free instance and the
emulator): a schema is dropped only when empty, Spanner having no cascade;
PostgreSQL's rename moves a table of a named schema into `public` and takes
no qualified name, so such a table is not renamed; Spanner keeps an index of
its own behind each foreign key, which cannot be dropped by name and is left
out of the model; a table made from rows takes its first column as the key.

## Copying tables, metrics and the lab (D534)

Tables copy between Spanner connections with their structure (D182), the
target dialect's DDL written from the source's columns, rows by key pages and
mutations of at most 80,000 values a commit. Metrics come from Cloud
Monitoring (`spanner.googleapis.com/instance/cpu/utilization`, storage,
sessions); a dashboard preset draws them.

Corrected while building it: the description is in no dialect, so a copy
goes from GoogleSQL to PostgreSQL and back (*checked* on the free instance);
rows go in commits of 20,000 values, well under the limit, since indexes
count against it; the emulator starts with no instance, so the lab makes one. The emulator is a service template
(D80): a lab with an instance, a GoogleSQL and a PostgreSQL database of
sample tables. Backups are not here: Spanner's own backups are not offered on
a free trial instance, nor by the emulator, so nothing could check them, and
a program in a container (D87) has no Spanner client to run.

## Slices

1. Read only: options, session, catalog, relation, fetch, DDL, summary.
2. The console.
3. Row edits and references.
4. Structure and the designer.
5. Reports, search, export, catalog actions.
6. Copying tables, metrics, the lab.
