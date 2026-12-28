# DataPlayer

One web interface for the data sources you work with: browse what is in them,
query and edit them, move data between them, watch them, and hand routine
work to an AI agent that uses the same connections you do.

DataPlayer runs on your own machine or server with Docker Compose. Credentials
are encrypted at rest and never leave the backend.

![The DataPlayer workspace: a list of connections, the catalog of a MySQL database and a grid of rows from its tasks table](docs/screenshots/overview.webp)

| | |
| --- | --- |
| ![A grid of rows being filtered and edited](docs/screenshots/grid.webp) | ![The SQL console with a query and its result](docs/screenshots/query.webp) |
| **Data** — a grid of rows to sort, filter and edit | **Query** — a console in each source's own language |
| ![A pipeline: Kafka topics flowing into TimescaleDB and Redis, and a MySQL table saved as CSV](docs/screenshots/pipeline.webp) | ![A dashboard with charts of CPU, memory, load, network and disk activity](docs/screenshots/dashboard.webp) |
| **Pipelines** — move data between sources on a canvas | **Dashboards** — watch your machines and databases |
| ![A conversation with the AI agent: a question about tasks answered with a bar chart and a table](docs/screenshots/agent.webp) | ![The search field listing matches across connections, open tabs and the guide](docs/screenshots/search.webp) |
| **AI agent** — uses your connections, and asks first | **Search** — one search over everything |

## What it does

**Sources**

- <img src="frontend/public/icons/services/postgresql.svg" height="20" alt=""> **PostgreSQL**, including
  <img src="frontend/public/icons/services/timescale.svg" height="20" alt=""> **TimescaleDB** with hypertables, chunks, policies and
  continuous aggregates, <img src="frontend/public/icons/services/citus.svg" height="20" alt=""> **Citus** and
  <img src="frontend/public/icons/services/paradedb.svg" height="20" alt=""> **ParadeDB**, and
  <img src="frontend/public/icons/services/alloydb.svg" height="20" alt=""> **AlloyDB**, hosted on Google Cloud or
  AlloyDB Omni started here: connect to databases and work with their catalogs and tables.
- <img src="frontend/public/icons/services/mysql.svg" height="20" alt=""> **MySQL**,
  <img src="frontend/public/icons/services/mariadb.svg" height="20" alt=""> **MariaDB**,
  <img src="frontend/public/icons/services/percona.svg" height="20" alt=""> **Percona Server** and
  <img src="frontend/public/icons/services/tidb.svg" height="20" alt=""> **TiDB**: connect to databases and work with their catalogs
  and tables.
- <img src="frontend/public/icons/services/cassandra.svg" height="20" alt=""> **Cassandra** and
  <img src="frontend/public/icons/services/scylladb.svg" height="20" alt=""> **ScyllaDB**: connect to databases and work with their catalogs
  and tables.
- **Hosted databases**, from a card that fills in what the provider always names
  the same and says where the rest is found:
  <img src="frontend/public/icons/services/supabase.svg" height="20" alt=""> **Supabase** and
  <img src="frontend/public/icons/services/neon.svg" height="20" alt=""> **Neon** for PostgreSQL, and
  <img src="frontend/public/icons/services/aws-rds.svg" height="20" alt=""> **Amazon RDS** and <img src="frontend/public/icons/services/aws-aurora.svg" height="20" alt=""> **Aurora**,
  <img src="frontend/public/icons/services/azure.svg" height="20" alt=""> **Azure Database** and
  <img src="frontend/public/icons/services/googlecloud.svg" height="20" alt=""> **Cloud SQL** for PostgreSQL and for MySQL,
  and Amazon's <img src="frontend/public/icons/services/aws-documentdb.svg" height="20" alt=""> **DocumentDB** for MongoDB and <img src="frontend/public/icons/services/aws-keyspaces.svg" height="20" alt=""> **Keyspaces** for Cassandra.
- <img src="frontend/public/icons/services/sqlite.svg" height="20" alt=""> **SQLite**: open a database file and browse and edit its tables.
- <img src="frontend/public/icons/services/duckdb.svg" height="20" alt=""> **DuckDB**: open a database file, browse and edit its
  tables, design them, run its SQL and back the file up, with the engine confined to your own storage.
