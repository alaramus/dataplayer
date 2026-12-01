# Data sources

What each source type does, where its code sits, and which
file holds which decision.

| File | Open it to |
| --- | --- |
| [contract.md](contract.md) | add or change a source type, a capability, a node kind or the rule about untrusted input |
| [adding-a-source.md](adding-a-source.md) | build a new source type: which adapter to copy, the six slices, every shared place it touches, and the checks |
| [catalog.md](catalog.md) | change what a catalog shows of a node, how it is searched, or a key space |
| [connecting.md](connecting.md) | change how a connection is described, composed or parsed, or anything pooled or cached between requests |
| [cloud-auth.md](cloud-auth.md) | change how a server source encrypts its connection, which certificate it trusts or offers, or where its key files live; keep a cloud account or issue a password from one |
| [timescale.md](timescale.md) | implement the designed Timescale feature package, runtime discovery and extension-aware operation restrictions |
| [operations.md](operations.md) | add a source action too long for one request, or change how its targets are planned and recorded |
| [relations.md](relations.md) | read a relation or change the rows in it |
| [transfer.md](transfer.md) | copy rows between sources, load a file into a relation, or export every row |
| [declared.md](declared.md) | draw a reference between two columns no source calls related |
| [ddl.md](ddl.md) | change a column, an index, a constraint, or rename a node |
| [content.md](content.md) | open a node as something other than a page of rows |
| [views.md](views.md) | open a node as a view of its document: the blocks a source builds, the panel that draws them, the way to the JSON and back, a value hidden until asked for |
| [actions.md](actions.md) | add an action or change what a form applies to |
| [downloads.md](downloads.md) | add a download, change what one asks first, or add a report |
| [mysql.md](mysql.md) | change how a MySQL or MariaDB server is reached, what its catalog shows, how its values and pages are read, or its reports and search |
| [sqlite.md](sqlite.md) | change how a SQLite file is opened and guarded, what its catalog shows, what is read from a table's text, how its values and pages are read, or how its tables are copied and the file backed up |
| [duckdb.md](duckdb.md) | change how a DuckDB file is opened, how the engine is locked to the owner's storage, what its catalog shows, how its values and pages are read, its rows and structure changed and its tables designed, its reports, search, export and catalog actions, copying its tables, backing it up, its lab, a DuckDB file in a file source or one made here, or its console |
| [bigquery.md](bigquery.md) | change how BigQuery is signed in to and reached over REST, what its catalog shows of projects, datasets and tables, how its values and pages are read, what a page's or a run's query costs and how the person is asked, its console, what is changed from its catalog and designer, its reports, search, downloads and metrics, or rows loaded in |
| [spanner.md](spanner.md) | change how Spanner is signed in to and reached over REST, how its sessions are kept, what its catalog shows of instances, databases, schemas and tables in either dialect, how its values and pages are read, its console, rows, structure, reports, search, catalog actions, copying tables, metrics or its lab |
| [clickhouse.md](clickhouse.md) | change how a ClickHouse server is reached over HTTP, what its catalog shows, how its values and pages are read and changed, how its structure is changed and a table designed, its reports, search and catalog actions, or its console |
| [docker.md](docker.md) | change how a Docker daemon is reached through an SSH connection, the Engine API client shared with services, what its catalog shows of containers, images, volumes and networks, what a node opens as, how a refusal is said, its metrics and search, how a database's container becomes a connection, a daemon on TCP with TLS, or the overview of a container, image, volume or network |
| [kubernetes.md](kubernetes.md) | change how a Kubernetes cluster is reached and signed in to, what a kubeconfig may hold, what its catalog shows from discovery and the cluster's own tables, what an object opens as, how a Secret is kept back, or how a refusal is said |
| [zookeeper.md](zookeeper.md) | change how a ZooKeeper server is reached, what its catalog shows of the znode tree, or how a znode's data, stat, ACL and children are read and its data written |
| [market.md](market.md) | change what every exchange shares — catalog, feed columns, the rate limit's ceiling, reports, metrics, search, the live socket — or add an exchange |
| [binance.md](binance.md) | change how Binance is reached and kept under its rate limit, what its catalog shows of markets, quote assets, symbols and feeds, or how tickers, symbols, candles, trades and the order book are read as rows, read on by a link, reported, measured and searched |
| [bybit.md](bybit.md) | change how Bybit is reached and its requests counted, what its catalog shows of spot, linear and inverse, how its feeds are read as rows, read on by a link and watched live, or its reports, metrics and search |
| [coinbase.md](coinbase.md) | change how Coinbase Exchange is reached and its requests counted, what its catalog shows of its spot products, how its feeds are read as rows, read on by a link and watched live, or its reports, metrics and search |
| [okx.md](okx.md) | change how OKX is reached and each path's limit counted, what its catalog shows of spot, linear and inverse contracts, how its feeds are read as rows, or its reports, metrics and search |
| [kafka.md](kafka.md) | change how a Kafka cluster is reached, what its catalog shows of topics and consumer groups, or how a topic's messages and a group's positions are read, messages sent, topics and groups changed, its reports, metrics, search and export, its service and lab, or its console |
| [dynamodb.md](dynamodb.md) | change how DynamoDB is signed in to or reached locally, how a table's columns are found from its items, how values cross as text, when a page is a Query or a Scan and what it cost, how items are changed by their key, its tables and indexes, PartiQL console, reports, search, export, metrics or lab |
| [mongodb.md](mongodb.md) | change how a MongoDB server is reached, what its catalog shows, how a collection becomes columns, or how its documents are read and changed, its fields and indexes, its reports, search or catalog actions, or how its collections are copied, backed up and measured |
| [mail.md](mail.md) | change how a mailbox is reached over IMAP and SMTP, what its Mail tab shows, how a letter is read, written, answered, forwarded and deleted, who may open it, or where an attachment is kept |
| [ssh.md](ssh.md) | change how an SSH connection signs in, what server key it trusts, what its System reports show, or where SSH keys and passphrases are kept |

