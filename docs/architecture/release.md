# The release on Docker Hub

Read this before changing what somebody without a checkout downloads and
starts, the image it pulls, where its keys come from, or how an installation
with no account gets its administrator. Running from a checkout, with the
setup writing `.env`, is [backend.md](backend.md) and
[deployment.md](../deployment.md).

Decisions here: D544, D545, D546, D553.

## D544. A release is one image and one compose file that needs nothing else

- **One image, `alaramus/dataplayer`**, built from `backend/Dockerfile`: the
  API with the built interface, and the same image runs `keys`, `prestart`,
  `metrics`, `search-keeper` and `pipeline-runner` with their own commands.
  Pushing a tag `v1.2.3` publishes `1.2.3` and `latest` for amd64 and arm64
  (`.github/workflows/release.yml`).
- **The image is `python:3.15-slim` with only `/app` built elsewhere.** A
  stage on the same tag runs `uv sync --no-dev` and the final stage copies
  `.venv` and `backend/`: no compiler, no uv, no dev group (the tests and
  linters run from a checkout). Every dependency installs from a wheel for
  both architectures, and the wheels bring their own libraries; outside them
  nothing but glibc, libstdc++, zlib and asyncssh's `libnettle` is loaded,
  all in slim. `curl` stays for the health check of every compose file,
  copies already downloaded included. `.pyc` stay: six processes would
  otherwise compile at every start. From 1.0.0's full `python:3.14` this took
  amd64 from 717 MB to 274 MB compressed and arm64 from 695 MB to 268 MB;
  pyarrow and duckdb are now the largest parts.
- **Docker Hub is where it is pulled from; `ghcr.io/alaramus/dataplayer` is a
  copy.** The one build is pushed to both, so the digests are the same. The
  copy is what the repository's Packages shows, through the image's
  `org.opencontainers.image.source` label, and a second address when Docker
  Hub refuses anonymous pulls: `DATAPLAYER_IMAGE` in `.env` names it. The
  release file and the website's setup name Docker Hub alone. Pushed by the
  workflow's own token from a public repository, the package was public from
  its first push (1.0.0); nothing was switched by hand.
- **The build is attested and its digest signed.** An SBOM and provenance at
  `mode=max` are attached by the build, and the workflow signs the pushed
  digest in both registries keylessly with Cosign (`id-token: write`). The
  signature lands in Sigstore's public transparency log; README.md shows the
  `cosign verify` pinned to `release.yml` on a release tag.
- **`release/compose.yml` is the template of the file people get.** It pulls
  the image and builds nothing, requires no variable (no `:?`), and starts on
  `docker compose up -d` alone at `http://localhost:8000`. It names `latest`:
  `docker compose pull` is the update, and a plain restart pulls nothing. The
  workflow attaches it as it is to the GitHub release.
- **The website's setup asks one question at a time and gives one file.**
  Where it runs — one's own computer or a company network, a server on the
  internet, or a checkout to work on the code — then the address,
  `http://localhost:8000` already written for the first; who serves HTTPS, unless
  the address is plain http; then search by meaning and, with it, the E5
  model's size; the cache and managed services. Each is answered already:
  the small model, the cache off, managed services on
  everywhere but a server open to the internet, since the socket gives away
  the host and a trusted network is where that is acceptable. Changing the
  place resets that one. A plain http address publishes its own port, 80
  when it names none; behind Caddy or a proxy of one's own the port is
  published on 127.0.0.1 alone, so nothing goes around the proxy. It fills
  the answers into
  its copy of the template (`npm run sync-guide` copies it) by replacing
  fixed pieces — the address default, the published port, the three `profiles:`
  lines, the embedder's address and model, the cache's backend, the socket line,
  `SERVICES_ENABLED`, `DEPLOYMENT_PLACE` with the `updater` service cut out for
  the internet — and the site's build fails when the template has lost
  one. Nothing typed leaves the page.
- **A `.env` beside the file still works** for whoever edits by hand: every
  piece the setup fills is also a variable (`DATAPLAYER_HOST`, `APP_PORT`,
  `COMPOSE_PROFILES`, `EMBEDDINGS_URL`, `DATA_CACHE_BACKEND`,
  `SERVICES_ENABLED`, SMTP). The services of the image read that `.env` whole,
  so any other setting can be kept there too; the file's own list wins where
  it fixes a value (`KEYS_DIR`, `DATABASE_URL`, the paths).