- <img src="frontend/public/icons/services/clickhouse.svg" height="20" alt=""> **ClickHouse**: A ClickHouse server, over its HTTP interface.
- <img src="frontend/public/icons/services/gcs.svg" height="20" alt=""> **Google Cloud Storage**, signed in with a
  Google Cloud account: buckets and objects worked with as your own files, storage classes, old versions and signed links.
- <img src="frontend/public/icons/services/cloud-logging.svg" height="20" alt=""> **Cloud Logging**: a Google Cloud
  project's log entries as rows, every log or one, and the audit log of who did what, filtered by time, severity and text.
- <img src="frontend/public/icons/services/cloud-monitoring.svg" height="20" alt=""> **Cloud Monitoring**: Google's own
  measures of a project on your dashboards — GKE nodes and namespaces, Cloud SQL, BigQuery and buckets — with four layouts.
- <img src="frontend/public/icons/services/aws-cloudwatch.svg" height="20" alt=""> **CloudWatch Logs**: an AWS region's log
  groups as rows, filtered by time, stream and words, and CloudTrail's history of who did what.
- <img src="frontend/public/icons/services/aws-cloudwatch.svg" height="20" alt=""> **CloudWatch Metrics**: Amazon's own measures
  of a region on your dashboards — EC2, RDS and Aurora, Lambda, EKS, S3 and DynamoDB — with six layouts.
- <img src="frontend/public/icons/services/aws-dynamodb.svg" height="20" alt=""> **Amazon DynamoDB**: a region's tables
  with an AWS account, or DynamoDB Local with none — items as rows, read by Query when a filter names the key
  and by Scan otherwise, with what each page cost in read capacity; items changed by their key, tables, global
  indexes and TTL made and dropped, a PartiQL console, reports and metrics.
- <img src="frontend/public/icons/services/bigquery.svg" height="20" alt=""> **BigQuery**: projects, datasets, tables, routines and models
  over Google's REST API, signed in to with a Google Cloud account — every query's cost said before it runs
  under a ceiling Google enforces, free pages without a filter, a GoogleSQL console, datasets, tables and
  columns changed from the catalog, a table designer, free reports, rows loaded in by free load jobs, and,
  where a connection allows paid queries, DDL as BigQuery keeps it and rows of a keyed table edited in the grid.
- <img src="frontend/public/icons/services/spanner.svg" height="20" alt=""> **Spanner**: instances, databases, schemas and
  tables in GoogleSQL or PostgreSQL over Google's REST API, signed in to with a Google Cloud account, or the
  emulator started here as a lab — rows edited by their key, a console in both dialects, columns, indexes and a
  table designer, reports with Spanner's own statistics, tables copied between dialects and metrics.
- <img src="frontend/public/icons/services/mongodb.svg" height="20" alt=""> **MongoDB**: databases and collections, documents read and changed as
  whole rows, fields and indexes, and a console in the shell's own syntax.
- <img src="frontend/public/icons/services/redis.svg" height="20" alt=""> **Redis**,
  <img src="frontend/public/icons/services/valkey.svg" height="20" alt=""> **Valkey**,
  <img src="frontend/public/icons/services/keydb.svg" height="20" alt=""> **KeyDB** and
  <img src="frontend/public/icons/services/dragonfly.svg" height="20" alt=""> **Dragonfly**: the key space as a tree grouped by `:`, every value
  type read as rows.
- <img src="frontend/public/icons/services/kafka.svg" height="20" alt=""> **Kafka** and
  <img src="frontend/public/icons/services/redpanda.svg" height="20" alt=""> **Redpanda**: topics and consumer groups with their positions and
  lag, a topic's messages as rows, and new messages sent from the grid.
- <img src="frontend/public/icons/services/rabbitmq.svg" height="20" alt=""> **RabbitMQ**: virtual hosts, queues, streams and exchanges with their counts
  and bindings, a stream's messages as rows, a queue peeked into, and queues read and fed by pipelines.
- <img src="frontend/public/icons/services/zookeeper.svg" height="20" alt=""> **ZooKeeper**: the znode tree, each znode's data, stat and ACL, and
  znodes made, re-ACLed and deleted from the catalog.
