# Data sources

What each source type is and where the code shared by all of them sits.
Which file to open for what is the table in
[AGENTS.md](../../../AGENTS.md#read-before-changing).

A type with a file of its own keeps everything there: the paragraph saying
what it is, its package's map of files, its decisions. Only the three types
with no file of their own — PostgreSQL, File and Redis — are described here.

## PostgreSQL, File and Redis

**PostgreSQL** — schemas and relations, safe schema create/rename/drop and
relation moves, bounded relation DDL, server-side paging and sorting, streaming
whole-relation export, six reports it publishes about itself, a connection
string composed by the driver and parsed back from a pasted one, two ways of
connecting (`user_password` and `no_auth`), and connections that outlive a
request in a pool. Relations the server owns are read but never changed.

**File** — the personal directory every user owns. The catalog is directories
and files, and every leaf declares its ordered representations: delimited data
opens as a table, JSON and JSONL as structured content, Markdown as a rendered
document, and plain files as text. Supported files may also be projected into a
table by an explicit request. Delimited files expose atomic row and header
changes while keeping every column text. A Parquet file and each sheet of a
workbook are datasets: they state their own columns, so they are read as rows
and described like a relation, and a workbook is walked into rather than opened.
A zip is walked into the same way. Every node describes itself — its size, its
times, what it can be opened as and what its format states — and the tree is
searched by name from any folder. Five actions: create a folder, upload,
download, rename and delete. Download returns one file unchanged or archives a
directory or selection. Rows are looked up by equality and by nothing else, and
never sorted, because a file has no index. No connection string.

**Redis** — every database on the server as a grouping, and inside the one
that is open, a key space shown as a tree of the colons its names already
carry: the top lists the first segment of every key, and opening one shows the
next. The database in the connection says where the catalog opens, not where
it stays. A key says its type, its size and how long it has left, and a click
opens it in a tab as rows — a hash as fields and values, a list as positions
and values, a sorted set as members and scores, a string as one value. Nine
actions: a key of each of the six types Redis has, written where the catalog
is standing and with an optional expiry, then delete, set an expiry and take
one off. An address is composed and parsed the way PostgreSQL's is. No sorting
and no filtering, because Redis has no index over values, and no query
console, because Redis has commands rather than statements: they are typed into
`redis-cli` in a terminal, run in a container (D286). Everything scans;
nothing runs `KEYS`. A System section leads the catalog with read-only Server
and Settings reports: a fixed selection from `INFO` and a safe allowlist of
`CONFIG GET` values (D265).

## The other source types

- **MySQL** and MariaDB — [mysql.md](mysql.md)
- **SQLite** — [sqlite.md](sqlite.md)
- **DuckDB** — [duckdb.md](duckdb.md)
- **ClickHouse** — [clickhouse.md](clickhouse.md)
- **MongoDB** — [mongodb.md](mongodb.md)
- **Cassandra** and ScyllaDB — [cassandra.md](cassandra.md)
- **BigQuery** — [bigquery.md](bigquery.md)
- **Spanner** — [spanner.md](spanner.md)
- **DynamoDB** — [dynamodb.md](dynamodb.md)
- **Cloud Logging** — [cloud-logging.md](cloud-logging.md); **Cloud Monitoring** — [cloud-monitoring.md](cloud-monitoring.md)
- **CloudWatch** Logs and Metrics, CloudTrail — [cloudwatch.md](cloudwatch.md)
- **ZooKeeper** — [zookeeper.md](zookeeper.md)
- **Kafka** — [kafka.md](kafka.md)
- **RabbitMQ** — [rabbitmq.md](rabbitmq.md)
- **Binance**, **Bybit**, **OKX**, **Coinbase Exchange** — what they share is
  [market.md](market.md), each its own: [binance.md](binance.md),
  [bybit.md](bybit.md), [okx.md](okx.md), [coinbase.md](coinbase.md)
- **Email** — [mail.md](mail.md)
- **SSH** — [ssh.md](ssh.md)
- File sources over the explorer ([explorer.md](explorer.md)): **S3** —
  [s3.md](s3.md), **Google Cloud Storage** — [gcs.md](gcs.md), **FTP** —
  [ftp.md](ftp.md)
- **Docker** — [docker.md](docker.md)
- **Kubernetes** — [kubernetes.md](kubernetes.md)
- TimescaleDB inside a PostgreSQL connection — [timescale.md](timescale.md)

## Where the code is

```
backend/app/adapters/
├── protocol.py         every capability protocol, AdapterError, NodeNotFound
├── registry.py         type registry, AdapterContext, Category, Capability,
│                       capabilities_of
├── routes.py           GET /adapter-types
├── options.py          the one seam over an options schema, model or union:
│                       json_schema / validate / variants / secret_field_names
├── layout.py           where a field goes in the window that edits it
├── tls.py              the TLS block every server source inherits, its
│                       context, its private files, its PEMs for a program
│                       (D446–D448); authorities/amazon-rds.pem beside it
├── catalog.py          CatalogNode: a union discriminated by kind; NodeKind
├── cells.py            the canonical text of one value, shared by every source
├── fetch.py            FetchRequest, FetchResult, closed set of predicates
├── export.py           ExportRequest and bounded ExportBatch
├── update.py           row handles, edits and their refusals
├── references.py       following a foreign key, and its two answers
├── relation.py         relation, column, constraint and index models
├── relation_changes.py creating and dropping a relation
├── column_changes.py   add, drop, rename, default, nullability, type
├── indexes.py          index create and drop
├── constraints.py      unique and foreign key
├── content.py          ordered node representations and bounded content results
├── views.py            a document's view: its blocks and values (D419–D421)
├── summary.py          what a node is: its facts, and what its format states
├── search.py           finding a node by name: the request, a match, the answer
├── jsontext.py         the JSON and JSONL content shapes
├── dataset.py          what only a file format knows about the dataset in it
├── delimited.py        the delimiter rule, shared by the file source and D45
├── actions.py          Action, ActionSet, SupportsActions, ActionType,
│                       DeclaresActions, transports, refusals
├── resources.py        ResourceStore: what outlives a request; Pooling
├── credentials.py      a signing key handed to a driver, a pinned server key
├── cache.py            bounded read cache, coalescing, connector invalidation
├── words.py            vocabulary titles worded in the language of the request
├── compose.py          a statement from fixed text and quoted names, for
│                       drivers without psycopg's sql module
├── postgres/           session.py and pool.py (reaching the server), catalog.py,
│                       fetch.py, export.py, update.py, references.py,
│                       relation.py + columns.py + constraints.py + indexes.py
│                       (describing), relation_changes.py, column_type(s).py,
│                       index_methods.py, counting.py (the bounded count),
│                       row_handle.py, content.py, system_reports.py,
│                       actions.py, roles.py, backup.py, samples.py +
│                       sample_data/ (the demonstration schema),
│                       options.py (a union by auth_method),
│                       adapter.py (facade)
├── database_ids.py     a database and a relation as one node id (D229)
├── made_here.py        a database file made in its owner's storage (D263, D404)
├── row_handles.py      a handle of values and a digest of the row (D234, D272)
├── redis/              session.py (reaching the server, and reducing its
│                       errors), keyspace.py (the databases, the tree, and
│                       what a key is), fetch.py (a key read as rows),
│                       update.py (one element of one written back),
│                       row_handle.py (which element, and what it held),
│                       actions.py (six ways to write one, three after),
│                       url.py (the address, both ways), samples.py (the
│                       demonstration key space), options.py (a union by
│                       auth_method), reports.py (System), adapter.py (facade)
├── explorer/, file/   a tree of files wherever it is kept — see explorer.md
└── <type>/            every other type — see its own file
```
