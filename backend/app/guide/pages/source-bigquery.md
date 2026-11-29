# BigQuery

Google BigQuery, reached over its REST API with one of your Google Cloud
accounts. You browse projects, datasets and tables, read a table's rows a page
at a time and see how a table is built. A page that needs a query says what it
costs before it runs. How connections work in general is on the
[Connections](connections.md) page.

## What you can see

- Projects, their datasets, and the tables and views in each
- A table's rows a page at a time, free when not filtered or sorted
- Filtered and sorted pages, read by a query whose cost is said first
- A table's columns, partitioning, clustering, size and row count
- A table's DDL, generated from what BigQuery says about it
- GoogleSQL in a console, each run priced first; Explain as BigQuery's estimate
- Routines and models in a dataset, each as its DDL
- Jobs, datasets and locations as reports, read without a query
- A search by name, and every row downloaded

## What you can change

- Data and structure, through GoogleSQL in the console, its cost said first
- Datasets: made in a location you choose, and dropped
- Tables and views: renamed, copied, dropped; description, expiry, labels
- Columns: added, dropped, renamed, defaults; a type only widened
- New tables in the designer, partitioned and clustered
- Rows pasted from another connection, and CSV files, loaded at no cost
- Rows of a table with a primary key, in the grid, if paid queries are allowed

## Why BigQuery works differently here

BigQuery bills every query by the bytes it reads, at least 10 MB for each
table. Things that cost nothing in other connections — editing a cell,
reading a server's own tables — would cost money here every time. So some
things work differently from other connections, on purpose:

- **Rows are not edited in the grid.** In PostgreSQL or MySQL a cell is
  changed in place; here every change would be a paid query, and BigQuery
  rows have no key to find one by. Data is changed with `INSERT`, `UPDATE`,
  `DELETE` or `MERGE` in the console, where the cost is said first.
- **A page without a filter or an order is free**, read without a query. A
  filter or an order makes it a query, which is priced before it runs.
- **Every query has a ceiling and a question.** Above the connection's cost
  ceiling it is refused, and Google refuses it too; above the question
  threshold you are asked first, with the bytes and the price.
- **Downloading every row above the question threshold is refused**, since a
  download cannot stop to ask.
- **Explain shows BigQuery's estimate, not the plan's stages**: Google gives
  those only for a query that has run, and paid.
- **The reports come from BigQuery's free lists**, not from
  `INFORMATION_SCHEMA`, each query of which bills at least 10 MB. So there is
  no report on storage per table, partitions or slot use.
- **A search by column looks only at tables you opened** since the connection
  was made; asking every table would be a paid query on each search.
- **Rows come in by load jobs, which are free**, never by `INSERT` statements,
  which are paid; a table is copied by a free copy job.
- **A change of structure is checked by a free dry run first**, so what
  BigQuery would refuse is said before anything happens.
- **Unless the connection allows paid queries for convenience.** Ticked in
  the connection's window, it adds what costs at least 10 MB a query: the DDL
  exactly as BigQuery keeps it, the reports **Jobs, 30 days** and **Table
  storage** (which a project enables first; the report says how), a search by
  column over every table of the billing project's location, and a question
  rather than a refusal before a costly download. The ceiling and the question
  hold either way.
- **With paid queries allowed, a table that declares a primary key is edited
  in the grid.** BigQuery's rows have no identity of their own, so the key
  names the row; a table without one stays read only. Each change is a paid
  query, priced first: several cells or rows go as one change, all or nothing,
  and a change above the question threshold is sent to the console instead.
  If someone changed or removed a row since you read it, nothing is changed
  and the grid says so.

## Connecting

The window asks for:

- **Google Cloud account**: one of your accounts, added under
  [Cloud accounts](cloud-accounts.md). Its IAM roles decide what it may do:
  BigQuery Data Viewer to read tables, Job User to run queries;
- **Billing project**: where every query runs and is billed. Left empty, it is
  the project of the account's key;
- **More projects**: projects whose data the account may read, one per line,
  shown beside the billing project. `bigquery-public-data` holds Google's
  public datasets;
- **Cost ceiling**: Google refuses any query that would bill more than this.
  10 GB unless you change it;
- **Ask above**: a query estimated to read more than this is asked about
  first. 1 GB unless you change it;
- **Price per TiB**: used only to say what a query costs. Set it to 0 if your
  project pays for capacity rather than per byte, and only bytes are said;
- **Default location**: where a query that names no table runs. US when
  empty.
- **Allow paid queries for convenience**: off unless you tick it. Ticked,
  this connection may run paid queries of its own for convenience — see
  below what it gains.

**The BigQuery emulator** is a second way in, for tests on your own machine:
an address and a project, no account. It takes any request.