- <img src="frontend/public/icons/services/binance.svg" height="20" alt=""> **Binance**: spot, USDⓈ-M and COIN-M market data as rows, a symbol's chart,
  order book and trades live, and with a read-only key the account's balances, orders and trades.
- <img src="frontend/public/icons/services/bybit.svg" height="20" alt=""> **Bybit**: spot, USDT and USDC futures and inverse futures as rows, a symbol's
  chart, order book and trades live, and with a read-only key the unified account's balances, positions, orders and trades.
- <img src="frontend/public/icons/services/okx.svg" height="20" alt=""> **OKX**: spot, USDT and USDC futures and inverse futures, perpetual and dated, as
  rows, a symbol's chart, order book and three months of trades live, and with a read-only key the account's balances, positions, orders and trades.
- <img src="frontend/public/icons/services/coinbase.svg" height="20" alt=""> **Coinbase Exchange**: spot products as rows, a product's chart, order book
  and every trade since it was listed, live, and with a view-only key the account's balances, open orders and trades.
- <img src="frontend/public/icons/services/folder.svg" height="20" alt=""> **Files** on the server, and <img src="frontend/public/icons/services/ssh.svg" height="20" alt=""> **SSH servers**: a file explorer with
  preview, upload and download, and a terminal in the browser.
- <img src="frontend/public/icons/services/ftp.svg" height="20" alt=""> **FTP and FTPS servers**: the same file explorer, signing in with a
  password or anonymously, over explicit or implicit TLS.
- <img src="frontend/public/icons/services/docker.svg" height="20" alt=""> **Docker** and
  <img src="frontend/public/icons/services/podman.svg" height="20" alt=""> **Podman**: the containers, images, volumes and
  networks of a daemon on another machine, reached through one of your SSH connections — a container's logs,
  processes and inspect, its start, stop, restart, pause and kill, a terminal inside it, and the daemon's own
  reports.
- <img src="frontend/public/icons/services/kubernetes.svg" height="20" alt=""> **Kubernetes**,
  <img src="frontend/public/icons/services/gke.svg" height="20" alt=""> **Google Kubernetes Engine** and
  <img src="frontend/public/icons/services/eks.svg" height="20" alt=""> **Amazon EKS**: a cluster
  signed in to with a kubeconfig, a token, a client certificate, a Google Cloud account or an AWS account — namespaces and every
  kind it serves as the cluster's own tables, an object's overview, YAML, events, pods and live logs; scaling,
  restarting, cordoning, draining and deleting rehearsed by the cluster first, YAML edited and applied, a
  terminal in a pod's container, a database in the cluster opened as a connection through a port forward,
  CPU and memory from metrics-server, and menus that offer only what the cluster's RBAC allows.
- <img src="frontend/public/icons/services/aws-s3.svg" height="20" alt=""> **Amazon S3** and the stores that speak its API —
  <img src="frontend/public/icons/services/minio.svg" height="20" alt=""> **MinIO**,
  <img src="frontend/public/icons/services/rustfs.svg" height="20" alt=""> **RustFS**,
  <img src="frontend/public/icons/services/cloudflare.svg" height="20" alt=""> **Cloudflare R2**,
  <img src="frontend/public/icons/services/backblaze.svg" height="20" alt=""> **Backblaze B2**,
  <img src="frontend/public/icons/services/wasabi.svg" height="20" alt=""> **Wasabi**,
  <img src="frontend/public/icons/services/digitalocean.svg" height="20" alt=""> **DigitalOcean Spaces**,
  <img src="frontend/public/icons/services/googlecloud.svg" height="20" alt=""> **Google Cloud Storage**,
  <img src="frontend/public/icons/services/yandexcloud.svg" height="20" alt=""> **Yandex Object Storage**,
  <img src="frontend/public/icons/services/vk.svg" height="20" alt=""> **VK Cloud**,
  <img src="frontend/public/icons/services/selectel.svg" height="20" alt=""> **Selectel** and
  <img src="frontend/public/icons/services/hetzner.svg" height="20" alt=""> **Hetzner Object Storage**: buckets and keys
  browsed as folders and files in the same explorer, written, copied, renamed, with SQL over them.
