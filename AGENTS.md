# AGENTS.md

Entry point for coding agents and humans. Keep this file limited to facts needed
before the task is known; details belong in the linked documentation.

- [ENGINEERING.md](ENGINEERING.md) — normative whenever code is touched.
- [docs/architecture/](docs/architecture/) — contracts, decisions and known
  deviations.
- [docs/decisions/README.md](docs/decisions/README.md) — design
  history and specification index.

Claude Code reads this file itself and loads ENGINEERING.md through the import
below; other agents open it from the link above.

@ENGINEERING.md

## Project

DataPlayer connects heterogeneous data sources and lets users explore and work
with them through one interface: a FastAPI backend in `backend/` and a Vue 3 +
Quasar frontend in `frontend/`, run together with Docker Compose. It began
from the FastAPI full-stack template, which is not a constraint.

Everything needed to work on it is in this repository. Specs in
`docs/decisions/` sometimes mention "the old application": a private
predecessor that is not published. Do not look for it.

Everything is in English: code, comments, UI strings, tests, commits and
documentation.

## Read before changing

| Area | Read first |
| --- | --- |
| A source type, a capability, a node kind, untrusted input, the user's guide | [sources/contract.md](docs/architecture/sources/contract.md) |
| Building a new source type: the slices, every place outside its package, the traps | [sources/adding-a-source.md](docs/architecture/sources/adding-a-source.md) |
| What a catalog shows of a node, searching it, a key space, what an action made marked where it landed | [sources/catalog.md](docs/architecture/sources/catalog.md) |
| Query documents, SQL execution, results, history, transactions | [querying.md](docs/architecture/querying.md) |
| SQL over files, the DuckDB sandbox behind it | [sources/file-sql.md](docs/architecture/sources/file-sql.md) |
| MySQL and MariaDB, their catalog, values, pages, row and structure edits, console, reports, search, catalog actions, copying tables, backups, metrics | [sources/mysql.md](docs/architecture/sources/mysql.md) |
| SQLite, the file it opens and how, its catalog, what is read from a table's text, values, pages, row edits, structure changes, the table designer, reports, search, catalog actions and console | [sources/sqlite.md](docs/architecture/sources/sqlite.md) |
| DuckDB, the file it opens and how, the engine locked to the owner's storage, its catalog, values and pages, row edits, structure changes, the table designer, reports, search, export, catalog actions, copying tables, backups, its lab, a file in a file source, one made here, its console | [sources/duckdb.md](docs/architecture/sources/duckdb.md) |
| BigQuery, its REST API and the Google Cloud account it signs in with, projects as folders and datasets as groupings, tables, views and snapshots, values, free pages by `tabledata.list`, a page's or a run's cost said before a query runs, the console's jobs and scripts, Stop, Explain, datasets, tables and columns changed from the catalog and rehearsed by a dry run, the table designer, routines and models read as DDL, the Jobs, Datasets and Locations reports, search, downloads, metrics, rows loaded in by load jobs, paid queries for convenience where a connection allows them, rows of a keyed table edited in the grid, the emulator as test stand | [sources/bigquery.md](docs/architecture/sources/bigquery.md) |
| Spanner, its REST API and the Google Cloud account it signs in with, sessions kept between requests, instances, databases in GoogleSQL or PostgreSQL, schemas and interleaved tables, values, pages in key order, rows edited by key, references, the console in both dialects, columns, indexes and the table designer, reports, search, catalog actions, copying tables, metrics, the emulator as test stand and lab, an instance's backups made, restored, copied and scheduled | [sources/spanner.md](docs/architecture/sources/spanner.md) |
| Cloud Logging, a project's log entries as rows, Logging's filter language built from the grid's filters, pages by tokens, the audit log of who did what | [sources/cloud-logging.md](docs/architecture/sources/cloud-logging.md) |
| Cloud Monitoring, Google's measures of a project for dashboards, GKE, Cloud SQL, BigQuery and buckets, the readings a poll takes, its layouts, the REST session shared with Cloud Logging | [sources/cloud-monitoring.md](docs/architecture/sources/cloud-monitoring.md) |
| ClickHouse, its HTTP interface, its catalog, values, pages, row edits, structure changes, the table designer, reports, search, export, catalog actions and console | [sources/clickhouse.md](docs/architecture/sources/clickhouse.md) |
| ZooKeeper, the server it reaches, its znode tree, a znode's data, stat, ACL and children, making and deleting znodes, reports, metrics, search, export, its service and lab, zkCli | [sources/zookeeper.md](docs/architecture/sources/zookeeper.md) |
| Kafka, the cluster it reaches, its topics and consumer groups, a topic's messages as rows, a group's positions and lag, sending messages, making and changing topics, moving a group's positions or deleting a group, reports, metrics, search, export, its service and lab, Kafka's tools in a terminal | [sources/kafka.md](docs/architecture/sources/kafka.md) |
| RabbitMQ, the broker it reaches through the management API and AMQP, its virtual hosts, queues, streams and exchanges, a queue's and an exchange's bindings, a stream's messages as rows, sending messages, making and deleting queues, streams and exchanges, binding, purging, Peek, reports, metrics, search, its service and lab, its management page, a stream, queue or exchange read on by a link and messages taking rows, its SSH tunnel, rabbitmqadmin in a terminal | [sources/rabbitmq.md](docs/architecture/sources/rabbitmq.md) |
| Cassandra and ScyllaDB, the node it reaches and how, its keyspaces, tables and materialized views, what a column of the key is, values, pages without an offset, filters with ALLOW FILTERING, editing rows by their key, columns and indexes, the table designer, catalog actions, reports, search, export, copying tables, metrics, its services and lab, CQL in the console, cqlsh in a terminal | [sources/cassandra.md](docs/architecture/sources/cassandra.md) |
| What every exchange source shares: the catalog of markets and symbols, the columns of a feed, the rate limit's ceiling, the Exchange reports, metrics, search, the live view's socket; adding an exchange | [sources/market.md](docs/architecture/sources/market.md) |
| Binance, the endpoint it reaches, its rate limit, its markets and COIN-M's contracts, an API key and the account it reads, quote assets and symbols, tickers, trading rules, candles, trades and the order book as rows, trades and candles read on by a link and their bookmarks, a symbol's market watched live, its reports, metrics and search | [sources/binance.md](docs/architecture/sources/binance.md) |
| Bybit, the endpoint it reaches, the requests it counts against one budget for the address, spot, linear and inverse, volumes of one meaning, its newest trades, candles and the order book as rows, trades and candles read on by a link, a symbol's market watched live from its streams, its reports, metrics and search, a key and the unified account it reads | [sources/bybit.md](docs/architecture/sources/bybit.md) |
| OKX, the endpoint it reaches, the limit of each path counted here and waited for, spot, linear and inverse contracts, volumes of one meaning, candles, trades by id and the order book as rows, trades and candles read on by a link with lost trades counted, a symbol's market watched live on two sockets, its reports, metrics and search, a key with its passphrase and the account it reads | [sources/okx.md](docs/architecture/sources/okx.md) |
| Coinbase Exchange, the endpoint it reaches, one budget for the address waited for, its spot products, tickers in one request, candles, every trade by id and the order book as rows, trades and candles read on with nothing lost, a product watched live with its open candle kept from trades, its reports, metrics and search, a Developer Platform key signing a token per request and the account it reads | [sources/coinbase.md](docs/architecture/sources/coinbase.md) |
| Email, a mailbox over IMAP and SMTP, its Mail tab instead of a catalog, folders and their roles, a page of letters, search, reading a letter and its HTML, writing, answering, forwarding, deleting to Trash, an attachment downloaded or kept in the owner's folder, who may open it, new letters announced, a Gmail card, a file attached from one's folder, drafts, moving letters | [sources/mail.md](docs/architecture/sources/mail.md) |
| MongoDB, the server it reaches, its catalog, its query console, how a collection becomes columns, how documents are read and changed, fields and indexes, reports, search, export, catalog actions, copying collections, backups, metrics, its service and lab | [sources/mongodb.md](docs/architecture/sources/mongodb.md) |
| Connection options, connection strings, pools, read cache | [sources/connecting.md](docs/architecture/sources/connecting.md) |
| Amazon DynamoDB, an AWS account or DynamoDB Local, its tables, items as rows with attributes found from a sample, Query when a filter names the key and Scan otherwise, what a page cost, items changed by their key, items as documents in DynamoDB JSON, tables, global indexes and TTL by actions, the PartiQL console, reports, search, export, metrics, DynamoDB Local started here with its lab, a table opened as a query, the AWS CLI as its terminal, tables copied into another DynamoDB, a file loaded as a table, tables as code, capacity and a new table's options | [sources/dynamodb.md](docs/architecture/sources/dynamodb.md) |
| CloudWatch Logs, CloudTrail and CloudWatch Metrics, an AWS API asked with an account's keys, pages walked by tokens | [sources/cloudwatch.md](docs/architecture/sources/cloudwatch.md) |
| TLS on a connection, a CA or client certificate, key files on disk, the name checked through a tunnel, a cloud account, a password issued per new connection, signing in as this server, RDS, ElastiCache and MSK IAM, Cloud SQL IAM, Microsoft Entra, a password from a secret store, Vault's dynamic credentials, Kafka OIDC, MongoDB X.509, an AWS region chosen from Amazon's list | [sources/cloud-auth.md](docs/architecture/sources/cloud-auth.md) |
| TimescaleDB, extension discovery, hypertables, chunks and policies | [sources/timescale.md](docs/architecture/sources/timescale.md) |
| A source action too long for a request: its plan, review and outcomes | [sources/operations.md](docs/architecture/sources/operations.md) |
| A source made of files, the storage it brings, the explorer over it, the limit on a person's storage | [sources/explorer.md](docs/architecture/sources/explorer.md) |
| Amazon S3 and stores that speak its API, a bucket and its keys as folders and files, keys left out of a listing, the client and its failures, conditional and multipart writes, rename as copy and delete, making and removing buckets, the form, addresses, the cards per provider, the test server | [sources/s3.md](docs/architecture/sources/s3.md) |
| Google Cloud Storage on its JSON API, a Google Cloud account's token, writes under generations, storage classes, old versions as entries, signed links | [sources/gcs.md](docs/architecture/sources/gcs.md) |
| An FTP or FTPS server, its pool of connections, MLSD and LIST, names not in UTF-8, reading at an offset, writes under a temporary name, copies through here, explicit and implicit TLS, the form and its address, the test server | [sources/ftp.md](docs/architecture/sources/ftp.md) |
| A Docker daemon on another machine through an SSH connection, the Engine API client shared with services, its containers, images, volumes and networks, a container's logs and processes, the System reports, who refused, starting, stopping, removing and pruning, pull and commit as jobs, a terminal inside a container, live logs and levels, metrics, search, a database's container opened as a connection, a daemon on TCP with TLS, the overview of a container, image, volume or network | [sources/docker.md](docs/architecture/sources/docker.md) |
| Kubernetes, one type for every cluster and a managed one as a way in, a kubeconfig read as data and what it may not hold, a token or a client certificate, the catalog built from discovery, a kind as the cluster's own table, an object's overview, YAML, events, pods and logs, a Secret kept back, a refusal said by what was asked, menus filtered by RBAC, scaling, restarting, cordoning, suspending, deleting rehearsed, YAML edited and applied, draining a node, a terminal in a pod, live logs, a port of the cluster as a tunnel and a database in it opened as a connection, metrics and the Top report, search, export, a GKE cluster reached with a Google Cloud account and its GKE report, an EKS cluster reached with an AWS account and its EKS report | [sources/kubernetes.md](docs/architecture/sources/kubernetes.md) |
| An SSH server, the server key it trusts, SSH keys and their passphrases, a database reached through an SSH tunnel | [sources/ssh.md](docs/architecture/sources/ssh.md) |
| A terminal, its socket, who may open one, a client program run in a container as one | [terminals.md](docs/architecture/terminals.md) |
| Reading a relation, changing the rows in it | [sources/relations.md](docs/architecture/sources/relations.md) |
| Copying rows between sources, pasting into another connection, copying tables with their structure, a transfer job, loading a file in, exporting every row | [sources/transfer.md](docs/architecture/sources/transfer.md) |
| A reference somebody drew by hand between two columns or two sources, a table declared over Redis keys | [sources/declared.md](docs/architecture/sources/declared.md) |
| Columns, indexes, constraints, renaming a node | [sources/ddl.md](docs/architecture/sources/ddl.md) |
| Opening a node as anything but rows: documents, media, archives, a source's JSON as a tree, rows read and changed as whole documents | [sources/content.md](docs/architecture/sources/content.md) |
| A node opened as a view of its document: the blocks and values a source builds it from, the panel that draws any of them, its commands as icons, the node's actions over it, its JSON in a tab of its own, a value hidden until asked for, a page of documents as cards, a JSON file's records as cards | [sources/views.md](docs/architecture/sources/views.md) |
| Actions and action previews | [sources/actions.md](docs/architecture/sources/actions.md) |
| Downloads, what a download asks first, a table written out as Parquet, reports a source publishes | [sources/downloads.md](docs/architecture/sources/downloads.md) |
| A share link, what it opens, an access request | [sharing.md](docs/architecture/sharing.md) |
| A managed service, a service template, its ports, what a container is started with | [services.md](docs/architecture/services.md) |
| Whether this server may start containers, and what that costs | [services-runtime.md](docs/architecture/services-runtime.md) |
| Copying a database out, putting it back, a program run in a container | [backups.md](docs/architecture/backups.md) |
| Long work the server owns, its progress, its recovery | [jobs.md](docs/architecture/jobs.md) |
| Backend modules, routes, migrations, secrets, database, the server's log | [backend.md](docs/architecture/backend.md) |
| The image on Docker Hub, the compose file people download, keys made on the first start, the first administrator claimed with a code from the log | [release.md](docs/architecture/release.md) |
| Sending the server's log to Elasticsearch, OpenSearch, Loki, ClickHouse, HTTP or S3, the shipper's container, its configs and the setup's question | [log-shipping.md](docs/architecture/log-shipping.md) |
| Screens, where state lives, Markdown rendering | [frontend.md](docs/architecture/frontend.md) |
| The first-visit welcome, the tours, a control or a mutation a tour waits for | [tour.md](docs/architecture/tour.md) |
| The copy history, a copy button and whether what it copies is a secret, the window on the right rail | [copies.md](docs/architecture/copies.md) |
| Any text a person reads, a language, the way it reads, a refusal a route sends | [localization.md](docs/architecture/localization.md) |
| The component kit, colours, layers, a size of text, a weight, a height, an icon size, a theme, a press that waits for the server | [design-system.md](docs/architecture/design-system.md) |
| A page of rows: the grid, downloads, charts | [grid.md](docs/architecture/grid.md) |
| Layout, tabs, dragging, the bar and card at the foot | [workspace.md](docs/architecture/workspace.md) |
| A floating window, the forms in it, detaching a tab, a pair of catalogs | [windows.md](docs/architecture/windows.md) |
| A notification, something waiting for an answer, running work on screen | [notifications.md](docs/architecture/notifications.md) |
| A diagram of nodes and connections, in 2D or 3D | [graphs.md](docs/architecture/graphs.md) |
| A pipeline, its cards, links, run, schedule and history, what connections can give each other, a link reading a topic on, a node's columns when rows move | [pipelines.md](docs/architecture/pipelines.md) |
| Switching a pipeline on, the head of its canvas, where a dragged row can go, a link drawn ready, the status line under the canvas | [pipeline-switch.md](docs/architecture/pipeline-switch.md) |
| The process pipelines run in, a job queued for another process, its heartbeat and Stop, what it says back to the backend | [pipeline-runner.md](docs/architecture/pipeline-runner.md) |
| Metrics from agents and connections, their store, dashboards | [dashboards.md](docs/architecture/dashboards.md) |
| Sockets, topics, server-pushed state | [realtime.md](docs/architecture/realtime.md) |
| The agent, its tools, sending data to a third party, quick chat, the agent reading the user's guide | [ai.md](docs/architecture/ai.md) |
| An agent outside DataPlayer working through `/mcp`, its access tokens, outside MCP servers the agent calls | [mcp.md](docs/architecture/mcp.md) |
| Models, provider keys, Gemini on Vertex AI through a Google Cloud account, Claude on Amazon Bedrock through an AWS account, Jev | [ai-models.md](docs/architecture/ai-models.md) |
| One search over everything, its providers, the field in the header | [search.md](docs/architecture/search.md) |
| A connection's names and files' text kept for search, search by meaning and its model, the search-keeper process, the Search index window | [search-kept.md](docs/architecture/search-kept.md) |
| Any code | [ENGINEERING.md](ENGINEERING.md) |

