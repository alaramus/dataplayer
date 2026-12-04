# Pipelines

Read this before changing the pipelines space, a pipeline's cards, links,
run, schedule or history, the answer of what a person's connections can
give each other, or a link that reads a topic on from where it stopped, into a table it may make or into keys holding the latest per key, and a pipeline following its topics, and a node whose moving rows are not its page's (D336). The switch that starts a pipeline, where a dragged row can go and a link drawn ready are [pipeline-switch.md](pipeline-switch.md) (D362–D364); the process that runs all of it is [pipeline-runner.md](pipeline-runner.md) (D538).

Decisions here: D174, D175, D176, D177, D178, D179, D180, D312, D313, D314, D315, D336.

## D174. What two connections can give each other is asked of no node

- **`open_kinds`** in the paste registry (D164) answers, for two connections,
  the kinds whose `serves` holds and whose requirements the person's standing
  on both ends meets. Nothing is read from either source: it is asked of what
  the adapters are.
- **It claims what two connections can do**, never what a selection will:
  that is each kind's offer, asked of the nodes.
- It was first drawn for every pair of the person's connections at once, as a
  space of its own with a route of its own. The space went with D175 and the
  route with D176, whose hint asks it pair by pair as its first filter.

Spec: [A map of what the connections can do to each other](../decisions/2026-09-26-interaction-map-design.md)

## D175. A pipeline is a named canvas of cards, kept on the server

`features/pipelines` over D97's 2D canvas, and `app.pipelines` behind it.

- **"Pipelines" is a space of the rail's switch**, next after Data, then
  Dashboards and AI, covering the data workspace by D125's contract. On the
  left the person's connections, which the header's button pushes aside to
  icons; on the right the canvas of the pipeline chosen in the head's
  switcher, with Fit, Rename, Delete and New beside it. The list on the left
  is drawn as Data draws its column of connections — the same head, its plus,
  filter and reload, the filter shared, the same pushed-aside rail — so the
  switch between the two spaces changes only the right-hand side. Their widths
  stay their own.
- **A connection dropped on the canvas, or pressed in the list,** opens a
  window of its catalog with ticks. Groupings are levels walked into there
  rather than D75's filter, so a schema is tickable as a place; the top of a
  connection is tickable where it holds no groupings, as personal storage's
  does. Ticks outlive the level they were made on. Nothing ticked, nothing
  placed.
- **What was ticked is a card**: the connection in its head, a row per node
  with its kind's icon and where it lives. A drop places it under the
  pointer; a press places it at the nearest spot clear of the others,
  beside them before below, and pans the view just enough to show it. The
  head's settings, or a double click, open the window again on what the card
  holds; its cross takes the card off after a confirmation. A connection may
  be several cards. Cards move by hand; nothing is laid out for the person,
  and a selection fades nothing.
- **A pipeline is the person's own**: a name, its cards — connection, the
  node ids ticked with the labels they had and where they were, a position —
  kept as one JSON body saved whole with a version, as a dashboard is (D129).
  Anybody else is told there is no such pipeline. A save adding a card for a
  connection the person cannot read is refused; a card already there stays
  whatever became of its connection.
- **A card names nodes, it does not hold them.** Each card drawn asks
  `GET /pipelines/{id}/cards/{card}/state` of the card as stored: a connection
  gone, not shared any more or switched off makes the card dashed and says
  so, and a node the source no longer has is struck out as "not found".
- **Bounds**: 100 pipelines a person, 50 cards a pipeline, 100 rows a card.
  The screen stops the fifty-first card and the hundred-and-first tick rather
  than have the save refused.

Known deviations:

- **Labels are kept as they were ticked.** A table renamed since keeps its
  old name on the card until the window is opened again — and a renamed node
  is usually a node with another id, so it is also struck out.
- **A card is checked row by row.** Up to a hundred calls to the source one
  after another, since an adapter is not promised to take concurrent calls. A
  source that cannot say where a node lives is not asked, and its rows are
  never struck out.

Spec: [Pipelines: connections laid out on a canvas, and links run between them](../decisions/2026-09-26-pipelines-design.md)