## The catalog

- The first level is the billing project, then each of the more projects.
- Inside a project are its datasets, picked above the list as a schema is
  elsewhere.
- Inside a dataset are its tables, views, materialized views, snapshots and
  external tables. The list does not count rows; a table's details do.
- A project the account may not list says so when opened.
- A dataset that holds routines or models shows a Routines and a Models
  folder first; each opens as its DDL. They are read, not changed, here.

## Rows

- A table or a snapshot with no filter and no order is read page by page
  without a query, which costs nothing.
- A filter, an order, a view, a materialized view or an external table makes
  the page a query. BigQuery first estimates it for free:
  - above the connection's ceiling the page is refused, naming the bytes;
  - above the question threshold the page asks first, with the bytes and the
    price, and **Read it** reads it;
  - otherwise it is read, and the line above the grid says what it billed,
    or that BigQuery answered from its cache.
- Each page, filter or order is its own query and is asked about again.
- Google bills at least 10 MB for each table a query reads.
- A table that requires a partition filter is read by a query only with a
  filter on its partitioning column; the refusal names it.
- Numbers arrive exactly as stored. Timestamps are shown in UTC with a `Z`.
  Structs and arrays are shown as JSON; bytes as base64.
- Structs, arrays, JSON and geography cannot be sorted or filtered.

## The console

- **Read** runs only reads; **Auto-commit** runs changes too. There is no
  manual transaction.
- Every run is priced first by BigQuery for free. Above the ceiling it is
  refused; above the question threshold Run asks once, with the bytes and the
  price, together with anything else it asks.
- Several statements that change rows run as one script in one transaction:
  if one fails, everything the run did is undone, and the statements before
  it say so. A statement that changes structure runs on its own.
- A parameter is written `@name` and arrives as text: cast it where the
  statement needs another type, `CAST(@id AS INT64)`.
- Each statement's line names its job, what it billed and its slot time, or
  that BigQuery answered from its cache. **Stop** cancels the job.
- Not run here: Legacy SQL, `EXPORT DATA`, `LOAD DATA`, external tables,
  connections, `GRANT` and `REVOKE`, capacity and reservations, script
  variables, procedures, and `BEGIN`, `COMMIT` or `ROLLBACK` written by hand.
- **Explain** shows what BigQuery estimates before a run: the statement's
  type, the bytes, the price, the columns and the tables it reads.

## Changing structure

- Every change from the catalog is first sent to BigQuery as a free dry run;
  what BigQuery refuses is said before anything happens.
- **New dataset** on a project asks for its name, its location — which cannot
  be changed later — how many days new tables are kept, and a description.
- **Drop dataset** counts what the dataset holds and drops it only when
  **Also drop everything in it** is ticked.
- **Rename** works on a table; a view is made again in the console. **Drop**
  takes several at once, each dropped on its own.
- **Copy table** copies a table into a dataset of the same project and
  location, at no cost.
- **Description, expiry and labels** opens with what the table has; an empty
  field clears it. Labels are one `key=value` per line.
- Columns: a new column may be empty, an existing one can stop requiring a
  value but not start, and a type only widens: `INT64` to `NUMERIC`,
  `BIGNUMERIC` or `FLOAT64`, `NUMERIC` to `BIGNUMERIC` or `FLOAT64`. A column
  the table is partitioned or clustered by is kept.
- **Create table** opens the designer. **Engine** chooses no
  partitioning, partitioning by a date or time column's day, hour, month or
  year, or by the day rows were loaded, and up to four columns to cluster by.
  BigQuery has no keys, indexes or checks to make.
- BigQuery allows about five changes to one table in ten seconds; past that a
  change waits a few seconds and tries again.

## Reports, search and downloads

- **System**, above the projects, holds three reports, none of which bills:
  **Jobs** (the billing project's last day: who ran what, how long, what it
  billed), **Datasets** (location, tables, default expiry) and **Locations**.
- A search by name walks every dataset of the shown projects, which takes a
  while on a large project such as `bigquery-public-data`. A search by column
  looks only at the tables you opened since the connection was made.
- Downloading every row of a table with no filter or order costs nothing.
  With one it is a query, priced first; above the question threshold the
  download is refused with its cost, since it cannot stop to ask.
- The **BigQuery jobs** dashboard shows the last hour's jobs, bytes billed,
  slot time and who ran them.

## Loading rows

- Rows copied from another connection are pasted into a dataset as a new
  table, or into a ticked table, by a load job, which BigQuery does not bill.
- **Load from CSV** on a dataset makes a table of text columns from a file.
- Every value is checked against its column first; a value that does not fit
  is named with its row, and nothing is loaded.
- A failed load leaves nothing behind: the new table arrives with its rows or
  not at all.