What is already done is recorded by the spec
index and by git; do not inventory it here or there.

## Decision registry

The wording, reasoning and known deviations live in the linked architecture
files. IDs are stable because specs and commits refer to them. One row per
file; `D247–D262` is every number between, all in that file.

| Home | Decisions |
| --- | --- |
| [sources/contract](docs/architecture/sources/contract.md) | D1, D2, D2a, D2b, D2c, D2d, D8, D13, D20, D21, D98, D183, D264, D377, D378, D510 |
| [backend](docs/architecture/backend.md) | D3–D5, D33, D34, D124, D184 |
| [log-shipping](docs/architecture/log-shipping.md) | D539 |
| [release](docs/architecture/release.md) | D544–D546 |
| [frontend](docs/architecture/frontend.md) | D6, D7, D50, D99, D131 |
| [sources/actions](docs/architecture/sources/actions.md) | D9, D46, D56, D68, D74, D79, D118, D162, D209, D210 |
| [sources/connecting](docs/architecture/sources/connecting.md) | D10, D15–D17, D31, D100–D105 |
| [sources/cloud-auth](docs/architecture/sources/cloud-auth.md) | D446–D456, D461, D492 |
| [design-system](docs/architecture/design-system.md) | D11, D185–D187, D196, D537 |
| [workspace](docs/architecture/workspace.md) | D12, D69, D94, D112, D143 |
| [windows](docs/architecture/windows.md) | D14, D92, D93, D132, D155, D167 |
| [realtime](docs/architecture/realtime.md) | D18, D19 |
| [sources/relations](docs/architecture/sources/relations.md) | D22, D23, D25, D26, D36, D41, D42, D54, D70, D72, D109, D110, D246 |
| [grid](docs/architecture/grid.md) | D24, D28, D35, D67, D111, D116, D458 |
| [sources/ddl](docs/architecture/sources/ddl.md) | D27, D29, D30, D32, D37–D40, D117 |
| [sources/transfer](docs/architecture/sources/transfer.md) | D43–D45, D161, D163–D166, D168, D169, D171, D182 |
| [sources/content](docs/architecture/sources/content.md) | D47, D48, D51–D53, D57, D71, D295, D459, D462 |
| [sources/downloads](docs/architecture/sources/downloads.md) | D49, D55, D73, D547 |
| [sharing](docs/architecture/sharing.md) | D58–D61 |
| [querying](docs/architecture/querying.md) | D62–D66, D160, D206, D383 |
| [sources/catalog](docs/architecture/sources/catalog.md) | D75, D76, D91, D265, D536 |
| [sources/file-sql](docs/architecture/sources/file-sql.md) | D77, D78, D96 |
| [services](docs/architecture/services.md) | D80, D83–D85, D88–D90, D333 |
| [jobs](docs/architecture/jobs.md) | D81, D95 |
| [services-runtime](docs/architecture/services-runtime.md) | D82, D86 |
| [backups](docs/architecture/backups.md) | D87 |
| [graphs](docs/architecture/graphs.md) | D97 |
| [sources/declared](docs/architecture/sources/declared.md) | D106–D108, D170, D172, D173, D195 |
| [notifications](docs/architecture/notifications.md) | D113–D115, D181 |
| [sources/timescale](docs/architecture/sources/timescale.md) | D119–D122, D207, D208, D211 |
| [sources/operations](docs/architecture/sources/operations.md) | D123 |
| [dashboards](docs/architecture/dashboards.md) | D125–D130 |
| [ai](docs/architecture/ai.md) | D133–D139, D141, D142, D158, D159, D223, D359 |
| [ai-models](docs/architecture/ai-models.md) | D140, D156, D157, D502, D509 |
| [sources/ssh](docs/architecture/sources/ssh.md) | D144–D147, D153, D154, D266, D282, D479 |
| [terminals](docs/architecture/terminals.md) | D148, D149, D286 |
| [sources/explorer](docs/architecture/sources/explorer.md) | D150–D152, D324 |
| [pipelines](docs/architecture/pipelines.md) | D174–D180, D312–D315, D336 |
| [pipeline-switch](docs/architecture/pipeline-switch.md) | D362–D364 |
| [pipeline-runner](docs/architecture/pipeline-runner.md) | D538 |
| [search](docs/architecture/search.md) | D197–D205 |
| [search-kept](docs/architecture/search-kept.md) | D212–D222 |
| [localization](docs/architecture/localization.md) | D224–D227, D281 |
| [sources/mysql](docs/architecture/sources/mysql.md) | D228–D245 |
| [sources/sqlite](docs/architecture/sources/sqlite.md) | D247–D263 |
| [sources/clickhouse](docs/architecture/sources/clickhouse.md) | D267–D280 |
| [sources/mongodb](docs/architecture/sources/mongodb.md) | D283–D285, D287–D294, D296, D457 |
| [sources/zookeeper](docs/architecture/sources/zookeeper.md) | D297–D303 |
| [sources/kafka](docs/architecture/sources/kafka.md) | D304–D311 |
| [sources/binance](docs/architecture/sources/binance.md) | D316–D323, D365 |
| [sources/rabbitmq](docs/architecture/sources/rabbitmq.md) | D325–D332, D334, D335, D337–D339 |
| [sources/cassandra](docs/architecture/sources/cassandra.md) | D340–D354 |
| [tour](docs/architecture/tour.md) | D355, D356 |
| [copies](docs/architecture/copies.md) | D460 |
| [mcp](docs/architecture/mcp.md) | D357, D358, D360, D361 |
| [sources/mail](docs/architecture/sources/mail.md) | D366–D376 |
| [sources/s3](docs/architecture/sources/s3.md) | D379–D382 |
| [sources/gcs](docs/architecture/sources/gcs.md) | D493–D496 |
| [sources/spanner](docs/architecture/sources/spanner.md) | D527–D534, D540–D542 |
| [sources/cloud-logging](docs/architecture/sources/cloud-logging.md) | D497–D499 |
| [sources/cloud-monitoring](docs/architecture/sources/cloud-monitoring.md) | D500–D501 |
| [sources/cloudwatch](docs/architecture/sources/cloudwatch.md) | D505–D508 |
| [sources/dynamodb](docs/architecture/sources/dynamodb.md) | D511–D524 |
| [sources/ftp](docs/architecture/sources/ftp.md) | D384–D386 |
| [sources/duckdb](docs/architecture/sources/duckdb.md) | D387–D404 |
| [sources/docker](docs/architecture/sources/docker.md) | D405–D418, D422, D423 |
| [sources/kubernetes](docs/architecture/sources/kubernetes.md) | D463–D478, D503, D504 |
| [sources/bigquery](docs/architecture/sources/bigquery.md) | D480–D491 |
| [sources/views](docs/architecture/sources/views.md) | D419–D421, D424, D444, D445, D525, D526, D535, D543 |
| [sources/market](docs/architecture/sources/market.md) | D425 |
| [sources/bybit](docs/architecture/sources/bybit.md) | D426–D431 |
| [sources/okx](docs/architecture/sources/okx.md) | D432–D437 |
| [sources/coinbase](docs/architecture/sources/coinbase.md) | D438–D443 |

