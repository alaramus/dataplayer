# Pipelines reading topics

A link that reads a topic on from where it stopped, the table it may make and
key, the latest per key kept as keys, and a pipeline following its topics.
Pipelines themselves are [pipelines.md](pipelines.md).

Decisions here: D312, D313, D314, D315.

## D312. A link reads a topic on from where it stopped, by a group of its own

- **Add new messages to a table** (`rows_since_last`, `connectors/paste/since.py`)
  is a kind only a link may be: it sits in the registry's `LINK_ONLY`, which
  `open_kinds` and a pipeline's offers ask and Paste in the catalog never
  does. It writes as Add rows does, its columns paired in the same window,
  and makes nothing.
- **It reads through `SupportsReadingOn`** (`adapters/reading_on.py`): whether
  a node can be read on, the span still unread for a named reader, a block of
  it as rows of the paired columns, and the bookmark kept after the block.
  Kafka implements it for a topic, not for its own topics (D305); the kind
  asks the capability, never the type.
- **In a pipeline, a node read on is offered no other row kind**: Add rows,
  Create a table and Save as CSV are left out of its offers and of the hint,
  since each would read it whole at every run. A link of those kinds drawn
  before stays and runs. Paste in the catalog keeps them.
- **One reader a link**, named by the server as `dataplayer-link-<link id>`
  (`reader_of`), sent with every read and save as `readers` and shown in the
  panel. For Kafka it is a consumer group, so a link's lag is read on the
  catalog's groups level.
- **The step always runs as a transfer** on the transfers' slots. It draws a
  line at each part's end when it starts, reads up to it in blocks of 5,000
  (D43), writes each block in one transaction and then keeps its bookmark.
  The bookmark is kept after every block, an empty one too, so a run with
  nothing new still writes it.
- **The link's `start`**, the panel's "First run reads", is where a reader
  with no bookmark starts: `earliest`, everything the source keeps, or
  `latest`, its end at the first run. Once a bookmark is kept it changes
  nothing; to read again the group's positions are moved (D309).
- **The step's sentence** counts what it added, says "Nothing new since the
  last run", says when no position was kept and where reading started, and
  counts what the source deleted before it was read.
- **Kafka's reader** assigns partitions and never subscribes, so the group
  has no members and no rebalance runs. Positions are read and written by
  the admin client; a position behind a partition's start counts the gap as
  lost, one past its end (the topic made again) reads it from its start, and
  a partition added since is read from its start.

Known deviations:

- **At least once**: a failure or a Stop between writing a block and keeping
  its bookmark writes that block again at the next run.
- **Kafka forgets a group's positions** a week after they were last written
  (`offsets.retention.minutes`); a link run less often starts again as its
  start says, and its sentence says no position was kept.
- **"Only new messages" counts from the first run**, not from when the link
  was drawn.
- **A link's group is not deleted with it**: Kafka forgets it by itself.

