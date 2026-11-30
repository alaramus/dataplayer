# DynamoDB

Amazon DynamoDB, a region's tables read and changed with an AWS account, or
DynamoDB Local at its own address. A table states its key and nothing else, so
its columns are found from its items. Tried on DynamoDB Local 3.1.0 and on
moto; no real account has been used yet.

Decisions here: D511, D512, D513, D514, D515, D516, D517, D518, D519, D520, D521, D522, D523, D524.

```
backend/app/adapters/
├── aws_api.py             an AWS API with an account's keys or an emulator's (D505, D511)
├── page_tokens.py         pages walked by tokens (D506)
└── dynamodb/
    ├── options.py         the form: an AWS account and region, or DynamoDB Local
    ├── session.py         the API asked, its words for refusals
    ├── tables.py          DescribeTable, TTL and a sample, kept per table
    ├── values.py          typed attribute values as text and back
    ├── expressions.py     filters and conditions of placeholders only
    ├── fetch.py           Query or Scan, pages by LastEvaluatedKey, the cost
    ├── query.py           the PartiQL console, a table opened as a query
    ├── console.py         the AWS CLI as the terminal
    ├── table_copy.py      both ends of a copy of tables
    ├── writes.py          a table made, waited for, written in batches
    ├── files.py           a CSV file loaded, tables written as code
    ├── rows.py            an item's handle: its key and a digest
    ├── update.py          items changed, added and deleted by their key
    ├── documents.py       items whole, in DynamoDB's own JSON
    ├── reports.py         the Region section: tables, capacity, indexes, limits
    ├── actions.py         tables, global indexes and TTL, previewed as requests
    ├── search.py          names searched, every item of a read exported
    ├── metrics.py         items and size per table, capacity from CloudWatch
    ├── samples.py         the lab of a DynamoDB Local started here
    ├── catalog.py, relation.py, content.py
    └── adapter.py         the facade, registered as `dynamodb`
```

## D511. One type, an AWS account or DynamoDB Local

The form is a discriminated union. *AWS account*: one of the owner's AWS
accounts (D451) and a region, empty for the account's, asked through `AwsApi`
as CloudWatch is (D505). *DynamoDB Local*: an endpoint (an http origin and
nothing else), a region, and an access key that is a plain name, since without
`-sharedDb` DynamoDB Local keeps a set of tables per key and region. No
account is involved; `AwsApi` takes the endpoint and fixed keys that never
expire. `AwsApi.call(..., passing=…)` raises `Refused` for codes the caller
reads itself — a failed condition is DynamoDB's answer to a write, not a
failure. Category *Key-Value Stores*, one card with AWS's DynamoDB icon (D510).

The catalog is a *Region* section of reports (D517), then the region's tables
by `ListTables` (2,000 at most). The section comes first because the tables
are plain nodes of the top level, not groupings: the screen lists plain nodes
in the order given, before what ticked groupings hold, which is how another
source's section, beside its databases, ends up first. A table's node id is
its name; a report's
begins with a backslash, which no table name holds. The listing carries no
counts — each would be a `DescribeTable`; the path, the summary and the
*Tables* report do. A table's facts are `DescribeTable`, `DescribeTimeToLive`
and a sample, kept thirty seconds per adapter. The definition is those two
answers as a JSON tree; DynamoDB has no DDL.

Known deviations:

- **Not tried against AWS.** The account's path is exercised through moto;
  IAM refusals, throttling and the six-hourly refresh of item counts are
  read from AWS's documentation, not seen.

Spec: [Amazon DynamoDB as a source](../../decisions/2026-11-30-dynamodb-design.md)

## D512. Items as rows, attributes found from the items

The columns are the key, then the keys of the secondary indexes, then every
attribute met in the first 100 items a Scan answers, in the order met. A type
is the one the sample agrees on (`S`, `N`, `B`, `BOOL`, the sets, `L`, `M`),
else *Mixed*; an attribute only ever NULL has none. An attribute met only on a
page is shown and offered for nothing, as MongoDB's (D284).

