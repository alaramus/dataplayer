# Backend

How the application is divided, how it talks to the database, how secrets are
handled, and what the API is. Read this before adding a module, a route or a
migration. Who may reach a connection is [access.md](access.md) (D33, D34);
the server's log is [log-shipping.md](log-shipping.md) (D184).

Decisions here: D3, D4, D5, D124.

## What exists today

FastAPI, SQLModel over async SQLAlchemy, PostgreSQL, Alembic. A user signs in,
registers connections, checks them, browses their catalogs and reads rows.
Credentials are encrypted at rest and never leave the server. Every user owns a
personal directory, created with the user.

A connection is identified by its id and by nothing else. Names are a label the
user writes for themselves, and two connections of one owner may share one:
staging and production side by side is the normal case, not a mistake to prevent.
The unique constraint that used to sit on `(owner_id, name)` was never caught
anywhere either — a duplicate reached the client as a 500 out of psycopg — so
removing it took a failure mode with it (`b8c4d2e91a57`). Nothing may therefore
address a connection by name: the API takes ids, and a screen showing a list
shows the name but acts on the id.

```
backend/app/
├── adapters/            source types — see sources/README.md and each type's file
├── guide/               the user's guide as Markdown pages, and /guide — see D183
├── connectors/          user connections
│   ├── models.py        Connector, ConnectorGrant + API schemas
│   ├── crud.py          database access only, including access resolution
│   ├── service.py       option splitting, adapter construction
│   └── routes.py        CRUD, connection checks, a pasted DSN, grants
├── users/               users and authentication
│   ├── models.py        User, User* schemas, Token, NewPassword
│   ├── crud.py          database access only
│   ├── deps.py          CurrentUser, get_current_active_superuser
│   ├── tokens.py        password reset tokens
│   ├── storage.py       personal directory of a user
│   ├── preferences.py   what a user chose for themselves, and the defaults
│   │                    everyone who never chose gets
│   ├── bootstrap.py     init_db: creates the first superuser
│   ├── routes.py        /users
│   ├── auth_routes.py   /login, /password-recovery, /reset-password
│   └── private_routes.py
├── queries/             query documents and runs — see querying.md
│   ├── models.py        QueryDocument, EditorLayout + API schemas
│   ├── runs.py          ExecutionRun, StatementRun + API schemas
│   ├── content.py       the one place the query content key is used
│   ├── crud.py          database access only, including the Trash sweep
│   ├── execution.py     admission, the run task, restart recovery
│   ├── results.py       captured results, process-local and bounded
│   ├── topic.py         run state on the socket
│   ├── cleanup.py       the lifespan timer that empties Trash
│   └── routes.py        the library, one document, Trash, runs, results
├── system/              operational routes: readiness, cache health, test email,
│                        the server's log (D184)
├── metrics/             agents, the metrics store, collection and history —
│                        see dashboards.md
├── ai/                  the agent: models, keys, conversations, answers — see ai.md
├── pipeline_runner.py   the pipeline runner's process, `python -m app.pipeline_runner` (D538)
├── seed_database.py     dev tool: rebuilds the demo_lab PostgreSQL fixtures
├── seed_storage.py      dev tool: sample files into a personal directory
├── core/                depends on nothing else in the app
│   ├── access.py        the ordered scale of what a user may do
│   ├── crypto.py        AES-GCM, under the key each purpose names
│   ├── db.py            async engine, session, SessionDep, loop_factory
│   ├── schemas.py       Message, get_datetime_utc
│   ├── email.py         sending and templating
│   ├── config.py        settings
│   ├── logs.py          where each process logs, masking, refs (D184)
│   ├── failures.py      RecordFailures: the request named, a stray exception answered
│   └── security.py      passwords and JWT
├── api/main.py          router aggregation only
└── main.py              application assembly; the lifespan owns the store
```

## Two ways to start it, in three presets

`.env` decides what `docker compose` starts, so every command follows it
without flags: `COMPOSE_FILE` carries the mode, `COMPOSE_PROFILES` the preset.
`scripts/setup.py` writes both, and every secret where `.env` holds nothing or
`changethis`; a secret already there is never replaced, and the lines it
changes are listed before it writes. It runs from `compose.setup.yml` on a
stock Python image, because `compose.yml` cannot be read before `.env`
exists and the script needs nothing but the standard library. It writes and
starts nothing; `docker compose up -d --build` follows.

Every service built from the backend image reads `.env` whole (`env_file`),
so a setting written there reaches the application without being named in
`compose.yml` too; the `environment` list beside it still wins where it
computes a value — the database's address, a path inside the container, the
development mail server. Before, only the listed variables arrived, and some
forty settings in `.env` were silently left at their defaults.

