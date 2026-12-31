# Metrics

The store metrics are kept in, the process that collects them, who a series
belongs to, and what an agent sends. The screen that draws them is
[dashboards.md](dashboards.md); the agent is `dataplayer-monitor-agent`.

Decisions here: D126, D127, D128, D130, D554.

## D126. The metrics store is a TimescaleDB that belongs to the installation

Samples live in a TimescaleDB of their own, not in the application database.
Chunking, retention, compression and continuous aggregates are the extension's.

- **Not a connection.** One installation setting holds the address, with the
  credentials encrypted under the connector key (D4). No catalog, console, share
  or list of connections reaches it. A store owned as a superuser's connector
  would give that superuser every person's metrics (D34) and would break every
  dashboard when that connector or account went.
- **Set up on first entry by the administrator**, one of two ways: start the
  `timescaledb` template, whose create job writes the store setting instead of a
  connector, publishes no port and does not count against D86's ceiling; or
  connect an existing database, accepted when the check succeeds and the
  extension is installed or installable (D120). Anybody else is told an
  administrator has not set Dashboards up, and may ask them to (D554).
- **Its schema is not Alembic's.** Numbered migrations in the metrics module, a
  version table in the store, applied on connect and on start of the metrics
  process under an advisory lock. Continuous aggregates are created outside a
  transaction.
- **Retention is a policy, and a long range is read from rollups.** Raw points
  are kept 7 days and compressed after one; continuous aggregates hold a sum, a
  count, a minimum and a maximum per series over 5 minutes (35 days) and over an
  hour (400 days); process tables and restarts are kept 14 days, and what a host
  is — one row per agent and host, replaced as the agent sends it — until its
  agent's data is purged. History answers raw `[ts, value]` when the densest
  series fits and raw samples reach the start, and `[ts, avg, min, max]`
  otherwise, from the coarsest table that holds the start and divides the width.
  `history.py` holds the tiers and a test holds them to the store's policies.
- **Chosen from measured volume.** An agent reporting 62 series every 30 s writes
  114 thousand points a day: 12 MB raw, 0.8 MB compressed. A one-minute rollup of
  such an agent has half as many rows as its samples, so there is none.
- **A refresh reaching back past raw retention deletes the rollup of that time.**
  Policy windows are hours to three days, under raw retention, and raw retention
  is shortened by a migration of its own, after the backfill.
- **Removing the store** is the administrator's command with a warning that every
  person's samples go. A store started here is removed with its volume by the job
  that removes any service; a store somebody connected keeps its database, and
  the tables the migrations made in it are dropped. The setting goes first, so
  nothing prepares the schema again in between, and every widget naming a series
  is taken off its dashboard: a new store numbers series from one again, and an
  old id would draw another host. Process tables name an agent and a host, and
  stay.
- Agents and dashboards stay in the application database with their owners.

Known deviations:

- D83 does not hold for this one service. `ManagedService.purpose` says so, and
  every person-scoped query of the services module reads connections only.
- There is one store per installation.
- **The store's service row belongs to the administrator who started it.** Deleting
  that account deletes the row; the container keeps running and serving, but shows
  among the containers no row claims, where an administrator could remove it. Such
  a store is described and removed as a connected one: its tables are dropped and
  the container stays. The backend suite deletes every service row, so a
  development store is one of these after a test run.
- **A store that stops answering is found out when somebody asks.** The status
  says `unreachable`; nothing watches it in between.
- **A purge deletes from the rollups' own tables**, found through Timescale's
  catalog, because a view cannot be deleted from and a refresh does not reach that
  far back.
- **The rollups are built on raw points, not one on another**, so they work on
  releases older than hierarchical aggregates; the hourly policy reads three days
  of raw points every hour.
- **The first start after an upgrade backfills both rollups** while holding the
  migration lock; on a large store the first request waits for it.
- **A connected store that does not answer is removed all the same**: the setting
  goes, and the answer says its tables stayed in that database.
- **Migration 4 took out everything agents had written** when the format of
  `sys_monitor_agent` was dropped (D130), connections' series kept. A widget
  naming such a series says the series does not exist, and its owner removes it:
  the store's migration cannot reach the application database.