A value crosses as text (D23): a number by its own digits, never through a
float; bytes as base64; `true`/`false`; NULL and an absent attribute alike as
an empty cell. A set, a list and a map cross as JSON with numbers unquoted,
bytes as base64 and a set as an array. Typed back, text is read as the
attribute's type: 38 digits and DynamoDB's exponent range for a number, a
non-empty array of distinct elements for a set, JSON for a list or map (an
array a list, an object a map). A mixed attribute takes text as a string:
digits are not guessed into a number.

Spec: [Amazon DynamoDB as a source](../../decisions/2026-11-30-dynamodb-design.md)

## D513. Query when a filter names the key, Scan otherwise

A filter fixing the table's partition key with `=` reads by Query; so does
one fixing a global index's partition key, if the index projects `ALL`
attributes and is active — an index projecting less would show items short
of their attributes. With the table's partition key fixed and a filter on a
local index's sort key but none on the table's, the local index is queried.
The sort key's filters become the key condition: one of `=`, `<`, `<=`, `>`,
`>=`, *starts with*, or a lower and an upper bound read as `BETWEEN`; anything
else on it is refused with the operators it takes. Every other filter is the
filter expression. Only a Query sorts, by its sort key (`ScanIndexForward`);
sorting a Scan is refused with how to Query.

Every attribute name reaches an expression as `#n0`, every value as `:v0`,
after the name was found among the table's columns and the operator among
its column's (D2). `is_null` is `attribute_not_exists` or a NULL value; `in`
takes 100 values at most; *contains* on a set looks for an element.

Pages are walked by `LastEvaluatedKey`, kept per question with `page_tokens`
(D506), 10,000 items deep and 40 requests a page at most: `Limit` counts items
read, not matched, so a filter matching little answers short pages. Reads are
eventually consistent, half the cost. Every page's cost note says what it
used, in read capacity units summed over its requests; a Scan's also says how
many items it read for how many shown, and which key to filter to Query
instead.

Spec: [Amazon DynamoDB as a source](../../decisions/2026-11-30-dynamodb-design.md)

## D514. An item changed by its key, if it is still the item read

A row's handle is the key as DynamoDB's own JSON (bytes as base64, sets
sorted) and a digest of the whole item. A change reads the item again with a
strongly consistent `GetItem`, goes on only if it digests the same, and writes
with `UpdateItem` under a condition that every attribute read is still equal
(`=` compares sets, lists and maps whole; checked on DynamoDB Local 3.1.0); an
item of more than 150 attributes is held to the attributes the change touches,
since a condition is at most 4 KB. A failed condition is a conflict, and the
page is read again. A cell emptied `REMOVE`s the attribute. The key is never
edited: an item is named by it. A list or map holding a set or bytes is not
written back from its JSON, which lost them; the person is sent to the
documents view (D519) or PartiQL.

A new item needs its whole key and is put with `attribute_not_exists` on the
partition key, so it never replaces one. A block of new items goes by
`TransactWriteItems`, a hundred at a time; if a later hundred is refused, the
earlier ones are deleted again, so the block goes in whole or not at all. A
delete is the same read, digest and condition as a change.

Known deviations:

- **An attribute added in between is not seen.** The condition holds the
  attributes read; one somebody added meanwhile does not fail it.
- **Undoing a block is not atomic.** Between a refused hundred and the
  deletes, the earlier items are visible to other readers.

Spec: [Amazon DynamoDB as a source](../../decisions/2026-11-30-dynamodb-design.md)

## D515. Tables, global indexes and TTL by actions with a preview