## D176. A link is drawn row to row and set in a panel below

- **A row dragged onto a row of another card** asks the pair window's
  question with one tick each side (D167): the target row stands for the
  place and for the target, and each kind's offer takes the one it
  understands. It is asked of the pipeline as kept,
  `POST /pipelines/{id}/offers`, so the screen saves first; that is how an
  end that is a link's result is answered too (D178). None usable —
  available, or held back only by a taken name — draws nothing and says the
  first reason; a row the drag already answered for draws nothing at all
  (D363). Both ends in one connection, or a start at the top of a
  connection, are refused before anything is asked. A link drawn takes the
  offer's defaults (D364).
- **A link is part of the pipeline's body**: its ends, its kind, the title
  it was chosen by, and the choices Paste asks — a file name, what to do with
  a taken name, the columns of a new table or the pairing into a ticked one.
  The server refuses a link whose ends are not rows of the pipeline's cards,
  two links between the same rows, and more than 200 links.
- **The panel below the canvas** is the selected link's: its number and
  what it does in one sentence, a choice of operation when several fit, the
  operation's own choices, and what it did in the pipeline's last run. A new
  table's columns and a pairing are chosen in the windows Paste opens for
  them, started from what the link kept; they keep the choice rather than
  run. A link is run only with the pipeline (D177).
- **The hint** went with D363: what it drew for every pair of rows is shown
  for the row being dragged, when it is wanted.

Known deviations:

- **A link's title is kept as it was chosen**, as a row's label is: the
  canvas draws it without naming kinds.
Spec: [Pipelines: connections laid out on a canvas, and links run between them](../decisions/2026-09-26-pipelines-design.md)

## D177. A pipeline runs as one job, link by link along its arrows

- **Run once now, in the menu beside Switch on (D362), is the only Run.** It
  saves the draft, then `POST /pipelines/{id}/run` queues the pipeline as saved for the pipeline
  runner (D538). It refuses before
  anything runs with no link drawn, and when a link lacks a choice its kind's
  workflow needs — a new table's name and columns, a pairing — naming those
  links, their ids beside the message; the screen opens the first. That is
  asked of the kind alone, reading no source.
- **The order is `order.py`'s**, a plain function of the body, sent with every
  read and save as `order`: a link goes after every link writing into its
  source card; links free at once go by their source card's x, then its y,
  then the row, then the order they were drawn. Where links write into each
  other in a circle, the first link by that rule whose own waits all lie in
  the circle goes first, and carries `circle` — the cards, and why it — drawn
  as its number in the caution colour with a hint over it.
- **One job of kind `pipeline.run`**, carried out by the pipeline runner (D538), carries the steps out. Its payload
  (`record.py`) is what each step runs, copied in when the run starts, so an
  edit made while it runs changes nothing in it; and each step's outcome,
  with a transfer's own payload. Each step opens both ends again as the owner
  stands now through the one door to a source, checks what the kind serves,
  and carries the kind out: rows by `paste_now`, a transfer by `planned` and
  `RunTransfer.transferred`, on the transfers' slots and threads. No step runs
  in the request.
- **The first step that fails stops the run.** The steps after it are
  `not_run`, and the job fails with "Stopped at 3 of 5, Save as CSV: …; 2 not
  run". Stop in the footer cancels the job: the step in hand stops as a
  transfer does (D168) and says what it got done, and the job says "Stopped on
  request at …".
- **One run of a pipeline at a time**, and `PIPELINE_MAX_ACTIVE` a person, by
  `admit_within(alone=True)` under the owner's lock: 409 and 429.
- **The last run is the pipeline's newest `pipeline.run` job.**
  `GET /pipelines/{id}/run` answers `{run}`: the job's state, sentence and
  times, and each link still drawn with what it did. A step a restart left
  running reads as failed with the job's sentence, and one never reached as
  not run. D176's row per link went with the route that ran one link.
- **On the canvas** each line takes its result's colour — the link running
  highlighted, done, failed, not run faded — and its number before its title;
  the panel says the link's part. The screen reads the last run again at each
  move of its job told over the socket, and every three seconds while it
  runs. The head said the last run's sentence until D180 moved it to the
  history.