Spec: [Dashboards](../decisions/2026-09-13-dashboards-design.md)

## D554. Setting the store up is the administrator's, and anybody may ask

D549's line, applied to the store: a superuser manages accounts, the one
administrator manages the installation, and this store is the installation's.
Starting a service on the host, pointing every person's samples at a chosen
database, and removing the store with every sample in it are that
administrator's and nobody else's — start, connect, the usage window and
removal all answer `auth.not_administrator` to a superuser who is not the
administrator, and the status says `may_set_up` only for them.

Whoever else opens Dashboards with no store can ask instead. An ask is a
durable row — requester, state, when made and answered — on D61's shape, and
for its reasons: the administrator is told wherever they are working, through
a topic of this module per account (D18), and the ask is still there when
they sign in. The rest of the state machine follows D61 closely:

- One open ask per person (a partial unique index); asking again hands back
  the same row and tells nobody twice.
- Anybody but the administrator may ask, while there is no store or a start
  has failed. While a start runs there is nothing to ask for, and a store
  that exists but does not answer needs hands, not a first setup. The status
  states `may_request` and whether the caller already has an ask open, so no
  screen derives who may ask.
- There is no approve. Setting the store up is the answer, and writing the
  setting closes every open ask as `fulfilled` in the same transaction — on
  both ways up, because both write it through `save_store_setting`. The
  other answer is declining, from the setup screen beside the list of who is
  waiting, told to the asker without a reason (D61): their screen goes back
  to offering the ask, so they are not left asking into silence.
- The asker may withdraw their own ask while it waits. A closed ask never
  blocks asking again: the store can be taken away, and circumstances change.
- The list of who is waiting is the administrator's and empty for anybody
  else, as the list of access requests is empty for a non-owner (D61): the
  activity sheet reads it on every screen, and each ask is one entry in
  *Needs you* leading back to the setup screen where it is answered (D113),
  not a second answering form in the sheet.

Rejected: an ephemeral notification, lost whenever the administrator was
offline; and an approve button apart from setting the store up, which would
approve nothing and split one decision into two presses in two places.