- **`compose.yml,compose.override.yml`** — development: `fastapi dev`, sample
  data from `prestart-dev.sh`, the Docker socket, the interface from the Vite
  dev server. Adminer, Mailcatcher and the test Redis and SSH server are
  behind the `tools` profile, the E2E runner behind `e2e`; naming a service
  starts it as well.
- **`compose.yml,compose.prod.yml`** — running it for use: the image's own
  `fastapi run`, `prestart.sh` alone, the built interface served by the backend
  on `APP_PORT`, `restart: unless-stopped`, and no helpers. `FASTAPI_ENV` is
  unset, so a placeholder secret stops the start and the private routes do not
  exist. HTTPS in front of it is the `https` profile's Caddy or a proxy of the
  operator's own; [deployment.md](../deployment.md) says what either must do.

- **`minimal`** — no profile: `db`, `prestart`, the backend, `metrics` and
  `search-keeper`, the memory read cache, `EMBEDDINGS_URL` empty.
- **`standard`** — `cache`: the `redis-cache` service and
  `DATA_CACHE_BACKEND=redis` (D103). The backend's dependency on it is
  `required: false`, so `minimal` starts without it.
- **`full`** — `cache,meaning`: the `embedder` service and `EMBEDDINGS_URL`
  pointing at it (D220).

Beside any preset, the `logs` profile starts `log-shipper`, which sends the
log files to a store of the operator's own; the setup asks last, and
[log-shipping.md](log-shipping.md) has the rest (D539).

Managed services belong to no preset (D82, D86). Development mounts the socket
in the override; a running installation has `compose.services.yml` added to
`COMPOSE_FILE` by `--enable-services`. The setup's question defaults to yes
when the address people open is `localhost` or `127.0.0.1`, an installation
meant for the person at this machine, and to no for any other
address; an earlier answer of a running installation is kept as the default,
and an unattended run allows them only with the flag.

What development adds lives only in the override; `compose.prod.yml` adds
what running needs rather than undoing anything. `FRONTEND_HOST` reaches every
backend container, because e-mail links and the one CORS origin are made from
it; the setup moves it to the Vite origin and back when the mode changes.

## Changing the schema

The schema starts from one revision, the first release's baseline
(`3b0bfb0a733c_first_release.py`), and that file is not edited again. Every
change to a table, a column, an index or the rows the schema needs is a new
Alembic revision on top of the latest one, with an upgrade and a downgrade:
an installation reaches a new release by `alembic upgrade head`, which
prestart runs, never by being made again from nothing. A revision that
rewrites stored rows names its statement and has a test that runs it against
an old row. A model a revision touches is imported by `app/alembic/env.py`.

## API

```
POST   /api/v1/login/access-token
GET    /api/v1/utils/health-check/
GET    /api/v1/utils/cache-health/
GET    /api/v1/utils/server-info
GET    /api/v1/users/directory
GET    /api/v1/users/me/preferences
PATCH  /api/v1/users/me/preferences
GET    /api/v1/adapter-types/
POST   /api/v1/connectors/
GET    /api/v1/connectors/
GET    /api/v1/connectors/{connector_id}
PATCH  /api/v1/connectors/{connector_id}
DELETE /api/v1/connectors/{connector_id}
POST   /api/v1/connectors/{connector_id}/check
POST   /api/v1/connectors/check-draft
POST   /api/v1/connectors/describe-draft
POST   /api/v1/connectors/parse-url
POST   /api/v1/connectors/detect-connection-string
POST   /api/v1/connectors/server-key
GET    /api/v1/connectors/{connector_id}/catalog?refresh=false
GET    /api/v1/connectors/{connector_id}/features
GET    /api/v1/connectors/{connector_id}/relation-model
POST   /api/v1/connectors/{connector_id}/fetch?refresh=false
POST   /api/v1/connectors/{connector_id}/content
POST   /api/v1/connectors/{connector_id}/content/editor
PATCH  /api/v1/connectors/{connector_id}/content/editor
GET    /api/v1/connectors/content-files/{ticket}
POST   /api/v1/connectors/{connector_id}/downloads/page
POST   /api/v1/connectors/{connector_id}/downloads/export
GET    /api/v1/connectors/export-downloads/{ticket}
PATCH  /api/v1/connectors/{connector_id}/columns
POST   /api/v1/connectors/{connector_id}/actions
POST   /api/v1/connectors/{connector_id}/actions/{action_name}
POST   /api/v1/connectors/{connector_id}/actions/{action_name}/download
POST   /api/v1/connectors/{connector_id}/actions/{action_name}/file
GET    /api/v1/connectors/action-downloads/{ticket}
GET    /api/v1/connectors/{connector_id}/grants
PUT    /api/v1/connectors/{connector_id}/grants
DELETE /api/v1/connectors/{connector_id}/grants/{user_id}
POST   /api/v1/connectors/{connector_id}/references
GET    /api/v1/declared-references?connector_id=&node_id=
POST   /api/v1/declared-references
DELETE /api/v1/declared-references/{reference_id}
GET    /api/v1/ssh-keys/                 and the rest of /ssh-keys, see sources/ssh.md
WS     /api/v1/terminals                 one socket per terminal, see terminals.md
```