## Working rules

1. Write tests with a change, but run tests, linters, type checks, builds or E2E
   only with the user's explicit approval. An implementation-and-test request
   counts as approval. State clearly when validation was not run.
2. Never claim a result works without running the relevant check and reading
   its output. Prefer targeted checks unless a full suite was approved.
3. Preserve unrelated work in a dirty tree. Do not overwrite user changes.
4. `frontend/src/client` is generated. Never edit it; after API schema or route
   changes run `bash scripts/generate-client.sh`.
5. New settings go in `.env.example`; `.env` is not tracked.
6. A lasting contract or intentional deviation must be documented in the
   relevant architecture file and, when it needs a stable ID, in a spec and
   this registry.

A change is ready for validation when implementation and tests are written. It
is verified only when every user-approved command required by ENGINEERING.md for
the affected side is clean.

## Commands

The database and backend run in Docker:

```bash
docker compose up -d db backend
docker compose logs -f backend
docker compose up -d --build backend
```

`prestart` waits for PostgreSQL, migrates, creates the first superuser and, in
development, rebuilds fixtures and sample storage and draws the example
declared references between the connections that are already there. A prestart failure prevents
the backend from serving; inspect it with `docker compose logs prestart`.

Demo connections for a full connections panel — the same PostgreSQL under
several names, file storage, Redis and SSH — come from `bun run seed:connectors`,
which reads `.env` and skips names that already exist.