Spec: [Setting the metrics store up is the administrator's, and anybody may ask](../decisions/2026-12-15-metrics-store-administrator-request-design.md)

## D127. Metrics are collected by one process of their own

A `metrics` service from the backend image receives UDP and polls connections. It
is one process, holding the port, the keys agents sign with, what it accepted
from each agent instance and the previous reading of every connection counter.
The web process reads the store and never writes points.

- Not inside the web application, although that is one process too (D124): its
  reloads and deploys would drop datagrams and counter state, the stream would
  share the event loop with every request, and a port bound in the lifespan would
  be one more thing scaling the web process out has to answer.
- It reads the store setting from the application database and waits while there
  is none.
- It publishes `METRICS_UDP_PORT` (9999/udp), joins `SERVICE_NETWORK` like
  every other container of this deployment, and joins each person's service
  network through the runtime to poll their services by container name (D127,
  D86).
- The receive loop never awaits; a bounded queue drops and counts. Points are
  written in batches.
- A datagram is checked before anything is written, and each refusal counted
  apart: its frame, its key id, its signature, its body and its freshness (D130).
- **It binds the port as it starts**, before any store exists, and keeps it when
  the store changes. A published UDP port nobody listened on for minutes left
  Docker Desktop forwarding an agent's datagrams nowhere until the container was
  recreated; what arrives without a store is counted and dropped.
- **Live points come from the store, not from this process.** A subscription to
  `metrics.points` names nothing: one monitor per watching user reads, every two
  seconds, the points written since the last round for every series that user may
  read, and the screen lays them onto the raw histories it holds. Arguments on the
  subscribe frame were the alternative, and would have changed the transport every
  topic shares (D18) for a stream an agent sends a few dozen series of every half
  minute. The collector marks a series seen a moment before its batch is written,
  so a series seen without a newer point is asked again until ten seconds have
  passed.
- **Connections are polled here too**, and only here: every connection whose owner
  switched reporting on and which is itself switched on, on the interval the owner
  chose (15 s to 5 min), with the owner's stored credentials and no pool, at most
  four at once and ten seconds each. A connection that cannot be read backs off
  the way health does (D19). A counter becomes a rate per second over the time
  between two polls, so its meaning does not change with the interval; the first
  poll after a start draws no rate.

Known deviations of the live points:

- **Points of series nobody is looking at are pushed too**, bounded by what the
  person's agents report.
- **A reconnect loses the points in between** until the widget reads its history
  again: on its interval, or on a reload when the interval is Off.
- **A bucketed history takes no live points**: a sample is not an average over a
  width. It is read again on the dashboard's interval.
- **The topic has a store handle of its own**, a second small pool in the web
  process, because topics are built before the lifespan builds anything else.

Known deviations:

- **Agent keys are held unsealed** in the process for the life of a store: a
  signature is checked with the key itself.
- **What was accepted is remembered in memory**, so a datagram sent again within
  ten minutes of being sent before the process started is written twice.
- **The process re-resolves every series every fifteen seconds.** A purge in the
  web process deletes series rows the process still holds ids of; points written
  under such an id in that window are lost. Re-resolving is an upsert per series
  per interval.
- **A batch that fails to write is dropped**, and counted in the log line the
  process writes every minute.

Spec: [Dashboards](../decisions/2026-09-13-dashboards-design.md)

## D128. A series belongs to a typed source, and access follows its owner

A source is an agent plus the host its datagram named, or a connection. The
identity of a series is `(source, metric, field, label)`. No host name is
invented for a connection: its series carry an empty host, and a screen names
them after the connection.

- **Whether a connection reports is its own capability**, `SupportsMetrics`, read
  off the driver like every other (D2, D13), with the layouts it declares.
  PostgreSQL, MySQL and Redis implement it; the file source does not, and switching it on
  answers 501.
- **Switching reporting on is the owner's decision alone**: it is this server
  polling their database. Anybody the connection is shared with sees whether it
  reports and reads its series.
- **Reporting is a row of the metrics module**, not a field of the connector: the
  connector knows nothing of dashboards.
- An agent's series are its owner's; a connection's series follow D33; a superuser
  is not special (D34).
- The agent key is issued by the server, stored hashed for lookup and encrypted
  for checking signatures and showing to the owner, and rotatable. It signs every
  datagram and never travels; a datagram names it by the first sixteen characters
  of its hash.
- The Sources window only names a new agent and lists what exists;
  registering it, showing its key and rotating it open a setup window of
  their own, headed by the key. A host name typed there — empty for the
  host's own — goes into any way of starting the agent that window
  offers, with the server's address and the key:
  - **Docker:** a downloadable Compose file for
    `alaramus/dataplayer-monitor-agent` — `compose.yml`, so `docker compose
    up -d` in the folder it was saved to starts it — with the host's
    `/proc`, `/sys` and `/` mounted read-only, its process and network
    namespaces and the Docker socket read-only. Its text is shown only on
    request. The window gives it in two steps: the file, then the
    `docker compose up -d` to run in the folder it was saved to.
  - **A local Linux binary:** `dpm-agent-linux-amd64` or
    `dpm-agent-linux-arm64`, downloaded from the agent repository's latest
    release — the two server architectures, and the only ones this way
    offers. Its three steps stand open together: choose an architecture,
    download `dpm-agent.env` and `dpm-agent.service` built for this key —
    the env carries the same `DPM_SERVER`, `DPM_KEY` and, when typed,
    `DPM_HOSTNAME` as the Compose file — and install commands naming the
    chosen binary: it to `/usr/local/bin/dpm-agent` (0755), the env to
    `/etc/dpm-agent.env` (0600) and the unit to
    `/etc/systemd/system/dpm-agent.service` (0644), then a daemon reload
    and `systemctl enable --now dpm-agent`. The unit the screen hands out
    is the agent repository's `deploy/dpm-agent.service`: the binary under
    a dynamic user, reading other users' process tables by ambient
    `CAP_SYS_PTRACE` and `CAP_DAC_READ_SEARCH` rather than as root.
  - **An OpenWrt router:** `dpm-agent-linux-<arch>` for arm64, arm, mips
    and mipsle — the aarch64 routers, the ARMv7 ones and the two MIPS
    flavours their systems-on-chip come in; amd64, which no router chip
    has, is not offered here — under procd, which is what OpenWrt starts
    services with. The window
    hands out the same `dpm-agent.env` and the agent repository's
    `deploy/openwrt/dpm-agent.init` as `dpm-agent.init`. Its three steps
    are the binary's: choose by the router's `uname -m`, download the env
    file and the init script, and commands that `scp` the three files to
    the router's `/tmp` and install them there with `cp` and `chmod` — a
    router has no `install` command — the binary to `/usr/bin/dpm-agent`
    (0755), the env to `/etc/dpm-agent.env` (0600) and the script to
    `/etc/init.d/dpm-agent` (0755), then enable and start it. The script
    parses the env file line by line into procd parameters and never
    sources it, so a quoted value is data a shell must not evaluate. No
    Docker socket there means the containers collector reports why once
    and the others go on, as everywhere.

Known deviations:

- **Deleting an agent keeps its samples** until retention removes them; purging is
  a separate command. Its series stay in the store, readable by nobody, because
  nobody owns the agent any more. The same holds for a deleted connection.
- **A connection's series stay readable after its reporting is switched off**, and
  after the connection itself is: they are history, not a source.
- **A grant taken away is noticed at the next read**, the way D33's is; points
  already on screen stay there until then.

Spec: [Dashboards](../decisions/2026-09-13-dashboards-design.md)

## D130. What an agent sends is DPMA/1, checked before it is read, and a restart is a new agent process

Agents are [`dataplayer-monitor-agent`](https://github.com/alaramus/dataplayer-monitor-agent),
and the contract is its
[`PROTOCOL.md`](https://github.com/alaramus/dataplayer-monitor-agent/blob/main/PROTOCOL.md): a
UDP datagram `DPMA/1 <kid> <signature>\n<body>`, standing alone under 1400 bytes,
whose body names the agent process, the host and its boot, a sequence number and
the moment it measured. `protocol.py` is the receiving half.

- **Checked in order before anything is written:** a DPMA/1 frame; a key id some
  agent holds; an HMAC-SHA256 over the body's bytes as received, compared in
  constant time and tried with every key the id names; a body that is the
  protocol; a time no more than ten minutes old or two ahead; a sequence number
  not yet accepted for that agent instance, remembered 1024 below the highest.
- **A body is refused whole** when one sample or row breaks the protocol. The
  agent checks each sample before it packs it; one that still arrives is a defect
  to see, not data to salvage.
- **Samples are written as they come.** Units, rates and labels are the agent's:
  rates are computed between its own readings on a monotonic clock, so the process
  keeps no counter state for agents. A process table sent in parts is the rows of
  every part at one moment; a `host` body is what the host is.
- **A restart is a new `agent.instance`**, at its `agent.started`, caused by the
  host when `host.boot` changed with it and by the agent otherwise. An instance
  that started earlier than the one known is an older process still sending, or a
  second agent under the same host name, and is not a restart. The newest instance
  of each host is kept in the store, so the process starting again does not take
  every agent for restarted.
- **Three restarts of one host within fifteen minutes are an attention item**
  (D115) for the agent's owner, counted by the server. It cannot be waved away and
  goes once the host stops restarting.

Rejected: keeping `sys_monitor_agent`'s format beside this one — two interpreters
and a store holding numbers that mean different things under similar names;
checking a signature against the stored hash — the hash would become the secret,
and it is stored in the clear.

Known deviations:

- **An agent reporting a host name another agent of the same key reports** is one
  host: its series mix, and only the later process counts for restarts.
- **Only agents are watched.** A database restarting behind a connection is not an
  item.

Spec: [Monitor agent protocol](../decisions/2026-09-14-monitor-agent-protocol-design.md)
