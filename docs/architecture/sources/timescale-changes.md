# Changing TimescaleDB objects

A hypertable designed as a whole, chunk maintenance as a reviewed job, and
policy changes that never lock the job catalogs first. How Timescale is
discovered and what it changes about ordinary relations is
[timescale.md](timescale.md); long work in general is
[operations.md](operations.md).

Decisions here: D207, D208, D211.

## D207. A hypertable is designed as a whole and planned as one change

Every slice is implemented and passes the whole matrix: the settings editor
(H1, H2), conversion from it (H3), the table designer's Hypertable section
(H4), integer time (H5) and the options only some releases have (H7).

One closed model, `HypertableDesign`, says what a hypertable should be:

- the time dimension and its interval, time or integer;
- `integer_now`, chosen from the source's functions or created from a closed
  template whose body is the server's;
- hash dimensions;
- the columnstore, where `segment_by` and `order_by` are each "Timescale
  chooses", "none" or an ordered list, plus a merge interval separate from any
  policy's age and, from 2.22, sparse indexes;
- retention, columnstore and reorder policies;
- attached tablespaces.

The model serves two entry points:

- the table designer's Hypertable section, inside `TableDefinition` (D117);
- the `timescale_design_hypertable` action, "Hypertable settings…", on an
  ordinary table or a hypertable.

The server reads the current state into the same model and plans only the
differences, in a fixed order, through the existing per-domain composers. A
policy left empty in the design is removed. The person reviews one plan, and it
applies in one transaction under the union of the parts' locks.

A table with rows is converted with `migrate_data` as a one-unit owned job
(D123). The conversion and the rest of the design are in that unit's
transaction. Its statement timeout is a setting.

The server enforces these rules:

- keys contain the time column and every hash column;
- the time column requires a value;
- the table is not unlogged and not declaratively partitioned;
- a hash dimension is added only to an empty hypertable, and none is removed.

At creation, `create_default_indexes` is false and the designer proposes a
visible time index instead.

Creation and conversion use `create_hypertable` with `by_range`, which exists
on every release in the matrix. `CREATE TABLE … WITH (tsdb.hypertable)` is not
used: it exists only from 2.20, adds an unplanned columnstore policy from 2.23,
and picks the column itself. Some things have no routine to inspect: a storage
option, and which column types a dimension accepts. Their strategy declares a
minimum release, and the matrix keeps a source on each side of it.

The eleven single-purpose actions remain and are grouped in a Timescale
submenu. An action names its submenu in `menu_group`, so the client groups
lines without a list of action names. Compressing and decompressing chunks
stay outside the editor.

What the matrix showed, and the code follows:

- Before 2.20 an `ALTER TABLE` that leaves a columnstore list out derives a
  default for it again. Changing only the merge interval once produced a
  segment column that was already an order column, and the source refused. So
  every columnstore change states both lists whole, in one statement.
- `RESET` of a columnstore list is refused before 2.22.1, and an unset list and
  an empty one read alike there. "Timescale chooses" is therefore offered after
  enabling only from 2.22.1, a minimum the matrix proves on 2.19.3 and 2.23.1.
- The text views join column names with commas without quoting them, so the
  lists are read from the per-column `compression_settings` view, deprecated
  but present in every release of the matrix.
- A policy runs at once when it is added. Scenarios use ages far beyond their
  rows, or the job drops or compresses chunks under the test.
- An integer column's lengths are counts, carried as decimal strings and cast
  to bigint; Timescale checks a chunk interval against the column's type but
  accepts a policy age past it, so the planner checks both.
- `timescaledb_information.dimensions` names `integer_now` without its schema,
  and the function can be dropped while a hypertable still names it. The
  reader names it only when one zero-argument function of that name and type
  exists, and keeps it as it is otherwise. A template's function must have a
  name no other zero-argument function has, so it reads back by name.
- Timescale reads `compress_chunk_time_interval` as time even on an integer
  column. The editor offers no merge interval there, and refuses a hypertable
  that has one.
