# Shipping the log to a store of yours

Date: 2026-12-04. Decision: D539. It adds a way out for what D184 writes and
changes nothing of how it is written.

## Why

D184 gave every process a log file of JSON lines and a panel for a superuser
to read it. An installation run by a team usually has a log store already,
and wants DataPlayer's entries beside everything else: searched with the rest,
alerted on, kept for as long as the team's policy says rather than as long as
five rotated files last.

## Decision

- A separate container ships the files; the application does not change. The
  application keeps one way of writing its log, tested once, and a store that
  is slow or down cannot slow a request.
- Vector, at a pinned version. It reads files with rotation and positions
  that survive a restart, and has a sink for each destination asked for, so
  nothing of DataPlayer's own is written for the transport.
- One common part and a file per destination, chosen by `LOG_SHIP_SINK`,
  rather than one file with every sink in it: Vector starts every sink it is
  given, and one destination is what an installation wants.
- Elasticsearch, OpenSearch, Loki, ClickHouse, HTTP with JSON and an S3
  archive. OpenSearch is a separate entry, through Vector's `opensearch` sink,
  because people look for it by that name.
- Retention is the store's: daily indexes for ILM and ISM, a TTL in
  ClickHouse, a lifecycle rule in S3. The shipper keeps nothing but its read
  positions.
- The setup asks, like any other choice that decides what `docker compose`
  starts: a `logs` profile beside the preset, off by default.

## Rejected

- **Writing to the store from the application** through a logging handler:
  every process would carry a client per destination, and a store that
  blocks would block the process.
- **Docker's logging drivers**: they ship standard output, which is text,
  not the JSON entries with their ref and request, and they are configured
  on the daemon rather than in this repository.
- **A buffer of the shipper's own on disk**: the rotated files already are
  one, and their size is a setting. What a longer outage costs is written
  down as a deviation instead.

## How it is checked

`vector validate` of the common part with each destination, components
built. By hand, before the decision was recorded: OpenSearch 3.10 received
every line on disk across rotated files, with the refs the Logs panel showed
and no secret of `.env`; a stop with lines written meanwhile, and a rotation
while stopped, lost and repeated nothing. ClickHouse received every line into
the table of `clickhouse.sql`, which opened in DataPlayer's grid. Loki,
Elasticsearch 9.5 and an HTTP receiver took entries as described; the
templates and policies were applied to both search stores. The setup's
question has unit tests.