## The source types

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

**SSH** — a server's folders over SFTP, from the folder the connection names or
the user's home: text files read a page at a time and Markdown as a document,
and five actions — a new folder, upload, download of one file, rename and
delete. Nothing runs a command on the server. It signs in with a password or
one of its owner's SSH keys, and only to the server whose key a person
confirmed when the connection was made (D145, D146).

The System section leads the catalog with a Connection report of saved options
and negotiated protocol details, plus a Filesystem report when the server's
SFTP implementation provides capacity statistics. These reports make no
remote shell calls (D266).

**MySQL** — MySQL and MariaDB through one type that reads which server it is
(D228): databases as schemas, their tables and views with the server's row
estimates (D229), a relation's columns, keys, checks and indexes, its summary
and the server's own DDL, and rows paged, sorted and filtered on the server
with every value as exact text (D230, D231). An SQL console read by sqlglot's
MySQL dialect, where a structure change runs alone and is never rehearsed,
because MySQL commits it at once (D232, D233). Rows are edited, inserted and
deleted in the grid against a digest of what was shown, and keys are followed
both ways (D234). Columns, indexes and constraints are changed in the
definition the server printed (D235). A designed table is planned as one
`CREATE TABLE`, and a table made from rows is dropped if its rows are refused
(D236). Eight reports about the server sit in a System section, and the
processes can be cancelled or terminated; the catalog is searched by name and
by column, and every matching row is exported (D237). Databases are created
and dropped, relations renamed, moved and dropped, and a CSV file loaded,
with previews read from `information_schema` (D238). Tables are copied with
their structure between MySQL and MariaDB connections (D239), a database is
backed up by its own family's dump program (D240), and the server's counters
feed dashboards (D241). A row of a table with no key is named by its values
(D242), and an account is made from the Users report (D243).

**SQLite** — a database file of the owner's storage, opened per call by the
standard library with everything that reaches past the file refused (D247):
one schema, `main`, with its tables, views and virtual tables and the
estimates `ANALYZE` left (D248), a relation's columns, keys, checks and
indexes from the pragmas and the table's own text (D249), its summary and the
file's own DDL, and rows paged, sorted and filtered with every value shown by
its storage class (D250), in the order of the primary key or the rowid
(D251). An SQL console whose statements are classed by SQLite's first keyword
(D252), and which, since SQLite's structure changes are transactional, runs,
holds and rehearses them as PostgreSQL's does, with foreign keys enforced
(D253). Rows are edited, inserted and deleted in the grid, named by their
primary key or rowid and checked against a digest of what was shown, and keys
are followed both ways (D254). Columns, indexes and constraints are changed
by SQLite's ALTER TABLE or by rebuilding the table from its own text, edited
(D255). A designed table is planned as statements run in one transaction, its
identity the rowid (D256). The file's pragmas are reports in a System section,
the catalog is searched by name and column, and every matching row is
exported (D257). Relations are renamed and dropped — a drop rehearsed first —
and a CSV file loaded (D258).