- **The cache is `redis-cache` under the `cache` profile** with
  `DATA_CACHE_BACKEND=redis`: D31's read cache of what sources answered —
  catalogs and pages of rows — kept in Redis, so a distant or slow source is
  not asked again after the backend restarts, and every process reads the
  same answers (D102). Redis keeps nothing on disk; its password comes from
  the keys volume (D545). Without the profile the cache is the backend's
  memory.
- **The log shipper travels inside the file.** `log-shipper` under the
  `logs` profile reads D539's configuration from the file's own `configs:`,
  written from `deploy/vector` by `scripts/release-configs.py`; a test fails
  while the copy differs. `LOG_SHIP_SINK` picks the store's config. The
  setup's last questions are the store and how it is reached; it keeps only
  that store's config, and cuts the service, its volume and the configs when
  the log stays here. A password typed there is written into the file, which
  says so in its head and on the page; left empty, the line says where to
  write it. A root certificate pasted for a store signed by the network's
  own authority becomes a config `vector-ca`, mounted at
  `/etc/vector/ca.pem` and named by `LOG_SHIP_CA_FILE`.
- **Less than a checkout offers, on purpose.** Managed services are a socket
  line, commented in the template, plus `SERVICES_ENABLED=true`. Whoever
  needs more runs from a checkout.
- **Caddy needs no file**: `caddy reverse-proxy --from $DATAPLAYER_HOST`.

Checked by `backend/tests/test_deployment.py`: no service builds, the six
services of the image share one tag, no variable is required, the shipper's
configs equal `deploy/vector`.

Spec: [DataPlayer from Docker Hub](../decisions/2026-12-05-docker-hub-release-design.md)

## D545. The release makes its own keys once and keeps them in a volume

- **The `keys` service runs `python -m app.keys /keys` before anything else**
  and writes whatever is missing of `SECRET_KEY`, `CONNECTOR_SECRET_KEY`,
  `QUERY_CONTENT_KEY`, `AI_CONTENT_KEY`, `POSTGRES_PASSWORD`,
  `DATA_CACHE_SECRET_KEY` and `DATA_CACHE_REDIS_PASSWORD`, one file each
  on the `keys` volume. The cache's two are made whether or not the cache
  runs, so switching it on later needs nothing. A file already there is never replaced: a new
  `CONNECTOR_SECRET_KEY` would make every stored connection password
  unreadable. Written under a temporary name and renamed, so an interrupted
  start leaves no empty key.
- **Settings read the folder as pydantic's secrets directory** when
  `KEYS_DIR` names one: a file named after a setting is its value, and the
  environment still wins, so a key set in `.env` overrides the file.
- **The database password is a setting of its own, `POSTGRES_PASSWORD`**,
  filled into `DATABASE_URL` only when that address names no password. The
  release's address is `postgresql://postgres@db:5432/app`; PostgreSQL reads
  the same file through `POSTGRES_PASSWORD_FILE`. That file is 0644 because
  the database image reads it as its own user; the others are 0600.
  `DATA_CACHE_REDIS_PASSWORD` is filled into `DATA_CACHE_REDIS_URL` the same
  way; `redis-cache` reads the file for `--requirepass`.
- **No key ever appears in the compose file or on the website.** A key
  published there would be every installation's key.
- The volume is backed up with `app-db-data`; the compose file's head says so.

Spec: [DataPlayer from Docker Hub](../decisions/2026-12-05-docker-hub-release-design.md)

## D546. An installation with no account is claimed in the browser with a code from its log

- **`FIRST_SUPERUSER` and `FIRST_SUPERUSER_PASSWORD` are optional**, set
  together or not at all. With them, prestart makes the superuser as before
  and nothing below happens; development and scripted installs keep them.
- **Without them, a backend that starts with no user makes a setup code**
  (`users/first_admin.py`): twelve characters of an alphabet without `0`, `O`,
  `1`, `I`, in three groups, sixty bits. It is written to the log on lines of
  its own, in no words D184's masking reads as a secret. Held in memory: the
  backend is one process (D124), and a restart writes a new code.