Five actions (D9): *New table* at the top — a name, a partition key and an
optional sort key with their types (S, N, B), on-demand or provisioned
capacity; *New global index* and *Drop global index*; *Time to live*, which
names the attribute to turn TTL on or turns it off; *Drop*. Every preview is
the request the action would send, as JSON: DynamoDB has no dry run, and the
request is the whole of what happens. A new index's key attribute must keep
the type it already has as a key. *Drop* is blocked until the table's name is
typed, and while deletion protection is on; its preview names the items, the
bytes and the indexes. A table and a global index are built by AWS after the
answer: the result says so, and the *Indexes* report shows the status.
`ResourceInUseException` — a second table of one name, a change while an
index builds — is a conflict said in the action's words.

Known deviation:

- **Streams and table class are changed in AWS.** A local index, a table
  class and deletion protection at creation, and capacity and protection
  afterwards, came later (D524).

Spec: [Amazon DynamoDB as a source](../../decisions/2026-11-30-dynamodb-design.md)

## D516. A PartiQL console

The console runs PartiQL through `ExecuteStatement`, one statement after
another, each kept the moment it is answered. A statement is classed by its
first word, past whole lines of `--` comment: `SELECT` reads; `INSERT`,
`UPDATE` and `DELETE` write, `DELETE` marked destructive; anything else is
refused before it is sent. Statements are split by `;` outside quoted strings
and identifiers. A run that writes holds that one statement alone, as
Cassandra's does (D343): DynamoDB has no transaction a run could hold open and
no dry run, so there is no manual mode and no rehearsal. `?` parameters are
refused; values are written into the statement.

A `SELECT` reads its pages by `NextToken`, 100 at most, up to the run's row
ceiling; columns are the attributes in the order met, typed as a page's are
(D512). Each statement's notice says the capacity it used, as DynamoDB
answered it (DynamoDB Local answers none for PartiQL). Cancel stops between
pages; a request already sent is let finish.

A statement DynamoDB refuses is told in DynamoDB's own message, with every
ARN taken out (`AwsApi.message_of`): the person wrote it and needs to know what
is wrong. Every other refusal stays reduced to a kind and a sentence (D505).

Known deviation:

- **No transactions.** `ExecuteTransaction` and `BatchExecuteStatement` are
  not offered: a run's statements are separate requests.

Spec: [Amazon DynamoDB as a source](../../decisions/2026-11-30-dynamodb-design.md)

## D517. Reports, search and export

A *Region* section holds four reports, each read whole from calls that bill
nothing and narrowed here (`listed`): *Tables* — key, status, capacity mode,
items, size, the count of global and local indexes, the TTL attribute, table
class, deletion protection, made when; *Capacity* — each table and global
index, its mode and provisioned read and write units; *Indexes* — each
secondary index, its key, projection, status, items and size; *Limits* —
`DescribeLimits`. A report describes 200 tables at most, each a
`DescribeTable`, kept thirty seconds as the catalog's are.

Search finds tables by name from `ListTables`, which bills nothing, and
reports by their title; attributes are not searched, since each table's
would be a sample that bills (D517). An export walks a read to its end, Query
or Scan as the page would, with no depth ceiling: it bills like the page. A
column of an export is any attribute; an item without it gives an empty cell.

Spec: [Amazon DynamoDB as a source](../../decisions/2026-11-30-dynamodb-design.md)

## D518. Metrics and DynamoDB Local started here

A poll reads each table's items and size from `DescribeTable` (50 tables at
most) and the region's count of tables. With an AWS account it also asks
CloudWatch's `GetMetricData` for the last minute's consumed read and write
capacity and throttled requests of each table, as CloudWatch Metrics'
DynamoDB layout reads them (D508), per second; CloudWatch refusing leaves the
table readings standing. One layout, *DynamoDB tables*.

A service template starts `amazon/dynamodb-local:3.1.0` with `-sharedDb
-inMemory`; it checks no key, so it has no credential, and its port is
published on the loopback only (D86). Its connection is the *DynamoDB Local*
way in at the service's `host:port`, read as plain HTTP. The lab is two
tables made by the adapter's own calls: `lab_orders` (customer and time, a
global index on status, a local one on the total, items of every type) and
`lab_events` (an id, items expiring by TTL).

