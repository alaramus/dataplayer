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

## What you can change

- Data and structure, through GoogleSQL in the console, its cost said first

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

**The BigQuery emulator** is a second way in, for tests on your own machine:
an address and a project, no account. It takes any request.

## The catalog

- The first level is the billing project, then each of the more projects.
- Inside a project are its datasets, picked above the list as a schema is
  elsewhere.
- Inside a dataset are its tables, views, materialized views, snapshots and
  external tables. The list does not count rows; a table's details do.
- A project the account may not list says so when opened.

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

## What BigQuery does not have here yet

- Datasets, tables and columns made, renamed and dropped from the catalog
- Routines and models in a dataset
- Jobs, datasets and locations as reports; search; downloading every row
- Copying tables in and out, and loading files