- **The footer** shows the run by the pipeline's name and where it is —
  "Nightly · 2 of 5: Save as CSV" — and lists what each link did once it
  ends; the connections its links wrote into are read again as a transfer's
  are.

Known deviations:

- **The order is by card, not by node.** A link writing into a folder and one
  reading a file of that folder from the same card are ordered; from two
  cards of one connection they are not, and position decides.
- **Every link that goes before a circle writing into its card says so.** Two
  links from one card into a card that writes back both run before it, and
  both numbers are in the caution colour.
- **A step's rows keep D166's ceiling** of 5,000, now inside the job.
- **A step names its connections as their cards kept them** (D175): a
  connection renamed since keeps its old name in the run's record.

Spec: [One Run for a whole pipeline](../decisions/2026-09-26-pipeline-run-design.md)

## D178. What a link makes is a row of its card, and the next link reads it

- **A link end names a node, the top, or what a link makes** (`made_by`).
  Save as CSV makes a file, Create a table a table, Copy and Move the node
  carried; Add rows makes nothing. The body refuses a result end whose link
  writes into another card or makes nothing, and a link that reads or writes
  into, however far along, what it makes itself.
- **The server names each result** (`results.py`), sent with every read and
  save as `results`: each kind's `made` asked of what its link reads — a
  ticked row by its label and kind, a result by the link before it — with
  the link's choices. The canvas draws it in italics below the row its link
  writes into, marked with that link's number, "← 1". It is not checked
  against the connection as ticked rows are.
- **What can be done with a result is asked of what the link will make**
  (`offers.py`): the chain's root is read for its columns, each link along it
  describes what it makes, and each kind's `foresee` takes that description
  in place of a node. The column windows open on those columns before the
  first run. The hint asks the same, results included.
- **At run time a link reading or writing into a result waits for the link
  making it**, and a circle is never broken at such a link (`order.py`).
  Each step keeps the node it made and the name it was made under; the next
  is handed that node when it starts. A result not made in this run leaves
  the link reading it not run, saying so — never what an earlier run left
  under that name.
- **The panel and the footer** say what a link read and what it made, by
  name. A link taken away, or given an operation that makes nothing, takes
  the links using what it made, after a confirmation naming them; so does a
  card taken off or a row unticked.

Known deviations:

- **What is said ahead is checked again when the step runs**: a table
  changed since, a name taken meanwhile, a file too large fail the step with
  its sentence, as any step does (D177).
- **A result's columns are a CSV's as text and a new table's as chosen**,
  not as the database will spell them; a pairing into it is by name.
- **The pairing window's preview has nothing to read** from a result not
  made yet, and says so.
- **Every operation change takes the links using the result when the new
  one makes nothing**; between two that make something, as Copy and Move,
  they stay.

Spec: [Chains: what one link makes, read by the next](../decisions/2026-09-26-pipeline-chains-design.md)

## D179. A pipeline runs by itself on a schedule of its own

- **One schedule a pipeline, in a row of its own** (`PipelineSchedule`), set
  and read by `PUT` and `GET /pipelines/{id}/schedule`: every N minutes,
  hours or days, 5 minutes to 7 days, counted from when it was switched on or
  changed; or up to twelve times of the day on chosen days of the week. Kept
  beside the body, so a change of it is not checked against the canvas's
  version. It comes only while the pipeline is switched on (D362), and runs
  its scheduled links; off, it keeps what was chosen.
- **Times are the owner's wall clock**: the browser's zone is saved with the
  schedule and every save takes the browser's again. `timing.py` works out
  the next time as a plain function: a time the clock skips runs as it moves
  past, one it repeats runs the first time round. The zones come from
  `tzdata` where the system keeps none.
- **`scheduler.py` looks every `SCHEDULE_TICK_SECONDS`** (30) in the
  pipeline runner (D538). A schedule whose time has
  come queues the Run of D177 as the owner, the record saying when the
  schedule came (`scheduled_for`), and its next time is worked out from now.
  A run Run refuses — one going, too many a person, a link lacking a choice,
  no link — is not started, and the schedule notes it skipped, and why.
