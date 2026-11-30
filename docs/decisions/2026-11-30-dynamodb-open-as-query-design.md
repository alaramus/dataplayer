# A DynamoDB table opened as a query

Date: 2026-11-30. Decision D520.

## Why

Every SQL type and MongoDB offer *Open as a query* above a table (D65): the
source writes the statement, quoting what its dialect quotes, and the console
opens with it. DynamoDB had a PartiQL console (D516) but no such statement, so
a person typed the table's name by hand — and the obvious statement,
`SELECT * FROM "t"`, is the one that costs most: without a WHERE on the
partition key PartiQL reads the table by Scan, billed for every item.

## What was weighed

- **The sample's attributes by name**, as BigQuery names its columns because
  it bills by the columns read. DynamoDB bills by the item read, whatever is
  returned, and the sample is the first hundred items, not every attribute
  there is: a list would hide attributes it never met. Rejected.
- **A WHERE on the partition key with an empty value**, so the statement is a
  Query from the start. It would be refused as written, and the console is
  where a person reads a table freely. Rejected.
- **`SELECT *` with a comment line above it** that names the partition key
  and says the statement is a Scan of the whole table. Chosen. A `--` line
  is accepted by DynamoDB's PartiQL (checked on DynamoDB Local 3.1.0) and is
  skipped by the console's classifier, which reads the first word past
  comment lines (D516).

`name` answers the table's quoted name and `columns` the sample's attributes,
quoted, for the editor's completion. A report is not a table and is refused.

## Decision

**D520.** *Open as a query* writes `SELECT * FROM "<table>"` under a comment
line saying that without a WHERE fixing the partition key, named, it is a
Scan of the whole table, billed for every item read. Identifiers are quoted
with double quotes, one inside doubled.

Not tried against AWS: that its PartiQL accepts `--` comments is AWS's
documentation and DynamoDB Local's behaviour, not seen on an account.