**DuckDB** — a database file of the owner's storage, opened per call and
closed so that no other program is locked out (D387), on an engine locked to
the owner's home: files named `~/…`, no network, no extension installed or
loaded, no spill to disk (D388). Its schemas, tables and views come from
DuckDB's catalog functions (D389); every value crosses as text DuckDB writes,
nested ones as JSON (D390), in the order of the primary key or a rowid that
only breaks ties (D391). An SQL console reads statements with DuckDB's own
parser and refuses what reaches past the file by family (D392), runs and holds
transactions as PostgreSQL's console does, without savepoints (D393), and
answers in DuckDB's text and DuckDB's words (D394). Rows are edited, inserted
and deleted in the grid, named by their primary key alone and checked against
a digest of what was shown, and keys are followed both ways (D395). Structure
is changed by DuckDB's ALTER TABLE in place, counted first and every view bound
after; a foreign key, a check or a dropped constraint is refused (D396). The
designer's identity is a sequence and a generated column is virtual (D397).
Reports read DuckDB's catalog functions, search reads the catalog whole, and
every row is exported (D398); a drop is rehearsed with every view bound, and a
table with a foreign key of its own is not renamed (D399). Tables are copied
from the catalog's description with their rows as DuckDB's text (D400), the
file is backed up as itself after a checkpoint (D401), the lab is a file
(D402), a `.duckdb` in a file source lists its tables and connects (D403), and
one is made here as SQLite's is (D404).

**Docker** — a daemon on another machine, its socket forwarded through one
of the owner's SSH connections and spoken to as the Engine API, at the lower
of its version and 1.47, never below 1.41 (D405), with the client the managed
services use (D406). System reports, then containers by Compose project,
images, volumes and networks, each state one word and the counts the daemon
leaves out counted from the containers, every level a table narrowed in
memory (D407). A node opens as its inspect JSON; a container holds its logs
and processes, an image its history, a volume and a network their containers
(D408). A 403 from a proxy is said apart from the socket refusing (D409).
Containers and Compose projects are started, stopped, restarted, paused,
resumed and killed, already-so judged from what was read (D410); containers,
images, volumes and networks are removed after saying what goes, groups
pruned, volumes and networks made (D411); pull and commit are jobs (D412).
A terminal inside a container is an action whose form opens it (D413), and
open logs and levels are told when the daemon changes them (D414).

**BigQuery** — Google's warehouse over its REST API with httpx, signed in
with a Google Cloud account's token or, for tests, reaching the emulator
(D480): projects as folders, datasets as groupings, tables, views and
snapshots described from `tables.get` with a generated DDL (D481). A page
without a filter or an order is `tabledata.list`, free; anything else is a
parameterised query (D482), values crossing as Google's text and nested
ones as JSON (D483). A query's cost is estimated first: refused above the
connection's ceiling, which Google enforces too, and asked about above a
threshold (D484). A GoogleSQL console runs each statement as a job with an
id, a label and the ceiling, several changes as one script in a transaction,
structure alone, Stop as `jobs.cancel` and Explain as the dry run (D485).
Datasets, tables, views and columns are changed from the catalog, each
statement rehearsed by a free dry run; the designer makes a partitioned and
clustered table; routines and models are read as their DDL (D486). A
System section reads jobs, datasets and locations from free APIs, a search
walks the free lists, a download is free pages or the guarded query, metrics
are the last hour's jobs (D487); rows come in by load jobs (D488). The
emulator is the test stand (D489).

**ClickHouse** — a server reached over its HTTP interface with the
application's own client, every value one of the server's parameters and every
read `readonly=2` (D267): databases as schemas, their tables, views and
materialized views with the counts MergeTree keeps, a relation's columns, keys,
skipping indexes and checks, its summary and the server's own DDL, and rows
paged, sorted and filtered on the server with every number as the server wrote
it and every moment in UTC (D268). No key is unique, so a page is ordered by
the sorting key and then the whole row (D269). An SQL console read by sqlglot's
ClickHouse dialect with the server's own `{name:Type}` parameters (D270), in
Read and Auto-commit only, where a change runs alone because ClickHouse keeps it
at once (D271). Rows are edited, inserted and deleted in the grid, a row named by its
whole row and rows alike changed together (D272). Columns and skipping indexes of
MergeTree tables are changed, a conversion counted before the mutation that
would break the table (D273). A designed table is one CREATE TABLE of a MergeTree, its primary key
the sorting key (D274). Eight reports about the server sit in a System section, a query can
be cancelled and a stuck mutation stopped; the catalog is searched by name and
by column, and every matching row is exported (D275). Databases are created and dropped,
relations renamed, moved and dropped with previews from the system tables, and
a CSV file loaded (D276).

