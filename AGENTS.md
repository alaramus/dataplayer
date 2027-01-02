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
| Query documents, the console, history, Explain | [querying.md](docs/architecture/querying.md) |
| A query's run and its result snapshot, transactions, what SQL may change | [query-runs.md](docs/architecture/query-runs.md) |
| SQL over files, the DuckDB sandbox behind it | [sources/file-sql.md](docs/architecture/sources/file-sql.md) |
| MySQL and MariaDB: one type for both, the catalog, values, the console, row and structure edits, reports, backups | [sources/mysql.md](docs/architecture/sources/mysql.md) |
| SQLite: a file of the owner's storage opened guarded, the catalog, the console, row and structure edits | [sources/sqlite.md](docs/architecture/sources/sqlite.md) |
| DuckDB: a file of the owner's storage, the engine locked to it, the console, edits, backups, its lab, a DuckDB file in a file source | [sources/duckdb.md](docs/architecture/sources/duckdb.md) |
| BigQuery: REST with a Google Cloud account, projects and datasets, what a page or a run costs, jobs in the console, the emulator | [sources/bigquery.md](docs/architecture/sources/bigquery.md) |
| Spanner: REST with a Google Cloud account, kept sessions, GoogleSQL and PostgreSQL dialects, interleaved tables, backups, the emulator | [sources/spanner.md](docs/architecture/sources/spanner.md) |
| Cloud Logging: a project's log entries as rows, the grid's filters in Logging's language, the audit log | [sources/cloud-logging.md](docs/architecture/sources/cloud-logging.md) |
| Cloud Monitoring: Google's measures of a project for dashboards, the REST session shared with Cloud Logging | [sources/cloud-monitoring.md](docs/architecture/sources/cloud-monitoring.md) |
| ClickHouse: its HTTP interface, the catalog, values, the console, row and structure edits, reports | [sources/clickhouse.md](docs/architecture/sources/clickhouse.md) |
| ZooKeeper: the znode tree, a znode's data, stat and ACL, making and deleting znodes, zkCli | [sources/zookeeper.md](docs/architecture/sources/zookeeper.md) |
| Kafka: topics and consumer groups, messages as rows, sending, positions and lag, its lab, Kafka's tools in a terminal | [sources/kafka.md](docs/architecture/sources/kafka.md) |
| RabbitMQ: the management API and AMQP, queues, streams, exchanges and bindings, messages, Peek, its SSH tunnel | [sources/rabbitmq.md](docs/architecture/sources/rabbitmq.md) |
| Cassandra and ScyllaDB: keyspaces, tables and views, the key's columns, pages without an offset, ALLOW FILTERING, cqlsh | [sources/cassandra.md](docs/architecture/sources/cassandra.md) |
| What every exchange shares: markets and symbols, a feed's columns, the rate limit's ceiling, reports, the live socket; adding an exchange | [sources/market.md](docs/architecture/sources/market.md) |
| Binance: spot, USDⓈ-M and COIN-M, its rate limit, feeds as rows, read on by a link, watched live, an API key | [sources/binance.md](docs/architecture/sources/binance.md) |
| Bybit: spot, linear and inverse, one budget for the address, feeds as rows, watched live, the unified account | [sources/bybit.md](docs/architecture/sources/bybit.md) |
| OKX: each path's limit, spot and contracts, feeds as rows, two sockets, a key with its passphrase | [sources/okx.md](docs/architecture/sources/okx.md) |
| Coinbase Exchange: spot products, every trade by id, watched live, a Developer Platform key | [sources/coinbase.md](docs/architecture/sources/coinbase.md) |
| Email: IMAP and SMTP, the Mail tab, reading, writing and moving letters, attachments, drafts, Gmail | [sources/mail.md](docs/architecture/sources/mail.md) |
| MongoDB: the catalog, the console in mongosh's syntax, a collection as columns, documents read and changed, indexes, backups | [sources/mongodb.md](docs/architecture/sources/mongodb.md) |
| Connection options, connection strings, pools, read cache | [sources/connecting.md](docs/architecture/sources/connecting.md) |
| Amazon DynamoDB: an AWS account or DynamoDB Local, attributes found from a sample, Query or Scan and what it cost, PartiQL, its lab | [sources/dynamodb.md](docs/architecture/sources/dynamodb.md) |
| CloudWatch Logs, CloudTrail and CloudWatch Metrics, an AWS API asked with an account's keys, pages walked by tokens | [sources/cloudwatch.md](docs/architecture/sources/cloudwatch.md) |
| TLS, certificates and key files, the name checked through a tunnel, cloud accounts, passwords issued per connection (RDS, ElastiCache, MSK, Cloud SQL, Entra), secret stores and Vault, Kafka OIDC, MongoDB X.509 | [sources/cloud-auth.md](docs/architecture/sources/cloud-auth.md) |
| TimescaleDB, extension discovery, what it changes about relations | [sources/timescale.md](docs/architecture/sources/timescale.md) |
| A hypertable designed, chunk maintenance, Timescale policies changed | [sources/timescale-changes.md](docs/architecture/sources/timescale-changes.md) |
| A source action too long for a request: its plan, review and outcomes | [sources/operations.md](docs/architecture/sources/operations.md) |
| A source made of files, the storage it brings, the explorer over it, the limit on a person's storage | [sources/explorer.md](docs/architecture/sources/explorer.md) |
| Amazon S3 and stores that speak its API: buckets and keys as folders and files, conditional and multipart writes, the cards per provider | [sources/s3.md](docs/architecture/sources/s3.md) |
| Google Cloud Storage: its JSON API, writes under generations, storage classes, old versions, signed links | [sources/gcs.md](docs/architecture/sources/gcs.md) |
| FTP and FTPS: a pool of connections, MLSD and LIST, names not in UTF-8, writes under a temporary name | [sources/ftp.md](docs/architecture/sources/ftp.md) |
| Docker: a daemon through SSH or on TCP with TLS, the Engine API client shared with services, containers, images, volumes, networks, a terminal in a container | [sources/docker.md](docs/architecture/sources/docker.md) |
| Kubernetes: any cluster, GKE and EKS as ways in, a kubeconfig read as data, kinds from discovery, YAML, logs, scaling, a terminal in a pod, ports as tunnels | [sources/kubernetes.md](docs/architecture/sources/kubernetes.md) |
| An SSH server, the server key it trusts, SSH keys and their passphrases, a database reached through an SSH tunnel | [sources/ssh.md](docs/architecture/sources/ssh.md) |
| A terminal, its socket, who may open one, a client program run in a container as one | [terminals.md](docs/architecture/terminals.md) |
| Reading a relation: its description, cells, row identity, references | [sources/relations.md](docs/architecture/sources/relations.md) |
| Changing rows: a row's handle, inserts and deletes, a pasted block, server-owned relations, commands over a report's rows | [sources/row-edits.md](docs/architecture/sources/row-edits.md) |
| Copying rows between sources, Copy, Cut and Paste, pasting into another connection, copying tables with their structure, a transfer job, exporting every row | [sources/transfer.md](docs/architecture/sources/transfer.md) |
| Files and folders copied or moved between connections, a table or key saved as CSV, a file loaded as a table | [sources/file-transfer.md](docs/architecture/sources/file-transfer.md) |
| A reference somebody drew by hand between two columns or two sources, a table declared over Redis keys | [sources/declared.md](docs/architecture/sources/declared.md) |
| Columns, indexes, constraints, renaming a node | [sources/ddl.md](docs/architecture/sources/ddl.md) |
| Opening a node as anything but rows: documents, media, a source's JSON as a tree, rows read and changed as whole documents | [sources/content.md](docs/architecture/sources/content.md) |
| A file that states its schema read as a dataset, an archive walked into, made and taken apart | [sources/datasets.md](docs/architecture/sources/datasets.md) |
| A node opened as a view of its document: the blocks and values a source builds it from, the panel that draws any of them, its commands as icons, the node's actions over it, its JSON in a tab of its own, a value hidden until asked for, a page of documents as cards, a JSON file's records as cards | [sources/views.md](docs/architecture/sources/views.md) |
| Actions and action previews | [sources/actions.md](docs/architecture/sources/actions.md) |
| Downloads, what a download asks first, a table written out as Parquet, reports a source publishes | [sources/downloads.md](docs/architecture/sources/downloads.md) |
| A share link, what it opens, an access request | [sharing.md](docs/architecture/sharing.md) |
| A managed service, a service template, its ports, what a container is started with | [services.md](docs/architecture/services.md) |
| Whether this server may start containers, and what that costs | [services-runtime.md](docs/architecture/services-runtime.md) |
| Copying a database out, putting it back, a program run in a container | [backups.md](docs/architecture/backups.md) |
| Long work the server owns, its progress, its recovery | [jobs.md](docs/architecture/jobs.md) |
| Backend modules, routes, migrations, secrets, database | [backend.md](docs/architecture/backend.md) |
| Who may reach a connection and at which level, what a superuser may, the one administrator above them | [access.md](docs/architecture/access.md) |
| A setting of the installation, what Administration may change of it and what it only shows | [installation-settings.md](docs/architecture/installation-settings.md) |
| The image on Docker Hub, the compose file people download, keys made on the first start, the first administrator claimed with a code from the log | [release.md](docs/architecture/release.md) |
| The server's log and who reads it, sending it to Elasticsearch, OpenSearch, Loki, ClickHouse, HTTP or S3, the shipper's container, its configs and the setup's question | [log-shipping.md](docs/architecture/log-shipping.md) |
| Screens, where state lives, Markdown rendering | [frontend.md](docs/architecture/frontend.md) |
| The first-visit welcome, the tours, a control or a mutation a tour waits for | [tour.md](docs/architecture/tour.md) |
| The copy history, a copy button and whether what it copies is a secret, the window on the right rail | [copies.md](docs/architecture/copies.md) |
| Any text a person reads, a language, the way it reads, a refusal a route sends | [localization.md](docs/architecture/localization.md) |
| Translating text in the browser, either translator window, the translation history | [translation.md](docs/architecture/translation.md) |
| The component kit, colours, layers, a size of text, a weight, a height, an icon size, a theme, a press that waits for the server | [design-system.md](docs/architecture/design-system.md) |
| A page of rows: the grid, downloads, charts | [grid.md](docs/architecture/grid.md) |
| Layout, tabs, dragging | [workspace.md](docs/architecture/workspace.md) |
| The bar at the foot of the screen and the card above it | [foot-bar.md](docs/architecture/foot-bar.md) |
| A floating window, the forms in it, detaching a tab, a pair of catalogs | [windows.md](docs/architecture/windows.md) |
| A notification, something waiting for an answer, running work on screen | [notifications.md](docs/architecture/notifications.md) |
| A diagram of nodes and connections, in 2D or 3D | [graphs.md](docs/architecture/graphs.md) |
| A pipeline, its cards, links, run, schedule and history, what connections can give each other, a node's columns when rows move | [pipelines.md](docs/architecture/pipelines.md) |
| A link reading a topic on, the table or keys it fills, a pipeline following its topics | [pipeline-topics.md](docs/architecture/pipeline-topics.md) |
| Switching a pipeline on, the head of its canvas, where a dragged row can go, a link drawn ready, the status line under the canvas | [pipeline-switch.md](docs/architecture/pipeline-switch.md) |
| The process pipelines run in, a job queued for another process, its heartbeat and Stop, what it says back to the backend | [pipeline-runner.md](docs/architecture/pipeline-runner.md) |
| Dashboards, their widgets, sharing one | [dashboards.md](docs/architecture/dashboards.md) |
| Metrics from agents and connections, their store and collector, who owns a series, DPMA/1 | [metrics.md](docs/architecture/metrics.md) |
| Sockets, topics, server-pushed state | [realtime.md](docs/architecture/realtime.md) |
| The agent, its tools, sending data to a third party, the agent reading the user's guide | [ai.md](docs/architecture/ai.md) |
| Quick chat without tools, Chrome's own model | [quick-chat.md](docs/architecture/quick-chat.md) |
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
| [backend](docs/architecture/backend.md) | D3–D5, D124 |
| [access](docs/architecture/access.md) | D33, D34, D549 |
| [installation-settings](docs/architecture/installation-settings.md) | D548 |
| [log-shipping](docs/architecture/log-shipping.md) | D184, D539 |
| [release](docs/architecture/release.md) | D544–D546, D553 |
| [frontend](docs/architecture/frontend.md) | D6, D7, D50, D99, D131 |
| [sources/actions](docs/architecture/sources/actions.md) | D9, D46, D56, D68, D79, D118, D209, D210 |
| [sources/connecting](docs/architecture/sources/connecting.md) | D10, D15–D17, D31, D100–D105, D550 |
| [sources/cloud-auth](docs/architecture/sources/cloud-auth.md) | D446–D456, D461, D492 |
| [design-system](docs/architecture/design-system.md) | D11, D185–D187, D196, D537 |
| [workspace](docs/architecture/workspace.md) | D12, D94, D112 |
| [foot-bar](docs/architecture/foot-bar.md) | D69, D143 |
| [windows](docs/architecture/windows.md) | D14, D92, D93, D132, D155, D167 |
| [realtime](docs/architecture/realtime.md) | D18, D19 |
| [sources/relations](docs/architecture/sources/relations.md) | D22, D23, D36, D42, D72, D109, D110, D246 |
| [sources/row-edits](docs/architecture/sources/row-edits.md) | D25, D26, D41, D54, D70 |
| [grid](docs/architecture/grid.md) | D24, D28, D35, D67, D111, D116, D458 |
| [sources/ddl](docs/architecture/sources/ddl.md) | D27, D29, D30, D32, D37–D40, D117 |
| [sources/transfer](docs/architecture/sources/transfer.md) | D43, D44, D74, D162, D164, D166, D168, D182 |
| [sources/file-transfer](docs/architecture/sources/file-transfer.md) | D45, D161, D163, D165, D169, D171 |
| [sources/content](docs/architecture/sources/content.md) | D47, D48, D52, D57, D295, D459, D462 |
| [sources/datasets](docs/architecture/sources/datasets.md) | D51, D53, D71, D551, D555 |
| [sources/downloads](docs/architecture/sources/downloads.md) | D49, D55, D73, D547 |
| [sharing](docs/architecture/sharing.md) | D58–D61, D552 |
| [querying](docs/architecture/querying.md) | D62, D63, D65, D160 |
| [query-runs](docs/architecture/query-runs.md) | D64, D66, D206, D383 |
| [sources/catalog](docs/architecture/sources/catalog.md) | D75, D76, D91, D265, D536 |
| [sources/file-sql](docs/architecture/sources/file-sql.md) | D77, D78, D96 |
| [services](docs/architecture/services.md) | D80, D83–D85, D88–D90, D333 |
| [jobs](docs/architecture/jobs.md) | D81, D95 |
| [services-runtime](docs/architecture/services-runtime.md) | D82, D86 |
| [backups](docs/architecture/backups.md) | D87 |
| [graphs](docs/architecture/graphs.md) | D97 |
| [sources/declared](docs/architecture/sources/declared.md) | D106–D108, D170, D172, D173, D195 |
| [notifications](docs/architecture/notifications.md) | D113–D115, D181 |
| [sources/timescale](docs/architecture/sources/timescale.md) | D119–D122 |
| [sources/timescale-changes](docs/architecture/sources/timescale-changes.md) | D207, D208, D211 |
| [sources/operations](docs/architecture/sources/operations.md) | D123 |
| [dashboards](docs/architecture/dashboards.md) | D125, D129 |
| [metrics](docs/architecture/metrics.md) | D126–D128, D130, D554 |
| [ai](docs/architecture/ai.md) | D133–D139, D141, D142, D359 |
| [quick-chat](docs/architecture/quick-chat.md) | D158, D159, D223, D557 |
| [ai-models](docs/architecture/ai-models.md) | D140, D156, D157, D502, D509 |
| [sources/ssh](docs/architecture/sources/ssh.md) | D144–D147, D153, D154, D266, D282, D479 |
| [terminals](docs/architecture/terminals.md) | D148, D149, D286 |
| [sources/explorer](docs/architecture/sources/explorer.md) | D150–D152, D324 |
| [pipelines](docs/architecture/pipelines.md) | D174–D180, D336 |
| [pipeline-topics](docs/architecture/pipeline-topics.md) | D312–D315 |
| [pipeline-switch](docs/architecture/pipeline-switch.md) | D362–D364 |
| [pipeline-runner](docs/architecture/pipeline-runner.md) | D538 |
| [search](docs/architecture/search.md) | D197–D205 |
| [search-kept](docs/architecture/search-kept.md) | D212–D222 |
| [localization](docs/architecture/localization.md) | D224–D227, D281 |
| [translation](docs/architecture/translation.md) | D556 |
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