- <img src="frontend/public/icons/services/mail.svg" height="20" alt=""> **Email**, with a
  <img src="frontend/public/icons/services/gmail.svg" height="20" alt=""> **Gmail** card: folders, letters, writing and attachments
  over IMAP and SMTP.

A source type that speaks to several products is offered as a card per
product, each with its own logo and, where the product can be run here, a
server to start. A connection is added through a form generated from the
source's own schema, or by pasting a connection string, and is checked before
it is saved.

**Working with data**

- A catalog per connection, with filtering and search by name.
- A data grid with sorting, filters, inline editing, inserts and deletes,
  charts, and download of the current page or every row.
- A SQL editor with history, saved query documents, Explain, and explicit
  transactions.
- A table designer for columns, indexes and constraints; every change is
  shown as the statement it will run before anything is sent.
- References drawn by hand between columns, even across connections, and
  relationship diagrams in 2D and 3D.
- Copying rows and whole tables between connections, and loading files in.

**Running things**

- Pipelines of steps between connections, run on demand or on a schedule,
  with a history of runs.
- Dashboards fed by connection polls and by a small metrics agent installed on
  your machines.
- Managed services: start a database, broker or cache in a container from the
  card of its product, and back up and restore databases.
- Share links to a tab, with access requests.

**AI agent**

- A chat that can list, read and change your sources through tools, asking
  before every change by default. Works with several model providers; you
  bring your own API key, or reach Claude on Amazon Bedrock and Gemini on
  Vertex AI through your cloud account.

**Everywhere**

- One search over connections, their contents and everything the application
  keeps (`Ctrl + K`).
- A workspace of draggable panels and tabs, floating windows, and several
  light and dark themes.

## Stack

| Layer | Technology |
| --- | --- |
| Backend | Python 3.15, FastAPI, SQLModel over async SQLAlchemy, PostgreSQL, Alembic |
| Frontend | Vue 3, TypeScript, Quasar, Vite, TanStack Query, Pinia |
| API client | Generated from OpenAPI, so types run end to end |
| Tests | pytest, Vitest, Playwright |

## Getting started

### From Docker Hub

All it needs is Docker with Compose 2.24 or later, and no checkout. The setup on the website asks where
it runs — your computer, your company's network or a server on the internet —
and a few questions after that, and gives one `compose.yml` with the answers
in it. Put it in an empty folder and start it:

```bash
docker compose up -d
```

