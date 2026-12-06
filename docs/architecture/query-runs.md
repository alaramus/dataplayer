# Running a query

What a run is and what it leaves, who owns a transaction and how far the
source lets SQL change things, maintenance commands, and what the console
cannot classify. Query documents, the editor and history are
[querying.md](querying.md); a source's own console is in its file under
[sources/](sources/README.md).

Decisions here: D64, D66, D206, D383.

## D64. A run is asynchronous; its result is a bounded snapshot

Starting a run is an idempotent command. The client chooses its execution UUID;
repeating the same id and payload returns the existing run, while reusing the id
with another payload is a conflict. The HTTP request validates and records the
run, then returns. A process task executes it, the existing realtime transport
announces state, and an authenticated status route remains the authority and the
polling fallback. Cancellation is a separate idempotent HTTP command.

The lifecycle is explicit:

```text
accepted → running → cancelling → cancelled
                   ↘ succeeded | failed | timed_out | interrupted
```

PostgreSQL cancellation is not optimistic. `cancelling` remains until the query
connection reports its terminal outcome; a query that won the race may honestly
finish `succeeded`. Closing a panel, reloading or losing the socket does not
cancel a server-owned run. On application startup, durable non-terminal rows are
marked `interrupted`; SQL is never replayed automatically.

One document has at most one active run. The default admission limit is three
active runs per user, additionally bounded by adapter and pool policy. Excess is
refused immediately rather than placed in an invisible queue. PostgreSQL uses a
thirty-second default statement timeout, configurable up to five minutes, and a
ten-minute whole-script ceiling. A run may show preparation, pool acquisition,
statement ordinal, elapsed time, materialisation rows/bytes and cancellation,
but never invents a percentage.

Statements in a script execute sequentially in one transaction and one
snapshot. The first failure stops the script; earlier outputs remain visible and
later statements are `not_run`. Run selection/current accepts exactly one
statement, while a separate script command accepts several. A run may contain
at most one hundred statements; a document is at most 1 MiB UTF-8 and an
executed statement or selection at most 256 KiB.

A tabular output is materialised once, never re-executed for paging. It receives
an owned opaque `result_id`, then the source connection and transaction are
released. The bounds are:

| Boundary | Maximum |
| --- | ---: |
| Browser page | 500 rows; 100 by default |
| One result | 10,000 rows or 32 MiB canonical cells |
| One cell | 4 MiB |
| One run | 20 result sets or 64 MiB |
| Messages in one run | 1,000 or 1 MiB |

One extra row establishes truncation. A cell is never shortened; a cell beyond
the ceiling produces `result_too_large`. Hitting storage after SQL succeeded is
a result-publication failure, not a claim that the statement failed. Query
results have stable positional column ids distinct from duplicate or empty
display names.

Snapshots live in a process-local TTL/LRU store for thirty minutes after last
access. Active results are not evicted; terminal least-recently-used results are.
Pinning protects a card from replacement in the UI, not from expiry. A shared
backend could be supplied later without changing the API. Paging, closed typed
filtering and deterministic platform sorting operate over captured rows only:
numeric by arbitrary precision, date/time chronologically, booleans false then
true, text by Unicode code point, null last ascending and original ordinal as
tiebreaker. The interface names this snapshot scope.

Downloads offer current page and all captured rows with snapshot filters, sort
and column layout. A future execute-to-file is a new streaming run, not a larger
snapshot. Charts reuse D35 over the current snapshot page only. Result rows do
not survive reload; durable run metadata offers Run again.

Diagnostics are an adapter-owned safe model: SQLSTATE, category, normalised
primary message, statement and character range, and an optional vetted hint.
Raw exceptions, DETAIL, CONTEXT, server paths, connection strings and bound
values do not cross. Notices are length-bounded and stripped of control
characters. Operational telemetry names ids, status, timings, rows and bytes,
not query content.

Known deviation:

- **The console does not listen to `queries.runs`.** It polls a live run every
  second, in a hidden page as well, so a finished run reaches it whatever
  became of the socket; the announcement has no reader yet.

Spec: [The query editor](../decisions/2026-09-01-query-editor-design.md)

## D66. The UI owns the transaction and the source bounds SQL changes

Every document follows its connection's owner-controlled execution
policy above grants: `read_only`, `confirm_writes` or `allow_writes`, defaulting
to confirmation. A shared user cannot weaken it. `read` admits the editor and
read mode, `write` admits DML, and `structure` admits the bounded DDL set; owning
a connector is not an unconditional SQL bypass.

The modes are read-only, auto-commit and manual transaction. The editor picks
read-only for reads and auto-commit for changes; a person may explicitly choose
a manual transaction. Under confirm policy, each changing run asks for consent.
High-risk statements and every DDL statement ask each time. High risk includes
UPDATE/DELETE without a top-level predicate, unrestricted MERGE, truncation,
drop, destructive alter, permission change and a mutating script.

Auto-commit makes the complete run one transaction and commits only after every
statement succeeds. Manual mode leases a physical connection lazily, keeps the
transaction and its state visible, and ends only by explicit Commit/Rollback or
server cleanup. Five minutes without a database command rolls it back, with a
visible final-minute countdown. Closing the panel with an open transaction is
blocked on Commit, Rollback or keeping it open; lost heartbeat receives only a
short grace before rollback.

