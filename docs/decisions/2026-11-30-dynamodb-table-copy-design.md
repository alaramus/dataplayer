# DynamoDB tables copied between connections

Date: 2026-11-30. Decision D522.

## Why

Moving a table from DynamoDB Local to an account, or between regions, is
the first thing a person does after trying a design locally. AWS's own ways —
a backup restored, an export to S3 imported — need a real account at both
ends and S3 between them. Copying tables with their structure already exists
for every SQL type, MongoDB and Cassandra (D182); D518 recorded DynamoDB as
not offering it.

## What was weighed

- **The description.** `DescribeTable` holds more than `CreateTable` takes:
  status, counts, ARNs, the number of decreases today. The copy carries what
  makes the same table — the key, both kinds of index with their projections,
  the capacity mode and its units, the table class — and lists what it does
  not: TTL, the stream, deletion protection. Those three are switched on by
  separate calls after a table exists, and a copy that turned deletion
  protection on could not take its own failure back.
- **Where the copy goes.** DynamoDB has no grouping between the region and a
  table, so the place is the top level, `""`. The copy window offered only
  schemas; it now offers the top level when the destination has none, and
  the destination's plan refuses a place it cannot take.
- **Writing the items.** `TransactWriteItems` would make each hundred atomic,
  but costs twice; a copy is undone by deleting the table anyway.
  `BatchWriteItem` with its unprocessed items sent again is what AWS's own
  tools use. Chosen.
- **Waiting.** A table on AWS is `CREATING` for seconds to minutes and takes
  no item until `ACTIVE`; a global index made with it holds the table there
  too. The copy polls `DescribeTable` each second, ten minutes at most.

## Decision

**D522.** DynamoDB is both ends of a copy of tables. The plan is each
`CreateTable` request as JSON; the copy makes every table, waits for each to
be active, then writes the items read by Scan as DynamoDB JSON, 25 a
`BatchWriteItem`. Any failure deletes every table it made. A name taken is a
conflict; the free one offered is `…_copy`.

Checked on DynamoDB Local 3.1.0: a table with a global and a local index and
every attribute type arrives equal, provisioned units are carried, a broken
item leaves no table behind. No real account was used.