Known deviations:

- **The service keeps nothing.** The image's user cannot write a mounted
  volume, so the tables live in memory and a restart empties them.
- **No backup.** DynamoDB's backups and exports to S3 are AWS's own and need
  a real account. Copying tables between connections came later (D522).

Spec: [Amazon DynamoDB as a source](../../decisions/2026-11-30-dynamodb-design.md)

## D519. Items as documents, in DynamoDB's own JSON

A table offers *View as documents* after *View as table* (D295): the grid's
read — Query or Scan, its filters, order and pages, the same kept tokens —
with each item written as `aws dynamodb get-item` writes it, every value an
object of one type name (`{"S": …}`, `{"N": "1.50"}`, `{"SS": […]}`,
`{"M": {…}}`), bytes as base64. The page's `notation` is `dynamodb_json`, so
the tree draws a scalar or a set as its value with its type named and opens a
list or a map into what it holds; the item itself is a plain object of
attributes. An item's `title` is its key's values; the page's `notice` is the
read's cost, as the grid's note says it (D513). An item past 1 MB of text
shows its beginning and is not edited.

An edit is the whole text. Each attribute is read back by its type name — a
number must be a string of digits, a set non-empty and without repeats — and
compared with the item as stored; only what differs is set or removed, under
D514's condition that the item is still the one read. A key left out of the
text is the item's; a key changed is refused. Nothing is lost on the way back,
so a list or map holding a set or bytes, which the grid cannot write (D514),
is edited here. A new item and a clone, which keeps its key for the person to
change, are put so that they replace none. A change by paths
(`FieldChanges`) is not taken: the client sends none.

Spec: [DynamoDB items as documents](../../decisions/2026-11-30-dynamodb-documents-design.md)

## D520. A table opened as a query, its Scan said

*Open as a query* above a table writes `SELECT * FROM "<table>"` under a `--`
line saying that without a WHERE fixing the partition key, named, it is a Scan
of the whole table, billed for every item read. Every attribute rather than
the sample's: DynamoDB bills by the item read, and the sample is not every
attribute there is. The `columns` the editor completes are the sample's,
quoted with double quotes as every identifier is; a report is refused. A `--`
line is accepted by PartiQL on DynamoDB Local 3.1.0 and skipped by the
console's classifier (D516).

Known deviation:

- **Not tried against AWS.** That AWS's PartiQL takes the comment is its
  documentation, not seen on an account.

Spec: [A DynamoDB table opened as a query](../../decisions/2026-11-30-dynamodb-open-as-query-design.md)

## D521. The AWS CLI as the terminal

A connection's terminal is bash in `amazon/aws-cli:2.42.7` (D286), the image's
entrypoint `aws` replaced by `sh` (`ConsoleProgram.entrypoint`). DynamoDB
Local's way gives `AWS_ENDPOINT_URL_DYNAMODB`, what `--endpoint-url` says for
every DynamoDB command, and the connection's access key. An account's way
gives the account's keys when they are already a session's, else an hour's
made from them by STS `GetSessionToken`, so a key that never expires stays on
this server; the region is the connection's, else the account's.

The keys reach the container in its environment, are written into
`~/.aws/credentials` under `umask 077` before bash starts and are unset, so
`env` in the terminal does not show them. `HISTFILE` and `LESSHISTFILE` are unset and the CLI's
`cli_history` disabled. `ConsoleProgram`'s `repr` names environment keys only,
so the server's log never holds a value.

Known deviations:

- **The container's environment holds the keys.** `docker inspect` on the
  daemon shows them while the terminal is open, as for every console (D286).
- **An hour, then refused.** Keys are not renewed in a running terminal.
- **Not tried against AWS.** `GetSessionToken` is answered by moto; the CLI
  was run against DynamoDB Local 3.1.0.

Spec: [The AWS CLI as a DynamoDB terminal](../../decisions/2026-11-30-dynamodb-terminal-design.md)

## D522. Tables copied into another DynamoDB