Pipelines run in `pipeline-runner` (D538), which needs `db`, not the backend.
Kept lists for search are read by `search-keeper`, and search by meaning needs
its model, which `docker compose up -d` starts only when `COMPOSE_PROFILES` in
`.env` names `meaning` (D214, D220). A fresh checkout gets its `.env` from
`docker compose -f compose.setup.yml run --rm setup`; Adminer, Mailcatcher
and the test Redis and SSH server are behind `--profile tools`, and naming one starts it.

Backend checks, from `backend/`:

```bash
uv sync
uv run pytest tests/ -q
uv run pytest tests/adapters/test_postgres_fetch.py::test_name -q   # one test
uv run mypy app
uv run ruff check app tests
uv run lint-imports
```

The suite needs the database; every other server belongs to the tests of one
piece, and a test whose server does not answer is skipped with the command that
starts it. `pytest --require-services` stops the run instead, as CI does. Redis
is `docker compose up -d redis` — not `redis-cache`, which publishes no port;
MySQL and MariaDB are `docker compose up -d mysql mariadb`, ClickHouse is
`docker compose up -d clickhouse`, MongoDB is `docker compose up -d mongodb`.
The Timescale compatibility scenario needs
`docker compose -f backend/compatibility/timescale/compose.yml up -d v2_30_pg18`.
See [backend.md](docs/architecture/backend.md#tests-and-the-servers-they-need).

Frontend checks, from `frontend/`:

```bash
bun run dev
bun run test:unit
bunx vitest run src/shared/ui/layers.spec.ts   # one spec file
bun run type-check
bun run lint
bun run build
bunx playwright test
bunx playwright test tests/actions.spec.ts      # one scenario file
```

E2E scenarios that use the optional Redis, SSH and metrics services skip when
their service is unavailable. Start them with `docker compose up -d redis`,
`docker compose up -d sshd` and `docker compose up -d metrics` respectively.
The scenario that provisions the Timescale metrics store skips by default; set
`E2E_ALLOW_TIMESCALE_START=1` in the environment to opt in.

Repository checks:

```bash
bash scripts/generate-client.sh   # after backend API changes
bash scripts/check-docs.sh
```

Load tests use k6 against a running backend: `./loadtest/run.ps1 -Scenario mix`
with `DP_EMAIL` and `DP_PASSWORD` set. Scenarios, what they need and how to
profile are in [loadtest/README.md](loadtest/README.md).

CI runs backend tests and static checks, frontend unit/type/lint/build checks and
the documentation check. E2E is local because it needs the database, backend and
a warmed dev server together.

## Critical traps

- Do not run the FastAPI server natively on Windows: psycopg async is
  incompatible with the default Proactor loop. Use Docker. Standalone scripts
  and pytest use `app/core/db.py::loop_factory`.
- A connection pool belongs to the event loop that created it. Pytest shares
  one session loop; never pass a store into another loop.
- A test marked `skipif(os.name != "posix")` never runs on the development
  machine — Windows refuses to create a symbolic link without privileges — so
  CI is the first thing to execute it. Treat such a test as unproven until the
  pipeline is green.
- The pipeline starts from an empty database and applies the fixtures itself.
  A test that reads or writes inside `demo_lab` passes locally on what prestart
  seeded; if it needs anything the seed does not create, it fails only in CI.
- `docker compose up -d` does not include backend source changes. Rebuild with
  `docker compose up -d --build backend`, and `metrics` when collection changed.
- `docker compose up -d db backend` does not start `metrics`: the backend does
  not depend on it. Dashboards still open, and no agent packet or connection
  poll is written. Start it with `docker compose up -d metrics`, or the whole
  stack with `docker compose up -d`.
- `docker compose up -d db backend` does not start `pipeline-runner` either:
  pipelines save and switch on, but nothing runs, Run once now is refused and
  the status line says the runner is not running. Start it with
  `docker compose up -d pipeline-runner`, and rebuild it as the backend.
- The backend is one process (D124). Development's `fastapi dev` is one too, so
  a second worker breaks transactions, result pages and topics where nobody
  working on the code can see it.
- Backend tests delete every user in the database they run in, so they run
  in `app_test`, never in `app`, and refuse a database whose name does not end
  in `_test`. Prestart makes `app_test`; without the stack,
  `uv run python -m app.prepare_test_database` from `backend/` does.
- Alembic sees only models imported by `app/alembic/env.py`.
- LangGraph's saver `setup()` builds indexes CONCURRENTLY and waits for ever in
  a process holding a transaction; it runs only in `app.prepare_checkpoints`.
- `bun run type-check` deliberately runs `vue-tsc` under Node in build mode;
  do not replace it with a direct Bun or `tsconfig.json` invocation.
- Warm `bun run dev` before the full E2E suite and set
  `PLAYWRIGHT_BASE_URL=http://localhost:5173`. Use a console reporter while
  Vite is watching; writing the HTML report inside `frontend/` reloads pages.
  The suite runs one worker: several browsers starve the one dev server they
  share and raise each other's notifications, and the failures land anywhere.
- Editing a source file while the E2E suite is running feeds the change to the
  dev server and reloads the page under the test.
- Shell scripts under `backend/scripts/` must keep LF endings.
- Native backend checks started from `backend/` read `../.env`; CI has no such
  file. See [backend.md](docs/architecture/backend.md) for the clean rehearsal.
- The backend container sees PostgreSQL as host `db`, not `localhost`.
- psycopg treats a literal `%` as a placeholder whenever parameters are
  supplied. A query with no bindings must pass no parameters, not `()`.
- Blocking work inside an async handler must go through a thread pool.
- Quasar forwards `data-testid` on fields to the `<input>` itself. A select's is a
  1px readonly input holding the chosen label: assert it with `toHaveValue`.