- Sparse indexes are offered where the settings view has its `index` column,
  which is discovery rather than a release. The view lists Timescale's own
  indexes beside the ones that were set; only those whose source is `config`
  are the design's, an empty `config` entry is "none", and none at all is
  "Timescale chooses". Timescale refuses sparse indexes without a named order,
  and so does the planner.
- UUIDv7 partitioning exists from 2.22, but until 2.25 the views report its
  interval in microseconds and its chunks without a range. A UUID time column
  is offered from 2.25, a declared minimum the matrix proves on 2.23.1 and
  2.30.0, and an older one is refused saying so.
- The compaction policy (2.29) needs the columnstore on, and
  `merge_chunks_concurrently` refuses a transaction block like a move; both
  are found by discovery.

Conversion from the editor plans an ordinary table as the hypertable it would
become by the chosen column, so the conversion and every setting after it are
planned by the same rules as an existing hypertable's. An empty table converts
in the request's transaction. A table with rows makes the preview say
`runs_as_job`, and the editor starts the job instead of applying: one unit,
whose transaction holds the conversion with `migrate_data` and the rest of the
design, under `TIMESCALE_CONVERSION_TIMEOUT_SECONDS`. A row with no time fails
the whole conversion and leaves the table as it was.

The table designer's Hypertable section names columns and the reorder index by
draft id, in `TableDefinition.hypertable`. The new table is planned as the empty
hypertable `create_hypertable` would make of it, through the same step planner,
and the steps are rendered as statement text for the review, after the table
and its indexes; the fingerprint covers them like every other statement (D117).
The designer adds the time index, newest first, as one of the draft's indexes
unless a key or index already leads with the time column, which is the rule
TimescaleDB applies to its own default index.

Known deviations:

- **The designer attaches no tablespace and keeps nothing as it is.** A new
  table has nothing to keep, and the designer places no table in a tablespace
  (D117).
- **A conversion that runs out of time is reported as refused,** with a message
  saying it was rolled back. The spec asked for the job's "rolled back" outcome,
  which the job handler gives only to a cancelled unit.
- **The order of steps differs from the spec.** Policy removals come before the
  columnstore changes rather than after the tablespaces, because a columnstore
  cannot be turned off while its policy exists.
- **Columns of an existing table are named, not numbered.** The spec said
  attribute numbers. A name is checked against the table when planning, and a
  rename between review and apply changes the fingerprint.
- **A refusal is one sentence of the preview.** The table designer attributes
  each problem to an object; this editor does not yet.
- **Releases 2.20 to 2.22.0 are read as the older ones.** None of them is in the
  matrix, so an unset list there is shown as "none".
- **`integer_now` cannot be taken away.** Timescale has no call that unsets it,
  so the editor keeps it or replaces it.
- **Chunk skipping is two actions, not part of the design.** Which columns
  record their ranges is kept only in a private catalog (D121), so the editor
  could not say what is set. "Skip chunks by a column" and "Stop skipping
  chunks by a column" call Timescale with `if_not_exists`, so asking for what
  already holds changes nothing, and set `timescaledb.enable_chunk_skipping`
  for their own transaction; the preview says when it is off for queries.
- **The designer never proposes an integer time column.** It proposes a
  timestamp or date column; an integer one is chosen by hand, since an `id`
  column is as likely as a clock.

Spec: [Designing a hypertable](../../decisions/2026-10-09-hypertable-designer-design.md)

## D208. Chunk maintenance is a reviewed job over a fixed set of chunks

Implemented (H6) and passing the whole matrix, over time and integer columns,
with hash dimensions beside them.

Drop, merge (2.18+; letting reads go on, 2.29+), split (2.20+), move,
reorder, detach and attach (2.21+) each work like compressing chunks:

- a registered action;
- a plan that fixes the actual chunks and their ranges;
- a unit per chunk, or per merge group;
- an outcome per unit (D123).