Spec: [A topic read by a pipeline's link, only what is new](../decisions/2026-11-08-pipeline-topic-reading-design.md)

## D313. A link reading on may make its table, and key it so each message arrives once

- **Add new messages to a new table** (`rows_since_last_new`) is D312's
  second link-only kind, as Create a table stands beside Add rows: drawn to a
  place, the window is Create a table's; drawn to a table, D312's kind is the
  one that answers. What it makes is a row of its card (D178), published at
  every run, made or found.
- **The group's position decides.** With none kept the table is made, a
  name already taken failing the step, and the bookmark is kept at once where
  reading starts, so a later failure leaves the next run adding to the table
  rather than meeting its own name. A failure before that takes the table
  back (`SupportsDropCreated`). With a position kept the table is found by
  its name in the place and added to; one that is gone fails the step with
  "{name} is no longer there; to read everything again, draw the link
  again", and is not made again: a new link is a new reader.
- **Each message once where the destination can promise it.** The source
  names the columns that name one of its rows (`SupportsReadingOn.row_key`):
  a topic's partition and offset, a Binance symbol's trade id or candle open
  time (D319). When the new table's columns include all of them, and the
  destination has `SupportsConstraints` and `SupportsSkippingInsert`, the
  table is made with a unique key over them and every block is written
  leaving out the rows the key holds; the step counts what arrived. The
  window starts with every column of the source, so that is the default.
- **`SupportsSkippingInsert.insert_rows_skipping`**: PostgreSQL and SQLite
  write `ON CONFLICT DO NOTHING`, MySQL and MariaDB `ON DUPLICATE KEY UPDATE`
  of the first column to itself — not `INSERT IGNORE`, which also turns a
  value that does not fit into a warning — each counting the rows that
  arrived.
- **D312's kind into a table that was there stays at least once**: leaving
  out what a key holds would, on somebody's own table, drop rows silently
  instead of failing.

Known deviations:

- **A table found by its name is trusted to be the one the link made.**
- **ClickHouse and every destination without a unique key stay at least
  once**, as does a table made without the columns the source is keyed by.
- **New fields of the messages are not added as columns.**

Spec: [A topic read into a table its link makes, each message once](../decisions/2026-11-08-pipeline-topic-new-table-design.md)

## D314. A link keeps the latest per key as keys of their own

- **Keep the latest per key** (`rows_by_key`) is a third link-only kind,
  drawn to a place of a destination with `SupportsKeyedWrite` — a Redis
  database or folder. Its window (`keyed`, `KeyedWindow.vue`) chooses the key
  column, a prefix starting as the place's own (`keyed_prefix`, sent as the
  offer's `suggested_name`), the values — one a string, several a hash under
  the names given — and a time to live. They are kept on the link as `by_key`
  and `columns`; a link lacking them does not run (D177).
- **Each row replaces its key whole**, the time to live with it, and only the
  last row per key in a block is written. Redis does it with one Lua script a
  key, pipelined: the script checks the type first, so a key holding another
  type is left alone and counted. A row with no key, or nothing to hold, is
  skipped and counted; a value past 64 KB fails the step, naming its key.
- **From any source of rows**: a key written twice is the same key, so a
  source read whole at every run is fair. From a node read on it reads only
  what is new, by D312's reader and bookmark.
- **An offer says whether its source is read on** (`reads_on`); the panel
  shows the reader and the start choice by it, for all three link-only kinds.

Known deviations:

- **Which row wins among several for one key** is the order the source is
  read in: a topic's partitions one after another, each in order. A producer
  that keys by the partitioner keeps a key in one partition, so the newest
  wins; one that spreads a key over partitions gets the last partition's.
- **A key written by hand under the prefix is overwritten** when a row names
  it and it holds the same type.
- **Keys are never removed by the link**; a time to live is how they go.
- **The step counts keys written block by block**: a key written in two
  blocks counts twice.

Declined: the latest per key into a SQL table (`INSERT … ON CONFLICT DO
UPDATE`). D313 keeps every message, and a view picking the newest row per
key answers the same question; Redis is the place for a current value read
often.

Spec: [The latest value per key, kept in Redis by a pipeline's link](../decisions/2026-11-08-pipeline-latest-per-key-design.md)

## D315. A pipeline follows its topics, carrying what arrives within seconds

- **A link runs `continuous`** (D362), only a link-only kind (D312–D314); its
  panel offers the choice where its source is read on. **Switch on in the
  head** switches the pipeline's `PipelineSwitch` row, kept beside it as the
  schedule is, and starts or stops its follower.
- **One follower a pipeline**, a job of kind `pipeline.follow`
  (`pipelines/follow.py`), that runs until stopped: every
  `PIPELINE_FOLLOW_SECONDS` (2) it reads the pipeline as kept and, for each
  marked link in the run's order, asks the source's span; when anything is
  unread, or its reader has no bookmark yet, it carries out the link's step
  through the kind's own planning and transfer — the run's code, with no job
  of its own.
- **A link that fails does not stop the others**: tried again after 5, 30
  and 60 seconds and then every five minutes, its last failure in its panel.
  Ten in a row make it an item of Needs you, read from the follower's record
  by the screen and gone when it carries again.
- **The pipeline runner's loop queues a follower** for every pipeline switched on
  with a continuous link and no follower unfinished (`switch.ensure_followers`),
  so the runner starting picks following up again (D538); one whose follower was
  cancelled since it was switched on — Stop in the footer — is switched off
  instead, its schedule with it.
- **Run once and the schedule leave a continuous link out** while the
  pipeline is on: its step is `not_run`, "Runs continuously; not run".
- **One history row a following** (D180): the follower's job, its record
  each link's totals, written at most once a second. The canvas marks a
  followed link "↻" and colours its line by what it does while following;
  the activity sheet lists "Nightly · following · links: 3" with Stop. It is
  never the work standing beside the bell (`ProcessRow.standing`): a
  following lasts for hours, and the canvas's status line says it (D364).
- **Bounds**: `PIPELINE_FOLLOW_MAX` (3) a person and
  `PIPELINE_FOLLOW_SERVER_MAX` (20) on the server, refused with 429. Switching
  on queues the follower for the pipeline runner (D538).

Known deviations:

- **Seconds, not milliseconds**: every look opens Kafka's clients again
  (D304). A consumer kept open for under a second was declined: dashboards
  refresh in seconds anyway, and a shorter `PIPELINE_FOLLOW_SECONDS` buys
  more if it is ever wanted.
- **Every marked link is asked every look**, however quiet it is.
- **An unsaved change is not followed**: the follower reads the pipeline as
  kept.

Spec: [A pipeline that follows its topics](../decisions/2026-11-08-pipeline-following-design.md)
