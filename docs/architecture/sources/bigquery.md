# BigQuery

What a BigQuery source is, how it signs in with a Google Cloud account and
reaches the REST API, what its catalog shows, how its values and pages cross to
the grid, what a page costs and how the person is asked, and the test stand.
The contract every source type follows is in [contract.md](contract.md);
signing in with a cloud account is in [cloud-auth.md](cloud-auth.md). Read
this before changing the `bigquery` adapter.

Decisions here: D480, D481, D482, D483, D484, D489.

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
The connection string is `bigquery://<billing project>`.

*Checked* on 2026-11-28 with the owner's project: the service account with
Job User, Data Editor and Resource Viewer runs `SELECT 1`, makes and drops a
dataset; `projects.list` names only projects the account holds a role in, so
public data is reached through "more projects".

Spec: [A BigQuery source](../../decisions/2026-11-28-bigquery-source-design.md)

## D481. Projects as folders, datasets as groupings, tables and views

The catalog's first level is the billing project and each of the more
projects, as directories. Inside a project are its datasets
(`datasets.list`, `all=true`), schema nodes whose `term` is `dataset`, so the
picker above the list says Datasets. Inside a dataset are its tables
(`tables.list`): a table, a snapshot, a clone and an external table are
`table` nodes, a view and a materialized view `view` nodes. Each level is cut
at 10,000. A project the account may not list says so when opened, naming it.

A node id is the project escaped as D229's database part (a project may hold
`.` and `:`), then the dataset and the table, neither of which may hold a dot.

`tables.list` counts nothing; `tables.get` gives the relation model (columns
with their modes, the description, `numRows`, `numBytes`), the summary
(created, modified, partitioning) and the DDL, generated here in GoogleSQL's
words — partitioning, clustering, labels, expiry and
`require_partition_filter` included — and marked as generated (D57). Nothing
is changeable yet: the model says so in each gate.

**Known deviation**: routines and models are not listed in this slice. No node
kind fits a read-only routine, and the emulator does not serve
`routines.list`; they come with the structure slice (D486).

Spec: [A BigQuery source](../../decisions/2026-11-28-bigquery-source-design.md)

## D482. A page without a filter or an order costs nothing

A table's or a snapshot's page with no filter and no order is
`tabledata.list` (`startIndex`, `maxResults`), which is free. Anything else —
a filter, an order, a view, a materialized view, an external table — is a
query built from the closed set of predicates: every column checked against
`tables.get` and quoted with backticks, every value a named parameter typed by
its column, `LIMIT` and `OFFSET` written from integers. Containment and prefix
are `STRPOS` and `STARTS_WITH`, so `%` and `_` are characters. The grid never
edits a row; each gate says the console is where a change is written.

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
A page read by a query says above the grid what it billed, or that the cache
answered.

The question is a banner over the grid rather than D66's dialog: a page is a
read the grid makes by itself, and a dialog would open on every page turn.

*Not checked*: whether `maximumBytesBilled` applies under capacity pricing;
the project has no reservation, and buying one to find out costs money.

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
`mode: REPEATED`; `datasets.get` names no location.

Spec: [A BigQuery source](../../decisions/2026-11-28-bigquery-source-design.md)