DynamoDB is both ends of a copy of tables (D182). A table is described by its
`DescribeTable` answer cut to what `CreateTable` takes: the key and its
attribute definitions, the global and local indexes with their projections,
the capacity mode with its read and write units (each global index's too) and
the table class. The plan shows that request as JSON; it is all that is made.
Time to live, the stream and deletion protection are listed as left behind.

The place is the region itself, the catalog's top level (`""`): a destination
with no groupings is offered its top level by the copy window. A name taken
there is a conflict, and the free one offered is `…_copy`. The destination
makes every table, waits until it and its global indexes are `ACTIVE` (ten
minutes at most), then writes the items, each a line of DynamoDB's own JSON
read by Scan, 25 a `BatchWriteItem`, unprocessed items sent again with a
growing pause eight times. Any failure, refusal or cancel deletes every table
the copy made, waiting while one is still being made.

Known deviations:

- **No snapshot.** The Scan reads items as they are when it reaches them.
- **Billed at both ends.** The plan warns that every item is read by Scan
  and written once, and that provisioned capacity may throttle the writes.
- **Not tried against AWS.** Checked on DynamoDB Local 3.1.0, where a table
  is active at once; AWS's minutes of `CREATING` are read from its documents.

Spec: [DynamoDB tables copied between connections](../../decisions/2026-11-30-dynamodb-table-copy-design.md)

## D523. A file loaded as a table, tables written as code

*Load from CSV* at the top of the catalog makes an on-demand table of a
delimited file, read by the shared `csv_load` with its ceilings (16 MB, 5,000
rows). A file states no types and DynamoDB needs a key, so the first column
kept is the partition key, a String, and every value is a String; an empty
cell is no attribute. A key missing or met twice is refused before anything
is made: `BatchWriteItem` would let a later line replace an earlier one. The
table is made, waited for and written as a copy's is (`writes.py`, D522), and
deleted again if a write fails. The upload window, finding no schema in the
connection, asks for none.

*Model as code* on ticked tables writes their relation models — the key, the
indexes' keys and the sample's attributes (D512) — through the shared
`model_code` as SQLAlchemy, Django or DBML (D73).

Known deviations:

- **No job for a larger file.** A file past the ceilings is refused: the job
  that loads one elsewhere needs a source that makes relations from columns
  and inserts rows into them, which DynamoDB is not.
- **No composite key, no types.** A sort key or a Number is made afterwards
  by copying the table into one made by *New table*, or by PartiQL.

Spec: [A file loaded into DynamoDB, tables as code](../../decisions/2026-11-30-dynamodb-files-design.md)

## D524. A local index, table class and protection at birth; Capacity

*New table* (D515) also takes one local index — its sort key, a String,
Number or Binary attribute other than the table's key, under the table's
partition key, and its projection — a table class and deletion protection. A
local index exists only from a table's creation, so it is refused without a
sort key on the table.

*Capacity*, on a table, changes its capacity mode, provisioned read and write
units and deletion protection by `UpdateTable`, previewed as the request with
the table as it stands. A field left *As it is*, or units at 0, keeps the table's own.
Only what differs is sent: DynamoDB refuses units equal to the current ones,
and an empty change is refused before it is sent. A table turned provisioned
gives each global index the table's units, which DynamoDB requires; units on
an on-demand table are refused. `ResourceInUseException` is the busy table's
conflict, as for every action here.

Known deviations:

- **One local index.** The form takes one; AWS allows five.
- **Table class unseen locally.** DynamoDB Local 3.1.0 accepts a table class
  and never reports it; that AWS keeps it is its documentation.
- **AWS's limits on switching** — a mode changed at most so often — are
  AWS's refusal, shown as it comes; DynamoDB Local has none.
- **No change of class or streams.** `UpdateTable` takes them; they are left
  to AWS.

Spec: [DynamoDB capacity and a new table's options](../../decisions/2026-11-30-dynamodb-capacity-design.md)
