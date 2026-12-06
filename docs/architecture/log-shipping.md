# The server's log, and shipping it to a store of yours

Read this before changing what the server writes down and who reads it (D184),
what leaves the machine of the application's log, how the shipper reads it, or
what the setup asks about it. The setup itself is
[backend.md](backend.md#two-ways-to-start-it-in-three-presets).

Decisions here: D539, D184.

## D539. A separate shipper reads the log files and sends them; the application does not change

- **The files are the hand-over.** Every process keeps writing
  `<process>.log` on `app-logs` as D184 has it, secrets already masked.
  `log-shipper`, a Vector container (`timberio/vector:0.63.0-alpine`) behind
  the `logs` profile, mounts that volume read-only and sends each line where
  `LOG_SHIP_SINK` says. It depends on no service of the application, and the
  application neither knows nor waits for it: a store that is down slows
  nothing and loses nothing while the files last.
- **One common part, one file per destination.** `deploy/vector/common.yaml`
  reads `/logs/*.log` and the rotated `/logs/*.log.*`, parses each line back
  into its entry and adds `instance` (`LOG_SHIP_INSTANCE`, by default
  `DATA_CACHE_DEPLOYMENT`) and `host` (`LOG_SHIP_HOST`, by default the
  shipper's own host name). `deploy/vector/sinks/<sink>.yaml` is the
  destination; the container is started with both. A line that is not JSON
  is sent with level `UNPARSED` rather than dropped.
- **Six destinations**, in this order in the setup's question:

  | `LOG_SHIP_SINK` | Writes | Retention |
  | --- | --- | --- |
  | `elasticsearch` | a daily index `<LOG_SHIP_TARGET>-YYYY.MM.DD` | an ILM policy |
  | `opensearch` | the same, through Vector's `opensearch` sink | an ISM policy |
  | `loki` | a JSON line per entry, labels `service_name`, `instance`, `process`, `level` | Loki's own |
  | `clickhouse` | rows of `LOG_SHIP_DATABASE.LOG_SHIP_TARGET`, made first | the table's TTL |
  | `http` | a POST of a JSON array of entries, `Authorization: Bearer <LOG_SHIP_TOKEN>` | the receiver's |
  | `s3` | gzipped JSON lines under `dataplayer/<instance>/YYYY/MM/DD/` in bucket `LOG_SHIP_TARGET` | a lifecycle rule |

  The day of an index, a key and a Loki entry is the entry's own `time`, not
  the moment it was sent.
- **Read positions survive a restart.** They live in `data_dir` on the
  `log-shipper-data` volume, and every sink turns on end-to-end
  acknowledgements, so a position moves only once the store has taken the
  entry. A file renamed by rotation is known by its first line (Vector's
  checksum fingerprint) and finished from where it stood. Elasticsearch and
  OpenSearch get the entry's hash as the document id, so a batch sent again
  after a crash overwrites itself.
- **Secrets reach the configuration through the environment alone.**
  `LOG_SHIP_PASSWORD` and `LOG_SHIP_TOKEN` are in `.env`, never in a file of
  `deploy/vector/`. Vector 0.57 switched interpolation off by default;
  compose sets `VECTOR_DANGEROUSLY_ALLOW_ENV_VAR_INTERPOLATION=true`, safe
  since 0.62 because a substituted value is a string and cannot add a key.
- **TLS**: an `https://` address is verified against the system's CAs. A CA of
  one's own is a file put into `deploy/vector/certs/` (git keeps none) and
  named by `LOG_SHIP_CA_FILE`; it is trusted besides the system's.
- **The setup asks**, after everything else, whether to send the log to an
  outside store (no by default, the current answer on a rerun); if so where
  to, the address, the index prefix, table or bucket where the destination has
  one, the user (or access key id) and password (or secret key), or the
  token for `http`, and a CA file. It adds `logs` to `COMPOSE_PROFILES` beside
  the preset. A secret typed is written; Enter keeps the one in `.env`.
  Unattended, the flags are `--ship-logs SINK` or `--no-ship-logs`,
  `--log-endpoint`, `--log-target`, `--log-database`, `--log-region`,
  `--log-user` and `--log-ca-file`, and the secret comes from the variable
  `LOG_SHIP_PASSWORD` or `LOG_SHIP_TOKEN` of the setup's own environment,
  never a flag. A shipper switched on with nowhere to send is not written.
- **The release carries the same files** inside its compose file, as
  `configs:` written by `scripts/release-configs.py`, and the website's setup
  asks for the store (D544).

Known deviations:

- **The files are the only buffer.** Each process keeps
  `LOG_FILE_MAX_BYTES × LOG_FILE_COUNT` (50 MB by default); a busy backend
  writes that in a few days. A store away longer than that loses the oldest
  entries to rotation before they are sent. Raise `LOG_FILE_COUNT` where an
  outage may last.
- **Only Elasticsearch and OpenSearch are idempotent.** After a crash of the
  shipper itself (not a stop), the other destinations may receive the last
  unacknowledged batch twice.
- **The default `host` is the shipper container's name**, which changes when
  the container is recreated. Set `LOG_SHIP_HOST` to the machine's name.
- **Switching destination does not send the history again.** Read positions
  belong to the files, not to the destination; the new store receives what is
  written from then on.

Spec: [Shipping the log to a store of yours](../decisions/2026-12-04-log-shipping-design.md)

## D184. The server writes down what went wrong, whole, and a superuser reads it

The log was standard output alone, gone with every rebuild of the container;
the one `basicConfig` that set its level ran as a side effect of importing the
mail module. Worse, a source failure the driver could not name became "Query
failed" and nothing else: the exception was dropped with `from None` and
written nowhere, so neither the person nor anybody else could learn why.

- **One configuration per process**, `core.logs.configure`, called before the
  application is built, by the metrics collector, by the search keeper (D214)
  and by the pipeline runner (D538). `GET /logs/` lists the processes, and the
  panel's filter is built from that list. Standard output keeps its text; with `LOG_DIR` set, each process also
  writes `<process>.log` as JSON lines, rotated by size (`LOG_FILE_MAX_BYTES`,
  `LOG_FILE_COUNT`). Compose puts every process's file on the `app-logs`
  volume, so a rebuild keeps them, and bounds every container's standard output
  with Docker's `json-file` driver (`DOCKER_LOG_MAX_SIZE`,
  `DOCKER_LOG_MAX_FILE`, defaulting to `10m` and `3`).
  Uvicorn's own loggers are taken over, so requests and tracebacks reach the
  file. The health check Docker asks every ten seconds, and the panel reading
  the log every three while it follows it, are not written down.
- **Nothing written carries a secret.** Both formats pass `redact`: a password
  in an address, `password=`, `token=`, `ticket=`, `api_key=` in any spelling
  and a bearer token are replaced by `***`.
- **A failure nobody expected is written whole and answered with a ref.**
  `record_failure` logs it at ERROR with its traceback and a six-character ref,
  and the sentence the person sees ends in `· ref K7Q3PD`. That covers an
  exception reaching `RecordFailures` (a 500 that now carries CORS headers and
  a sentence), a driver failure `classify` and the Redis and SSH reducers
  cannot name, a job that raised, a query run that broke and an agent or quick
  chat answer no sentence explains. An expected failure — a refused password,
  an unreachable host, a server refusing a command — is an answer about the
  source and gets no ref. One that says the source is down is written at INFO:
  a connection whose server is off is a normal state, shown by its red dot, and
  not the server's fault. A driver that logs every attempt of its retry loop
  (aiormq, the Cassandra driver, kazoo) is silenced, since its failure is
  reduced and logged once; a name lookup uvloop finishes after the connect that
  wanted it was cancelled, which asyncio reports as "Future exception was never
  retrieved", is lowered to one INFO line by `AbandonedAttemptIsInfo` in every
  process.
- **Private text stays out.** A query run and an agent's answer are logged by
  type and frames only (`private=True`): the statement somebody ran and what a
  provider echoed back of a conversation are theirs, not the operator's.
- **Every entry names its request**, method and path without the query string,
  through a context variable `RecordFailures` sets. Uvicorn's own access line
  drops it too: the words of a search travel there (D63), and so does a
  download ticket.
- **The panel is a superuser's.** `GET /logs/` reads the files newest first
  across rotation, filtered by level, process and words, at most 500 entries and
  32 MB read per process per request; `before` pages back and `after` follows.
  **Logs** stands on the rail beside Services, Terminals and Queries for a
  superuser only (a block marked `superuserOnly`), and opens in the panel at the
  foot of the screen (D143).

Known deviations:

- **The prestart container writes to standard output alone.** It runs once per
  start and its failures stop the stack, where `docker compose logs prestart`
  shows them.
- **An access line is written at INFO whatever it answered.** The panel colours
  a 4xx and a 5xx by their status instead of by their level.
- **The reloading parent of `fastapi dev` is not configured.** It only watches
  files; what it says stays on standard output.
- **A ref is not stored with the entity it concerns.** It lives in the sentence
  and in the log, so a log rotated away takes the detail with it, unless the
  files are shipped to a store of the operator's own (D539).

Spec: [The server's log](../decisions/2026-09-28-server-log-design.md)

## Turning it on, changing it, turning it off

```bash
docker compose -f compose.setup.yml run --rm setup   # answer yes to the log question
docker compose up -d
docker compose logs -f log-shipper                    # "Healthcheck passed", then files found
```

Running the setup again offers the current answers. A no takes `logs` out of
`COMPOSE_PROFILES` and keeps the `LOG_SHIP_*` settings for the next yes;
Compose leaves a running service alone once its profile is gone, so stop it:
`docker compose stop log-shipper`. To send the files from the start again,
for example into a new store, remove the read positions:

```bash
docker compose rm -sf log-shipper
docker volume rm dataplayer_log-shipper-data
docker compose up -d
```

A store on the same machine is `host.docker.internal` from the shipper, not
`localhost`. A store in this compose project is its service name.

## Checking that it works

1. `docker compose logs log-shipper`: no `ERROR`, `Healthcheck passed`.
2. Count what arrived against the lines on disk:
   `docker compose exec backend sh -c 'cat /app/logs/*.log* | wc -l'`.
3. Find a ref a person was shown (`· ref K7Q3PD`, or the Logs panel) in the
   store: `ref:K7Q3PD` in Elasticsearch or OpenSearch,
   `{service_name="dataplayer"} | json | ref="K7Q3PD"` in Loki,
   `WHERE ref = 'K7Q3PD'` in ClickHouse.
4. `docker compose restart log-shipper` and count again: the same number.

## Elasticsearch and OpenSearch

The shipper sends to `<LOG_SHIP_TARGET>-YYYY.MM.DD`; without a template the
store guesses the mapping. Install the policy and then the template before the
first start. `deploy/vector/elasticsearch-template.json` and
`opensearch-template.json` map `time` as `date_nanos`, `instance`, `host`,
`process`, `level`, `logger`, `ref` and `request` as keywords, `message` and
`exception` as text; they match `dataplayer-logs-*`, so change the pattern for
another prefix.

Elasticsearch, kept 30 days (a daily index without rollover is deleted 30 days
after it was made):

```bash
curl -XPUT "$ES/_ilm/policy/dataplayer-logs" -H 'Content-Type: application/json' -d '
{"policy": {"phases": {
  "hot": {"actions": {}},
  "delete": {"min_age": "30d", "actions": {"delete": {}}}
}}}'
curl -XPUT "$ES/_index_template/dataplayer-logs" -H 'Content-Type: application/json' \
  --data-binary @deploy/vector/elasticsearch-template.json
```

OpenSearch, the same; the policy attaches itself to every new index of the
pattern:

```bash
curl -XPUT "$OS/_plugins/_ism/policies/dataplayer-logs" -H 'Content-Type: application/json' -d '
{"policy": {
  "description": "DataPlayer log entries: kept 30 days",
  "default_state": "hot",
  "states": [
    {"name": "hot", "actions": [],
     "transitions": [{"state_name": "delete", "conditions": {"min_index_age": "30d"}}]},
    {"name": "delete", "actions": [{"delete": {}}], "transitions": []}
  ],
  "ism_template": [{"index_patterns": ["dataplayer-logs-*"], "priority": 100}]
}}'
curl -XPUT "$OS/_index_template/dataplayer-logs" -H 'Content-Type: application/json' \
  --data-binary @deploy/vector/opensearch-template.json
```

The user needs to write to `dataplayer-logs-*` and create indexes there. For
an Elasticsearch API key instead of a user, replace the `auth` block of
`sinks/elasticsearch.yaml` with `request.headers.Authorization: "ApiKey ${LOG_SHIP_TOKEN}"`.

## ClickHouse

Vector does not make the table. `deploy/vector/clickhouse.sql` does: a
`MergeTree` partitioned by day, ordered by `(instance, process, time)`,
`time` as `DateTime64(6, 'UTC')`, `instance`, `host`, `process`, `level` and
`logger` as `LowCardinality(String)`, `message` and `exception` compressed
with ZSTD, `ref` and `request` empty when the entry has none, a bloom filter
on `ref`, and `TTL 30 DAY` dropping whole days. Rename the database and table
to `LOG_SHIP_DATABASE` and `LOG_SHIP_TARGET`, set the TTL, and run it before
the first start:

```bash
clickhouse-client --multiquery < deploy/vector/clickhouse.sql
```

The user needs `INSERT` on the table. A field a later version adds is skipped
(`skip_unknown_fields`) until a column is added for it. The table opens in
DataPlayer itself through a ClickHouse connection.

## Loki, HTTP and S3

- **Loki**: `LOG_SHIP_ENDPOINT` is the base address, `http://loki:3100`; the
  user and password are basic authentication, as Grafana Cloud's are. A
  tenant of one's own goes into `sinks/loki.yaml` as `tenant_id`.
- **HTTP**: the address is the full URL the entries are POSTed to, a JSON
  array per batch.
- **S3**: `LOG_SHIP_ENDPOINT` is the store's address
  (`https://s3.eu-central-1.amazonaws.com`, a MinIO or RustFS address),
  `LOG_SHIP_REGION` its region, the user and password the access key id and
  secret access key. Buckets are named in the path, as stores other than AWS
  expect. An object is written every five minutes or 10 MB.