A declared reference is addressed on its own and not under a connection: it has
two ends and belongs to neither of them ([D106](sources/declared.md)).

After changing a route or a schema, regenerate the typed client:
`bash scripts/generate-client.sh`.

## Tests and the servers they need

The suite talks to real servers, and each one is named once, in
`tests/utils/services.py`: where its address comes from and the command that
starts it.

- **The suite has a database of its own.** It deletes every user and
  connection when it ends, so it runs in the application's database with
  `_test` after the name — `app_test` beside `app`, on the same server —
  chosen in `tests/utils/suite_database.py` before anything opens one, or in
  `TEST_DATABASE_URL`. A name that does not end in `_test` stops the run.
  `python -m app.prepare_test_database` creates it, migrates it and loads
  `demo_lab`; development's prestart and CI both run it.
- **That database's server is the base.** Without it nothing runs, so a run
  stops at once with one line saying how to start it, or how to make the
  database when the server answers and it is not there.
- **Every other server belongs to the tests of one piece** — Redis to the redis
  adapter and the shared cache, a TimescaleDB to the metrics store. A test gets
  the address from `require()`, and when nothing answers there it is skipped
  with the start command. Working on one piece never needs another piece's
  server, and `pytest tests/metrics` runs what it can with what is up.
- **CI passes `--require-services`.** A missing server then stops the run
  before any test: the full suite is the gate, and a pipeline green over
  skipped tests would pass a server it never had.
- A server's address has a default that works on a developer machine, and an
  environment variable CI sets (`TEST_REDIS_URL`, `TEST_METRICS_STORE_URL`).
- **A product card's server is local** (D377, D378). Valkey, TiDB and the rest
  are not in the workflow, so their entries say `local=True` and their tests
  are skipped without them even under `--require-services`.

A piece that needs a server of its own — MySQL for an adapter, say — adds an
entry to `SERVERS`, a service to `compose.override.yml` or its own compose file,
and the same service with its variable to the backend job of
`.github/workflows/ci.yml`. Forgetting the workflow is what
`--require-services` catches.

**Enforced:** `tests/test_services.py` fails when any test module other than the
registry reads the environment, so an address cannot be found around it; and it
checks the skip, the stopped run and the required mode against a real socket.
That a test reaches a server only through an address it got that way — rather
than a literal `localhost` — rests on review.

## Rehearsing the pipeline locally

Settings name `../.env`, so a run started from `backend/` reads whatever the
developer keeps there — `FASTAPI_ENV`, `SMTP_HOST`, `EMAILS_FROM_EMAIL` — and
silently fills gaps that CI, which has no such file, will not. Three pipelines
went red on variables a local run appeared to prove present.

The commonest of those is now a test rather than a procedure:
`tests/core/test_settings.py` fails locally when a setting with no default is
missing from the backend job of `.github/workflows/ci.yml` or from
`.env.example`. Checked by taking the
variable out again.

That leaves what a list of names cannot cover — a value CI sets to something
different, a service alias, a step order. Rehearse those from a checkout without
`.env`, on Linux:

```bash
git archive HEAD | tar -x -C /tmp/rehearsal
docker run --rm --network ci --network-alias … -w /repo/backend \
  ghcr.io/astral-sh/uv:bookworm-slim bash -c "uv sync --frozen && …"
```

## D3. The backend is fully asynchronous

`AsyncSession`, `async def` throughout, psycopg 3 in async mode. The application
is network-I/O bound by definition.

Two things follow, both of which have cost time: a blocking call inside a
handler stalls the whole event loop and must go through `run_in_threadpool`, and
anything holding connections belongs to the loop that created it. Both are in
the traps list in [AGENTS.md](../../AGENTS.md).

The application's own pool is small and shared by every request of the
process: `DATABASE_POOL_SIZE` plus `DATABASE_POOL_MAX_OVERFLOW`, one of them
held for good by the jobs relay's LISTEN. A request's session takes a
connection when it identifies the caller and would keep it to the end of the
request, so `resolve_source` hands it back (`release_connection`) before the
route waits on the source. The load test of 2026-12-05 found the cost of not
doing so: fifteen reads from a distant source emptied the pool, and every other
request, `/users/me` included, waited 30 seconds for it while the CPU idled. A
transaction that wrote is left open, because ending it belongs to its owner;
a route that writes and then reads a slow source holds its connection
throughout, so it should write after the read where it can.