- **A time more than two minutes past when the runner starts is not caught
  up**: noted as missed, "the pipeline runner was off", and the next time is
  worked out from then. One less late still runs: a restart takes seconds.
  Times that pass while the runner lives but cannot reach the database are
  D538's: the newest runs late, the others are noted missed.
- **On the canvas** Schedule… in the menu beside Switch on opens the
  schedule's window; the status line says "next run tomorrow 03:00" in the
  browser's clock (D364). The skips and misses are rows of the history (D180).
  The footer names a run the schedule started "Nightly · scheduled".

Known deviations:

- **A run starts up to half a minute after its time**: the runner looks
  every thirty seconds rather than sleeping until each one.
- **The zone is the browser's that last saved the schedule**; the owner's
  moving elsewhere changes nothing until it is saved again.

Spec: [Schedules: a pipeline that runs by itself](../decisions/2026-09-26-pipeline-schedules-design.md)

## D180. A pipeline's runs are kept, a hundred of them, and one can be shown

- **`GET /pipelines/{id}/history`** (`history.py`) answers the pipeline's
  runs and its schedule's skips and misses as one list, newest first: a run
  is its job — state, sentence, start and end, and whether the schedule
  started it (`scheduled_for`) — and a skip or a miss is a `ScheduleNote`,
  the time that came, its kind and why. The screen only words the rows.
- **History, in the head's "⋯" menu,** opens a window of those rows: the
  sentence, then "26 Sep 03:00 · by the schedule · took 12.4 s"; a run that
  failed or was interrupted in the caution colour, a skip or a miss faded.
  The window reads again at each move of a run told over the socket and
  stays open while runs are pressed.
- **A run pressed is shown on the canvas**: `GET /pipelines/{id}/runs/{job}`
  answers it as the last run is answered (D177), the links still drawn only.
  The lines and the panel say what it did then, a link drawn since saying
  "Drawn since this run"; a strip over the canvas says "Showing the run of 26
  Sep 03:00" with "Back to the last run". The newest row pressed is the last
  run itself, and Run brings the canvas back to the run it starts.
- **The status line says when the schedule comes next** (D364). A run going
  is followed by its lines and the footer.
- **The last hundred of each are kept.** Starting a run removes the ended runs
  of the pipeline after its newest hundred (`jobs.crud.forget_finished`), and
  a note removes the notes after the newest hundred. A run still going is
  never removed: its runner writes into it until it ends.
- **A pipeline deleted takes its ended runs**, and its notes by the foreign
  key. A run going then ends as it would have and stays in the footer's
  activity, which is read again.

Known deviations:

- **A past run is shown on today's canvas**: a card moved since is where it
  is now, and a result row (D178) is named as it would be made today.
- **A run removed from the history is removed from the footer's activity
  too**: they are one row.
- **A row says its time in this browser's clock**, a skip or a miss too,
  though the schedule's times are the zone it was saved in.

Spec: [A pipeline's history of runs](../decisions/2026-09-26-pipeline-history-design.md)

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

## D336. A node may say which columns its rows have when they move

A node whose page is not what moves through it says so through
`SupportsMovingColumns`: asked with nothing, the columns rows read out of it
have; asked with the columns of rows coming in, the columns it takes from
them. Asked as a source, it is also told the columns of the table the rows go
into when that table exists (`wanted`), so a node that cannot look at its
messages answers fields by those names (D338). A link reading on asks the
source end first, and every link writing rows asks the target end first;
either answer `None` for the page's columns. A node read through something
of the reader's own says so through `SupportsOwnReader`: what the link's form
asks of it, as the offer's `reading`, and making it ready at the start of
every step (D337).
Paste in the catalog does not ask: it reads and writes pages.

RabbitMQ is the first: a queue gives messages while its page is its bindings,
and an exchange, a queue or a stream takes from rows of any columns the
message's own a sender sets plus a body field named as each column coming in,
so pairing by name puts a whole row into a JSON body (D335).

Spec: [RabbitMQ in pipelines](../decisions/2026-11-09-rabbitmq-pipelines-design.md)