Open the address you gave (http://localhost:8000 on your own computer). The
first page asks for the setup code the backend wrote to its log
(`docker compose logs backend`), then for the administrator's email and
password. The keys and the database password are made on the first start and
kept in the `dataplayer_keys` volume; back it up with `dataplayer_app-db-data`.
`docker compose pull && docker compose up -d` updates it.
[docs/architecture/release.md](docs/architecture/release.md) has the rest.

The image is signed keylessly with [Cosign](https://github.com/sigstore/cosign):
an SBOM and provenance (`mode=max`) are attached at build time, and the release
workflow signs the pushed digest with its GitHub OIDC identity, recorded in
Sigstore's public transparency log. To verify the image you pulled:

```bash
cosign verify alaramus/dataplayer:latest \
  --certificate-identity-regexp '^https://github\.com/alaramus/dataplayer/\.github/workflows/release\.yml@refs/tags/v[0-9]+\.[0-9]+\.[0-9]+$' \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com
```

The identity is pinned to `release.yml` running on a release tag, because that
workflow runs only on tags `v*.*.*`. For one release the exact identity is
`https://github.com/alaramus/dataplayer/.github/workflows/release.yml@refs/tags/v<version>`.

### From a checkout

All it needs is Docker. From the repository root:

```bash
docker compose -f compose.setup.yml run --rm setup
docker compose up -d --build
```

The first command asks a few questions — what for, which preset, the
superuser's email and password, and, to run it, the address people open and
whether to allow managed services — and writes `.env`. Every secret is
generated; one already in `.env` is never replaced. Before writing it lists
every line it changes. Running it again later changes the mode or preset of
the same installation. The second command starts what `.env` now names, and
so does every later `docker compose` command.

| Preset | Starts | Adds |
| --- | --- | --- |
| `minimal` | db, the API, metrics and search-keeper | — |
| `standard` | and a Redis | sources' answers kept across restarts, for every process |
| `full` | and a local model | search by meaning; the model is downloaded on the first start |

With `full` the setup also asks which multilingual E5 model reads by meaning:
`small` (the default, about 0.5 GB), `base` (1.1 GB) or `large` (2.2 GB, slow
on a CPU). A larger one finds more and answers slower.

| | Run it (`prod`) | Develop it (`dev`) |
| --- | --- | --- |
| You need | Docker | Docker, [Bun](https://bun.sh) and Node.js |
| Interface | built into the image, on `APP_PORT` (8000) | Vite dev server on 5173, reloading on every edit |
| Data at the start | the first superuser only | sample databases, files and references |
| Default preset | `minimal` | `full` |

Last, it asks whether to send DataPlayer's log to a store you already run —
Elasticsearch, OpenSearch, Loki, ClickHouse, any HTTP endpoint or an S3 bucket.
A yes adds a small Vector container that reads the log files and sends them;
the application itself does not change.
[docs/architecture/log-shipping.md](docs/architecture/log-shipping.md) has the
retention policies, the ClickHouse table and how to check it.

Without a terminal, or with `--yes`, it asks nothing and takes its flags:
`--mode`, `--preset`, `--model`, `--superuser EMAIL`, `--enable-services` or
`--disable-services`, for an `https://` address `--https caddy` or
`--https own`, and `--ship-logs SINK` or `--no-ship-logs` with the `--log-…`
flags. They go after the service name:

```bash
docker compose -f compose.setup.yml run --rm setup python scripts/setup.py --mode prod --preset standard --yes
```

`python scripts/setup.py` does the same where Python is installed.

### Run it

Open the address the setup printed and sign in as the superuser; a generated
password is printed once and stays in `.env` as `FIRST_SUPERUSER_PASSWORD`.
The port speaks plain HTTP. Give the setup an `https://` address and it asks
who serves HTTPS: the bundled Caddy, which gets the certificate itself, or a
proxy you already run. [docs/deployment.md](docs/deployment.md) has both, with
nginx and Traefik examples. Back up the Docker volume
`dataplayer_app-db-data`; it holds everything DataPlayer keeps.

### Develop it

```bash
cd frontend && bun install && bun run dev
```

The interface is at http://localhost:5173, the API at http://localhost:8000
and its interactive docs at http://localhost:8000/docs. To fill the connections
panel with examples — the bundled PostgreSQL under several names, file storage
and Redis — run `bun run seed:connectors` from the repository root. Adminer,
Mailcatcher and the servers the tests and examples point at — Redis, SSH,
MySQL, MariaDB, ClickHouse, MongoDB, Greenmail, ZooKeeper, Kafka, RabbitMQ,
Cassandra, ScyllaDB, the RustFS S3 store, the BigQuery emulator, the two Docker daemons, a k3s Kubernetes cluster and the other products of those types: Valkey, KeyDB,
Dragonfly, Redpanda, Percona Server, Citus, ParadeDB, AlloyDB Omni and TiDB — start on
request: `docker compose --profile tools up -d`.

The backend cannot run natively on Windows: psycopg 3 in async mode is
incompatible with the event loop Python selects there. Use Docker.

## Working on it

Coding agents and people start in the same place:

- [AGENTS.md](AGENTS.md) — what the project is, where to read the rest,
  commands and traps. Read this before changing anything.
- [ENGINEERING.md](ENGINEERING.md) — how code is written here, and what
  enforces each rule.
- [docs/architecture/](docs/architecture/) — what exists in each area, the
  decisions behind it, and where it falls short.
- [docs/decisions/](docs/decisions/README.md) — the design history: why each
  decision was taken.

## License

DataPlayer is licensed under the [Apache License 2.0](LICENSE). It began from
the [FastAPI full-stack template](https://github.com/fastapi/full-stack-fastapi-template);
the little of that code that remains is used under the MIT License, as
[NOTICE](NOTICE) records.