Every authenticated request knew its caller by reading the user row: a fifth
of the CPU of `/users/me`. `app/users/known.py` keeps the row in the process
for up to 30 seconds and hands each request its own attached copy. Any write to
a user through a session of this process — a flush that touches one, a bulk
UPDATE or DELETE of users, text the session cannot read — drops the entry, so
blocking or deleting an account takes effect on its next request; a write from
another process waits out the 30 seconds. Like the declared-reference index,
this holds because the backend is one process (D124).

Spec: [The connector registry and the adapter contract](../decisions/2026-08-15-connector-registry-design.md)

## D4. Secrets are split by schema, not by hand

Fields declared as `SecretStr` go into the encrypted `Connector.secrets` blob;
everything else goes into the `config` jsonb column. No list of secret fields
exists anywhere, so a field cannot be forgotten. With a union of options the
split reads every variant — see D16 in [sources/connecting.md](sources/connecting.md).

`CONNECTOR_SECRET_KEY` is deliberately separate from `SECRET_KEY`: rotating the
latter only logs everyone out, rotating the former requires migrating stored
data.

Known deviation:

- **`.env` is in the git history.** It was tracked before being removed, so the
  values it held at the time are still recoverable from earlier commits. They are
  development placeholders, but a real deployment must not reuse them.

Spec: [The connector registry and the adapter contract](../decisions/2026-08-15-connector-registry-design.md)

## D5. Everything lives in feature modules, and dependencies point one way

The flat layer inherited from the template — `app/models.py`, `app/crud.py`,
`app/utils.py`, `app/api/deps.py`, `app/api/routes/` — is gone. `core` depends on
nothing else in the application, `users` depends on `core`, and `connectors` and
`adapters` depend on `core` and `users`. There are no arrows back.

That is why `init_db` lives in `app/users/bootstrap.py` rather than in
`core/db.py`: creating the first superuser is a users concern, and keeping it in
core would have made core import users.

Enforced by `uv run lint-imports`.

Spec: [Breaking the flat layer up into a users module](../decisions/2026-08-15-users-module-design.md)

## D124. The backend runs as one process

The image starts `fastapi run --workers 1`; development runs `fastapi dev`, one
reloading process. The count is written out because uvicorn takes it from
`WEB_CONCURRENCY` whenever the flag is absent.

Everything the lifespan builds belongs to the process that built it, and this is
what goes wrong the moment there is a second one:

| What | Decision | Under several processes |
| --- | --- | --- |
| Open transactions | D66 | a statement, Commit or Rollback reaching another process is answered 404 |
| Captured results | D64 | a page, a filter or a download reaching another process is "no longer available" |
| Runs being carried out | D64 | a cancel marks the run `cancelling` without reaching its task, and a query that ran to the end is recorded `cancelled` |
| Jobs being carried out | D81 | a cancel reaching another process is refused with 409 |
| Topics and health monitors | D18, D19 | probing is multiplied; a socket hears only what its own process found out or was told |
| Startup sweeps | D64, D81, D123 | a worker its supervisor restarts ends the live runs and jobs of the others as `interrupted`, marks their source-operation targets unknown and deletes the snapshot a running restore reads |
| Pools and the memory cache | D10, D31 | connections to a source multiply; entries and invalidation are not shared |
| Search answers in flight, shared cells, the search's backoff | D200 | a newer answer does not end an older one in another process; identical cells are asked twice; a dead server is asked again from each process |
| The words and matches of a search inside files | D200 (S7) | a request reaching another process reads `held: false` for a search that is running or held elsewhere |

The first two rows fail at random, by whichever process a request happens to
reach, and development — one process — never shows them. One process is
enough for what the application is: network-I/O bound and asynchronous
throughout (D3), with blocking work on threads.

Rejected: keeping four workers and recording the table as deviations. A
transaction that forgets itself depending on which process a statement reaches is
a broken feature, not a limitation to document. Rejected for now: making every row
multi-process — a shared channel for topics, routing a transaction or a result to
the process holding it, cancellation carried by the row, recovery run once per
deployment. Each is a design of its own, and D104 asks for a measured need before
Redis carries more than the read cache. Scaling out is therefore a design change
and not a setting: every row above is answered first.

**Enforced:** `tests/test_deployment.py` fails when the image names any count
but one, or a compose file names a count at all. Both were checked by putting
`--workers 4` back in the image and `WEB_CONCURRENCY` into a compose file.

Pipelines are not the backend's to run: the pipeline runner is a process of its
own, handed jobs through the rows and heard through `NOTIFY` (D538). It shares
none of the table's rows with the backend: no transaction, result, run or topic
of the backend's crosses into it.

Known deviation:

- **Nothing checks at runtime.** A deployment that replaces the command, or
  runs two containers behind one balancer, starts several processes and nothing
  notices. The test holds the files in this repository, not what somebody runs.

Spec: [The backend runs as one process](../decisions/2026-09-13-one-backend-process-design.md)

