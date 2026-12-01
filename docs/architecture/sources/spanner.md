# Spanner

What a Spanner source is, how it signs in with a Google Cloud account and
reaches the REST API, how its sessions outlive a request, what its catalog
shows in either dialect, and how its values and pages cross to the grid.
The contract every source type follows is in [contract.md](contract.md);
signing in with a cloud account is in [cloud-auth.md](cloud-auth.md). Read
this before changing the `spanner` adapter.

Decisions here: D527, D528, D529.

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
the roles; `ABORTED` is a conflict that may be tried again.

The emulator is `gcr.io/cloud-spanner-emulator/emulator:1.5.59`, REST on port
9020, under the `tools` profile and in CI. It keeps nothing between starts and
has no seed, so the tests make their own instance and databases
(`tests/adapters/spanner_stand.py`). It aborts — taking every database with
it — on a commit writing NULL into a table a change stream watches (*checked*);
the stand has no change stream.

Spec: [2026-12-01-spanner-source-design.md](../../decisions/2026-12-01-spanner-source-design.md)

## D528. Instances, databases, schemas, tables

The root lists the project's instances (or the one named) as folders; a
database is a grouping called a database. The database's own schema — `""` in
GoogleSQL, `public` in PostgreSQL (*checked*) — is not a level: its tables and
views are the database's children, after each named schema, a grouping of its
own.

A node id is the parts joined by dots: `instance`, `instance.database`,
`instance.database.schema`, `instance.database.schema.table`. None may hold a
dot; a table's schema is always written, the default included (`i.d..Singers`,
`i.d.public.singers`).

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