**Kafka** — a cluster reached through confluent-kafka, a client per operation
in the thread pool, with SASL PLAIN or SCRAM and TLS and no SSH tunnel (D304).
Topics, consumer groups and Kafka's own topics are three levels; a topic says
its partitions and the offsets they span, a group its state and members and
opens as its position and lag per partition (D305). A topic's messages are
rows newest first across partitions, JSON values laid out as `value.<field>`
columns, read by assigned partitions so no group is joined or moved; where
reading starts and stops is asked of Kafka, every other filter applied to what
was read under ceilings (D306). Kafka's own tools in a terminal, each that
takes the cluster's address and settings wrapped to add this connection's
(D307). A message is the topic's new row, a block read whole before it is
sent, so pasting and pipelines write into topics (D308); topics are made,
deleted, re-set and grown, their old messages deleted, and a group's
positions moved or the group deleted, each after a preview (D309). A Cluster
section of four reports, lag and growth as metrics, names searched and kept,
and a topic exported to its page's depth (D310). A broker started here
announces its service-network address and comes with a lab of four topics and
a lagging group (D311).

**Binance** — public market data over REST for spot and USDⓈ-M futures, one
httpx client a connection kept with each market's weight this minute, the
symbol list and the last tickers; a request that would pass 80% of the rate
limit is not sent, and symbols are checked by membership in the list (D316).
Markets, quote assets fullest first, symbols, and a feed node per candle
interval, trades and the order book (D317). Tickers and Symbols read whole and
sorted and filtered here; candles and trades read a request at a time, bounded
by time or id, to a depth of ten thousand; the order book to a chosen level,
all as decimals and moments in UTC, nothing editable (D318). A symbol's
trades and closed candles read on by a pipeline's link, the bookmark kept by
DataPlayer (D319). An Exchange section of four reports, the connection's own
weight, latency and reach as metrics, and symbols found by name or asset from
the kept list (D320).

**Bybit** — public market data over v5 REST for spot, linear and inverse, on
the layer every exchange shares (D425): its requests counted here against one
budget for the address, refusals by `retCode` reduced to kinds (D426); the
shared catalog, volumes of one meaning with inverse's swapped, tickers,
symbols, candles, the newest trades and the book as rows (D427); trades and
candles read on (D428); the market watched live (D429); the Exchange section,
metrics and search from the kept lists (D430); a key reading the unified
account, signed the shared way (D431).

**Coinbase Exchange** — public market data over REST for its spot products
on the shared layer (D425): one budget for the address, waited for (D438);
tickers in one request, candles, every trade by id and the book as rows
(D439); read on with nothing lost (D440); watched live with the open candle
kept from trades (D441); the Exchange section, metrics and search (D442).

**OKX** — public market data over v5 REST for spot, linear and inverse
contracts on the shared layer (D425): each path's limit counted here and
waited for (D432); contracts by what they count in, a contract's volume and
size said as what it is worth, candles, trades by id and the book as rows
(D433); the Exchange section, metrics per path and search (D436).

**MongoDB** — one server through pymongo's asynchronous client, spoken to
directly (D283): databases as schemas, their collections as tables named as
collections and their views, a collection's definition as JSON, and its
documents as rows whose columns are the fields its validator declares and its
documents at both ends hold, every value as text and nested ones as relaxed
Extended JSON (D284), paged, sorted and filtered by a query document built
from the closed predicates (D285). `mongosh` in a terminal, run in a container
(D286). Documents are edited, added and deleted in the grid, each named by its
`_id` and a digest of the whole of it, and read whole as JSON lines (D287). A field is added, dropped, renamed and
converted in every document, and indexes of MongoDB's own kinds made and
dropped (D288). Four reports as pipelines in a Server section, an operation
stopped, names searched, every document exported (D289); databases and
collections made, renamed, moved and dropped, a CSV loaded (D290). Collections copied into another MongoDB with options,
documents and indexes (D291), the database backed up by mongodump (D292),
measured from serverStatus (D293), and a server started here with a lab
(D294).