PostgreSQL makes a transaction unusable after a statement error. Error, timeout
or cancellation therefore rolls back the whole manual transaction immediately
and names the earlier successful mutations that were undone. A Commit preview
lists context, transaction age, mutating statements, targets, affected rows,
DDL and unknown effect counts. Commit itself is a durable event. Query text may
not issue transaction, savepoint, session or prepared-statement controls; the UI
owns the state it displays.

DML is the first write slice and returns command tag, affected rows, bounded
RETURNING output, messages, duration and pending/committed/rolled-back state.
Query results remain read-only because an arbitrary projection has no safe row
identity; relation editing continues to use D25's handles.

DDL follows with a PostgreSQL allowlist for create/alter/drop of schemas, tables,
views and indexes, plus comments and truncation — a truncation is a table
operation with a stronger lock, and refusing it while admitting `DELETE FROM t`
would be an arbitrary line. Permission administration, database/role/
tablespace/extension commands and maintenance operations remain actions or later
jobs. The list is an allowlist because the alternative cannot be written down:
what falls outside it is refused with a sentence naming the family, and a form
the dialect module cannot read is never admitted into it by omission: it is
`unknown`, and runs only through D383's gate. Destructive DDL is rehearsed in
a rollback transaction with a short lock timeout, inside the open transaction when there is one so that a person's
own locks are not read as somebody else blocking them; a blocked preview
disables execution. After commit the adapter returns exact node invalidations,
replacements or an explicit schema/database scope; the client never
reconstructs affected ids from SQL. Rollback invalidates nothing.

Known deviations:

- **The rehearsal is what a person reads before answering, not a precondition the
  server enforces.** What decides whether a change may be made is the same four
  checks a write goes through — policy, level and confirmation — and the
  console will not run a change whose rehearsal came back blocked, but a caller
  that never asked for one is not refused for that reason.
- **A MySQL source rehearses nothing, and runs a structure change alone.** MySQL
  commits DDL at once, so it can be neither undone nor held in a transaction;
  the console says so in its question instead (D233).
- **A ClickHouse source holds no transaction and rehearses nothing.** Every
  change is kept at once, so a run that changes anything holds one statement
  and there is no manual mode (D271).
- **`DROP INDEX s.i` widens the invalidation to the whole connection.** The
  statement names the index and not the relation it was on, so nothing can name a
  node the source did not say. The same is true of any statement the dialect
  module cannot take apart.
- **A rename issues the schemas to re-read rather than a node replacement**, so a
  panel holding the old relation reports it as gone instead of following it. This
  decision allows the wider answer; D32's replacement is not issued here.
- **Closing a panel with an open transaction offers two ways out**, roll back and
  close, or keep it open. Committing is not one of them on purpose: a commit is
  decided while looking at the preview of what it would commit, and a tab closing
  is not that moment.

Spec: [The query editor](../decisions/2026-09-01-query-editor-design.md)

## D206. Maintenance commands run alone, outside a transaction

ANALYZE, VACUUM, REINDEX, CLUSTER, CHECKPOINT and REFRESH MATERIALIZED VIEW are
the class `maintenance`, read from the leading keyword. It is a change: write
access, the owner's confirmation policy, never a read run. It runs with no
transaction, because VACUUM, CLUSTER and the CONCURRENTLY forms refuse one: the
source puts the borrowed connection in autocommit, sets the timeout and schema
context for the session, and resets both before the pool gets it back —
closing it when it cannot. With nothing to roll back, a maintenance command is
the only statement of its run, is refused in a manual transaction and is not
rehearsed. VACUUM FULL, CLUSTER and a non-concurrent REINDEX or REFRESH are
high risk (D66), since they hold the table from its readers. Which classes
change a source is one server set, sent with each prepared statement as
`changes` so the editor does not keep its own.

Spec: [Maintenance commands in the SQL editor](../decisions/2026-10-04-maintenance-statements.md)

## D383. What the console cannot classify runs alone, as the owner, confirmed

`unknown` means the effect of a statement cannot be read out of its text: the
parser could not read it (a command sqlglot keeps as a keyword), or read it
and nothing says what it does (`DO`, `CALL`, `KILL`). A form the application
means to refuse is not `unknown`: it carries its refusal in words. Each
dialect module also refuses D66's closed families — roles, plugins, the
server, replication, backups, the transaction and session the console owns —
by their leading words when the parse gave no class. Words only take away
here; D62's rule against the first word is about admitting.

On a source whose profile says `runs_unclassified`, an `unknown` statement is
a change (`CHANGING`) that needs `own` access, is high risk, and runs alone
with no transaction, like maintenance (D206): refused beside other statements,
in a manual transaction, in a read and in a rehearsal. Its connection is
closed afterwards rather than pooled, because what it set in the session is
not known, and a success invalidates the whole connection. The question
before it says DataPlayer cannot tell what it does. PostgreSQL, MySQL and
ClickHouse run it; SQLite, Cassandra and the file source, with no authority
beside the classifier, refuse it. The agent never runs one: the person
confirming did not read the statement.

Spec: [Statements the console cannot classify](../decisions/2026-11-20-unclassified-statements.md)