A drop never re-evaluates an age threshold at execution. Attach takes typed
bounds per dimension. A window, a split point and an attach range are instants
on a hypertable over time and values of the column on one over an integer
column; one field type takes both, the plan refuses the wrong kind, and the form
learns which it is from the action's field hints ([D9](actions.md)). A Detached chunks report reads public views and
`pg_class`, never private catalogs, so it offers attach without asserting
anything.

Each is an action in the hypertable's Timescale submenu, over a window of
whole chunks like compressing, and drop, move, reorder, detach and merge are
also offered over rows picked in the Chunks report, by name
([D209](actions.md)); a split takes the instant to split at, and an
attach the table and the range it is to cover. A merge, a split and an attach
are one unit, and the unit carries the exact chunks, point or bounds it was
reviewed with, so a source that changed between review and run refuses it.

What the matrix showed, and the code follows:

- `move_chunk` and `reorder_chunk` refuse a transaction block. Their unit is
  checked in a transaction and then sent with none, the way VACUUM runs
  (D206). `move_chunk` also refuses a chunk with no clustered index, so a move
  names an index, the one on the time column unless the person names another.
- `merge_chunks` merges compressed chunks from 2.19, which has no routine to
  inspect: the minimum is declared, and the matrix proves it on 2.18.0 and
  2.19.3. `split_chunk`, `detach_chunk` and `attach_chunk` are found by
  discovery; a release without them says the API is not usable.
- `detach_chunk` refuses a compressed chunk, and a detached chunk keeps its
  name but none of its constraints. The report therefore matches by name
  alone.
- A drop is `DROP TABLE` on the chunk, re-resolved as a member of the parent
  for every unit; it drops a compressed chunk as well.

Known deviations:

- **No merge, attach or split beside hash dimensions.** Which hash partition
  a chunk is in is not in the public views, so neither a merge nor an attach
  could be checked first; TimescaleDB itself refuses to split a chunk of a
  hypertable with more than one dimension. Drop, move, reorder and detach take
  each partition's chunk by name. A second range dimension is not maintained.
- **Compressing keeps the narrower target.** Converting chunks to and from the
  columnstore still takes a hypertable with one time dimension.
- **A reorder is never read back as done.** No public view tells a reordered
  chunk apart, so an interrupted one is read as not done; doing it again is
  harmless.
- **A split takes a point, not "the middle".** The point is typed, not taken
  from a selected row.

Spec: [Designing a hypertable](../../decisions/2026-10-09-hypertable-designer-design.md)

## D211. A policy change never locks the job catalogs before TimescaleDB does

Up to 2.25 each job has a lock of its own, which TimescaleDB takes before
`bgw_job`. A scheduler starting a job holds it while it reads that catalog.
A removal waits for it. A change holding a lock on the catalogs while it
removes a job therefore closes a cycle with a scheduler starting that job, and
PostgreSQL may end the scheduler. Most releases never restart it, so every job
in the database stops.

- Nothing locks `timescaledb_information.jobs`. Locking a view locks
  `bgw_job` and `bgw_job_stat`, the catalogs a starting job needs. The
  privilege to lock it is no longer required.
- DataPlayer's own job changes queue on a transaction-scoped advisory lock of
  their own, taken first and taken by nothing in TimescaleDB. It keeps one job
  change per database at a time.
- The order is: that guard, dimension metadata, the table, then the job's own
  lock, which TimescaleDB's removal takes before the catalogs. The scheduler
  takes none of the first three.
- A plan removing several jobs removes them in one statement, with lock
  waits shortened to a third of `deadlock_timeout`. After the first removal,
  `bgw_job` stays locked, so a scheduler starting a later job could be
  waiting on the change. Giving up first refuses the change rather than
  ending the scheduler.

Known deviations:

- **A policy change outside DataPlayer is not held back.** TimescaleDB's own
  duplicate check is what refuses a second policy of a kind, and two sessions
  adding one at the same moment can both pass it.
- **Several removals are safe by timing, not by order.** No public routine
  takes several job locks before the first catalog lock.

Spec: [Policy changes that cannot end the job scheduler](../../decisions/2026-10-10-job-scheduler-locks-design.md)