**DynamoDB** — a region's tables through the shared AWS API, signed in with
an AWS account, or DynamoDB Local at its address with no account (D511): the
tables, a table's definition as DescribeTable's JSON, and its items as rows
whose columns are the key, the index keys and the attributes a sample of
items holds, every typed value as text (D512), read by Query when a filter
fixes a partition key and by Scan otherwise, every name and value a
placeholder, pages walked by LastEvaluatedKey and each page's read capacity
said (D513). Items changed, added and deleted by their key, only while they
are the item read (D514); tables, global indexes and TTL by actions
previewed as their requests (D515); a PartiQL console (D516) a table opens
in (D520), the AWS CLI as a terminal (D521), tables copied (D522), a file loaded and tables as code (D523), capacity (D524); four reports in
a Region section, names searched, every item of a read exported (D517); each
table measured, and DynamoDB Local started here with a lab (D518).

**ZooKeeper** — one server through kazoo, a session per operation in the
thread pool, under an optional root path (D297): the znode tree expanded in
place, a znode opened for its data as JSON or text with its stat and ACL beside
it and walked into for its children, its data edited against the version read,
its children as rows in name order (D298). zkCli in a terminal, opened
anonymous with a note on `addauth` for a digest connection (D299). Znodes made
at the top or inside one, deleted alone or with their subtree after a preview,
and their ACLs changed as zkCli's text (D300). A Server section of reports
from the four-letter words, metrics from `mntr`, znodes found by walking the
tree, and a level's children exported whole (D301). A server started here with a lab,
and no copy or backup, which ZooKeeper's clients do not offer (D302).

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
├── mysql/              session.py and pool.py (reaching the server, the
│                       profile), sql.py (composing a statement), ids.py,
│                       inspection.py (information_schema, once), catalog.py,
│                       relation.py, fetch.py, types.py (values as text),
│                       content.py (SHOW CREATE), summary.py, statements.py
│                       (classing SQL), query.py (runs, transactions, KILL
│                       QUERY), explain.py, metadata.py, rows.py (handles,
│                       values written back), update.py, references.py,
│                       definitions.py + columns.py + keys.py (structure),
│                       vocabulary.py (types, index kinds), design.py
│                       (the designer), relation_changes.py, actions.py,
│                       reports.py + row_commands.py (System), search.py,
│                       export.py, table_copy.py, backup.py, metrics.py,
│                       users.py (New user), samples.py + sample_data/
│                       (the lab a started server opens on),
│                       adapter.py
├── sqlite/             session.py (opening the file, guarded, in a thread),
│                       definition.py (reading a CREATE TABLE), inspection.py
│                       (pragmas and text, once), catalog.py, ids.py, sql.py,
│                       relation.py, fetch.py, types.py (values by class),
│                       content.py, summary.py, features.py, options.py,
│                       statements.py (classing SQL), query.py (runs,
│                       transactions, rehearsals), explain.py, metadata.py,
│                       rows.py (handles, values written back), update.py,
│                       references.py, restructure.py (the rebuild),
│                       columns.py + keys.py (structure), vocabulary.py,
│                       design.py (the designer), relation_changes.py,
│                       actions.py, reports.py (System), search.py,
│                       export.py, table_copy.py, backup.py, samples.py +
│                       sample_data/ (the lab, a file),
│                       adapter.py
├── duckdb/             session.py (opening and sealing the file, in a
│                       thread), inspection.py (catalog functions), catalog.py,
│                       relation.py, fetch.py, types.py (values as DuckDB's
│                       text), sql.py, content.py, summary.py, features.py,
│                       options.py, statements.py (DuckDB's parser),
│                       query.py (runs, transactions, rehearsals),
│                       explain.py, metadata.py, rows.py (handles),
│                       update.py, references.py, structure.py (a change
│                       in a transaction, views bound after), columns.py +
│                       keys.py (structure), vocabulary.py, design.py (the
│                       designer), relation_changes.py, actions.py,
│                       reports.py (System), search.py, export.py,
│                       table_copy.py, backup.py, samples.py + sample_data/
│                       (the lab), file_tables.py (a file seen from a file
│                       source), made_here.py, adapter.py
├── docker_api/         client.py (the Engine API over a transport it is
│                       handed), frames.py, hijack.py: shared with services
├── docker/             session.py (the forwarded socket, the version),
│                       inventory.py (lists read whole, states, counts),
│                       catalog.py (ids and nodes), tables.py (levels and
│                       views as rows), reports.py (System), options.py,
│                       actions.py (lifecycle, removal, prune, new),
│                       jobs.py (pull, commit), terminal.py (exec as a
│                       terminal), watch.py (live logs, events),
│                       metrics.py (stats), search.py, connect.py (a
│                       container as a connection), card.py and
│                       cards.py (views, D422), adapter.py
├── kubernetes/         options.py (the ways in), endpoint.py (a kubeconfig
│                       read as data), session.py (httpx, the version,
│                       refusals), discovery.py (kinds and sections),
│                       catalog.py (ids and nodes), tables.py (the server's
│                       tables, events, logs), reports.py (Cluster),
│                       card.py (views, YAML, a Secret kept back), adapter.py
├── bigquery/           options.py (account or emulator, the cost settings),
│                       session.py (REST, the token, refusals, jobs),
│                       ids.py, catalog.py, relation.py (tables.get: model,
│                       summary, DDL), types.py (values), cost.py (the
│                       guard), fetch.py, statements.py (classing SQL),
│                       query.py (pricing, jobs, scripts), explain.py,
│                       definitions.py (routines' and models' DDL),
│                       names.py, vocabulary.py, columns.py, actions.py,
│                       design.py (the designer), locations.py,
│                       representations.py, reports.py, search.py,
│                       metrics.py, loads.py (load jobs), adapter.py
├── spanner/            options.py (account or emulator), session.py (REST,
│                       the token, kept sessions, refusals, transactions),
│                       sql.py (the dialect, names, parameters), ids.py,
│                       types.py (types and values), inspection.py
│                       (INFORMATION_SCHEMA), catalog.py, relation.py (model,
│                       summary, DDL), fetch.py, representations.py,
│                       statements.py, query.py, explain.py (console),
│                       edits.py, references.py, columns.py, design.py,
│                       vocabulary.py, new_tables.py (a table from rows),
│                       reports.py, search.py, actions.py, table_copy.py,
│                       metrics.py, samples.py (the lab), adapter.py
├── clickhouse/         session.py (the HTTP interface, its errors, addresses)
│                       and pool.py (a kept client), sql.py (names and
│                       parameters), inspection.py (system.tables, once),
│                       catalog.py, relation.py, fetch.py, types.py (types
│                       read from their text, values as written), content.py
│                       (SHOW CREATE), summary.py, features.py, statements.py
│                       (classing SQL), query.py (runs, KILL QUERY),
│                       explain.py, metadata.py, rows.py (a row by its
│                       values, written back), update.py, columns.py +
│                       indexes.py (structure), vocabulary.py, design.py
│                       (the designer), relation_changes.py, actions.py,
│                       reports.py + row_commands.py (System), search.py,
│                       export.py, adapter.py
├── dynamodb/           session.py (the shared AWS API, an account or
│                       DynamoDB Local), tables.py (DescribeTable, TTL, a
│                       sample), values.py (typed values as text),
│                       expressions.py (placeholders only), fetch.py (Query
│                       or Scan, the cost), rows.py + update.py (an item by
│                       its key and digest), query.py (PartiQL), console.py
│                       (the AWS CLI), table_copy.py, writes.py,
│                       files.py (CSV, model as code), actions.py,
│                       reports.py (Region), search.py (+ export),
│                       metrics.py, samples.py (the lab), catalog.py,
│                       relation.py, content.py, adapter.py
├── mongodb/            session.py (pymongo's client, its errors, addresses),
│                       values.py (BSON as text, fields from documents),
│                       inspection.py (a collection, its sample), catalog.py,
│                       relation.py, fetch.py, content.py (the definition),
│                       documents.py (documents whole), rows.py (a document
│                       by its id and digest, values written), update.py,
│                       structure.py + vocabulary.py (fields and indexes),
│                       reports.py + report_pages.py + row_commands.py
│                       (Server), search.py, export.py, actions.py,
│                       table_copy.py, backup.py, metrics.py, samples.py,
│                       console.py (mongosh), summary.py, adapter.py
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
│                       auth_method), reports.py (System), adapter.py (facade),
├── explorer/           a tree of files wherever it is kept (explorer.md):
│                       storage.py (the contract a source brings),
│                       explorer.py (facade), catalog.py, formats.py,
│                       members.py (a node inside a file), readers.py,
│                       records.py, fetch.py, update.py, content.py,
│                       binary.py, media.py, parquet.py, workbook.py,
│                       archive.py, packing.py, download.py, relation.py,
│                       new_relation.py, query.py, summary.py, search.py,
│                       actions.py
├── file/               storage.py (the local disk: root and containment),
│                       options.py, adapter.py (the explorer over it)
└── ssh/                see ssh.md; reports.py (System, over SSH and SFTP only)
```