- **`GET /setup/` says whether the installation waits**; the sign-in page asks
  and goes to `/setup` when it does. **`POST /setup/`** takes the code, an
  email, a password and an optional name, makes a superuser and answers with
  a token, so the person is signed in at once. Under one lock: a second claim
  meets `setup.done` (409), a wrong code `setup.wrong_code` (403). Case,
  spaces and dashes in the code do not matter.
- **The code, not "whoever comes first".** A server reachable from the
  internet before anybody claimed it would otherwise belong to whoever found
  it first; reading the log proves access to the machine.
- Everything else an administrator sets — SMTP aside, which is still the
  environment's — is set in the interface afterwards.

Spec: [DataPlayer from Docker Hub](../decisions/2026-12-05-docker-hub-release-design.md)

## D553. A local installation updates itself from Administration; an internet one is told to update by hand

- **An `updater` service, always in the local file.** The same image runs
  `python -m app.updater`, a long-lived worker in the manner of D538's
  pipeline runner — not a one-shot like `prestart`. It alone holds the
  Docker socket and a read-write mount of the folder the compose file sits
  in; the backend holds neither for this. It is independent of
  `SERVICES_ENABLED` (D82): that switch gates the backend's engine for
  managed services, this one gates nothing in the backend at all, and a
  local installation that never starts a service still updates.
- **The offer is the one administrator's** (D549), in Administration's own
  Update section beside Users and Server settings: the current version, a
  check, and one button. The version is baked into the image at build
  (`DATAPLAYER_IMAGE_VERSION`,
  from the release tag), because before this nothing running could say
  which version it was. The administrator is the person who claimed the
  installation from the machine (D546) — the same proof its recovery asks
  for (D549) — so the button and the host belong to the same hands.
- **Where the installation runs decides, and the setup already asks.**
  `DEPLOYMENT_PLACE` — `local`, `internet` or `checkout`, a *shown* setting
  (D548) the compose file writes — is filled from the setup's existing
  question, so nobody answers anything new to get updates. The template
  defaults to `local`, being the localhost file. For the internet the
  generated file has no `updater` service at all, like the log shipper cut
  when logs stay local, and the screen shows why instead of hiding: it
  says updating from the interface is off because the server is reachable
  from the internet, and gives the command to run on the host. A checkout
  gets its own sentence: there is no image to pull.
- **Pressing the button writes a job, the updater carries it.** The route
  re-resolves the newest release (asked of the GitHub release D544 already
  publishes to — never a version a client named), refuses a place that is
  not local with the same reason the screen shows, and writes an
  `installation.update` job, `process = "updater"`, one at a time. Progress
  is the job's named steps (D81, D95); the row survives the backend's own
  replacement, which is the point of another process carrying it.
- **The updater recreates the stack from inspect, in dependency order:**
  pull and digest-pin the new image, move a `DATAPLAYER_VERSION` pin in
  the folder's `.env` so a later manual `compose up` does not reinstall
  the old version, run `keys` and `prestart` to completion (a failed
  migration stops there, the old version still serving), recreate the
  backend and wait for its health check, recreate `metrics`,
  `search-keeper` and `pipeline-runner`, then start its own replacement
  from the new image and remove its old container — the job already
  settled by then. An unhealthy new backend rolls the same steps back to
  the image references recorded before the pull.
- **No image is ever named by a client, and no signature is checked** —
  the deviation D86 already carries, now also here: the repository is the
  one release repository (or its GHCR copy), the version is the newest
  release's, and the digest is pinned at the pull.

Known deviations:

- Checking asks GitHub, so an installation running a differently named
  image is told the check is unavailable rather than offered an update it
  could not pull.
- An update does not apply a new compose *file*: recreation preserves the
  running configuration, including answers the setup baked in, so a
  release that changes the file reaches an installation when its
  administrator re-downloads it. The `.env` pin still moves.
- Rollback restores code, not data: a migration that ran is not undone,
  says the confirmation before the button is pressed.
- Stop is honoured before anything was replaced and ignored after: a
  half-recreated stack is worse than a finished update.

Spec: [Updating the application from the interface](../decisions/2026-12-14-self-update-design.md)
