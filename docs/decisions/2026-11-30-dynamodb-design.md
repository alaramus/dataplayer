# Amazon DynamoDB as a source

Date: 2026-11-30. Decisions D511–D518.

## Why, and what it is not

DynamoDB is the AWS database people meet most after RDS, and the last AWS
service the CloudWatch work (D505–D510) left as only a layout of metrics. It is
a key-value and document store: a table states its key and nothing else, every
value carries its type, and the cost of a read is what the person pays for,
item by item. So it is not copied from an SQL source. It takes MongoDB's way of
finding columns from the items (D284), Cassandra's way of naming a row by its
key and never changing the key (D343), and BigQuery's habit of saying what a
read cost (D484).

There is no real AWS account at hand. Everything is tried on DynamoDB Local
(`amazon/dynamodb-local:3.1.0`) and on moto; what neither can show is said so
in the architecture file.

## Facts checked on DynamoDB Local 3.1.0

- `DescribeTable` answers `ItemCount` and `TableSizeBytes` at once; AWS
  refreshes them about every six hours. An on-demand table answers a
  `ProvisionedThroughput` of zeros beside `BillingModeSummary`.
- `Scan`'s `Limit` counts items read, not items matched: ten read with a filter
  answered five and a `LastEvaluatedKey`. `ReturnConsumedCapacity: TOTAL`
  answers capacity units on Local too.
- `Query` with `ScanIndexForward: false` reads the sort key backwards.
- A failed condition is `ConditionalCheckFailedException`; with
  `ReturnValuesOnConditionCheckFailure: ALL_OLD` it carries the item as it is.
- `=` in a condition compares a set, a list and a map whole; a set in another
  order is equal; `1.50` equals `1.5`.
- Creating a global index answers at once with the index `CREATING`; another
  change while it builds is `ResourceInUseException`. So is a second table of
  one name.
- `TransactWriteItems` refuses the whole by `TransactionCanceledException`,
  with a reason per item.
- PartiQL: `SELECT` on a table or `"table"."index"`, with `?` parameters and
  `NextToken`; a malformed statement is `ValidationException` with a message
  that says what is wrong. `DescribeLimits` answers 80,000 and 40,000 units.
- `DescribeTimeToLive` and `UpdateTimeToLive` work on Local.

## The decisions

**D511. One type, two ways in.** An AWS account and a region, as CloudWatch
(D505), through the shared `AwsApi`; or DynamoDB Local at its address, with a
key of the connection's that never expires and no account at all. `AwsApi`
gains an endpoint and fixed keys for this, and lets a caller read some refusal
codes itself (`passing`), since a failed condition is an answer to DynamoDB's
writes, not a failure. The catalog is the region's tables, then a *Region*
section of reports. A table's node id is its name: names hold letters, digits,
`_`, `-` and `.`, so the backslash of a report's id never meets one. A table's
facts — `DescribeTable`, `DescribeTimeToLive` and a sample — are kept thirty
seconds per adapter.

**D512. Items as rows, their attributes found from items.** A table states its
key alone. The columns are the key, then the keys of its indexes, then every
attribute met in the first hundred items a Scan answers, typed by what the
sample agrees on, else *Mixed*. An attribute met only on a page is shown and
offered for nothing, as MongoDB's (D284). A value crosses as text: a number by
its own digits, bytes as base64, a set, list and map as JSON with numbers
unquoted. Typed back, the text is read as the attribute's type; a mixed
attribute takes text as a string rather than guessing a number from digits.

**D513. Query when the key is named, Scan otherwise, and the cost said.** A
filter fixing the partition key with `=` reads by Query: the table's key, else
a global index's that projects every attribute (an index projecting less would
show items short of attributes). The sort key's conditions become the key
condition — one, or a lower and an upper bound as `BETWEEN`; the rest the
filter. Without such a filter the page is a Scan, and only a Query sorts, by
its sort key. Every name and value reaches an expression only as `#n` and `:v`
placeholders (D2). Pages are walked by `LastEvaluatedKey` with `page_tokens`,
ten thousand items deep and forty requests a page at most. Every page says in
its cost note what it read and what it used; a Scan says how to Query instead.

**D514. An item changed by its key, if it is still the item read.** The handle
is the key as DynamoDB's JSON and a digest of the item. A change reads the item
by its key, strongly consistent, compares the digest, then writes under a
condition that every attribute read is still equal; a hundred and fifty
attributes at most, past which the condition names the attributes touched. A
cell emptied removes the attribute. The key is never edited. A new item is put
with `attribute_not_exists`; a block of them goes by `TransactWriteItems` a
hundred at a time, earlier hundreds taken out if a later one is refused. A list
or map holding a set or bytes is not written back from its JSON, which lost
them.

**D515. Tables and global indexes made and dropped by actions with a preview.**
Make a table (key, types, capacity mode), drop a table, make and drop a global
index, turn TTL on and off. Each preview shows the request as JSON before it is
sent; dropping a table names its items and needs its name typed. An index is
built by AWS after the answer, so the action says it is building.

**D516. A PartiQL console.** One statement a run, through `ExecuteStatement`,
with its pages by `NextToken`. A statement is classed by its first word:
`SELECT` reads, `INSERT`, `UPDATE` and `DELETE` write and are rehearsed by
nothing, since DynamoDB has no dry run. A refused statement is told with
DynamoDB's own message, ARNs taken out (D184): the person wrote it and needs to
know what is wrong.

**D517. Reports, search and export.** *Tables*, *Capacity*, *Indexes* and
*Limits* from the describing calls, which bill nothing, read whole and narrowed
here. Search names tables. Export walks a read to its end, Scan or Query, with
no depth ceiling but a count of what it read.

**D518. Metrics and a lab.** A poll reads each table's items and size from
`DescribeTable`; with an account, consumed read and write capacity and
throttles of the last minutes from CloudWatch, as D508's layout reads them. A
service template starts DynamoDB Local; its lab is a table of orders made by
the adapter.

## Plan of slices

1. Read: options, catalog, items as rows, Query and Scan, the definition, the
   reports (D511–D513, D517's reports).
2. The PartiQL console (D516).
3. Items changed by their key (D514).
4. Tables, global indexes and TTL by actions (D515).
5. Search and export (D517).
6. Metrics, the service template and its lab (D518).
