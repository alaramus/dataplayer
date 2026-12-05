# Spanner

Google Cloud Spanner, reached over its REST API with one of your Google Cloud
accounts, or the Spanner emulator on your own machine. Databases in GoogleSQL
and in PostgreSQL are both read here, each in its own dialect. How
connections work in general is on the [Connections](connections.md) page.

## What you can see

- The project's instances, their databases, schemas, tables and views
- A table's rows a page at a time, in the order of its primary key
- Rows filtered and sorted, each value sent as its column's own type
- A table's columns, primary key, indexes, foreign keys and checks
- Which table an interleaved table is kept inside
- A table's DDL as Spanner keeps it, with its indexes
- Every row of a read, downloaded as a file
- Reports: instances, databases, operations, queries, table sizes
- Backups: their database, moment, expiry, size, state, encryption
- Backup schedules: database, when it runs in UTC, days kept
- Instances, databases, schemas and tables found by name or column
- A database, a schema or tables written out as a model in code
- CPU, storage, sessions and queries on a dashboard, from Cloud Monitoring
- GoogleSQL or PostgreSQL in a console, with `@name` parameters
- Spanner's query plan for a statement, as a tree

## What you can change

- Rows in the grid: edit cells, paste blocks, add and delete rows
- Rows and structure, through DML and DDL in the console
- Several DML statements as one transaction, all or nothing
- A transaction held open across runs until Commit or Roll back
- Columns: add, drop, a default, required or not, a text or bytes type
- Indexes and unique keys made and dropped, foreign keys added and dropped
- A new table drawn in the table designer, its statements shown first
- Databases in either dialect and schemas made and dropped
- Tables renamed and dropped, a CSV file loaded as a new table
- Tables copied into another Spanner database, of either dialect
- Backups: made, copied, restored into a new database, expiry, deleted
- Backup schedules: made, changed, deleted

## Connecting

The window asks for:

- **Google Cloud account**: one of your accounts, added under
  [Cloud accounts](cloud-accounts.md). Its IAM roles decide what it may do:
  Cloud Spanner Database Reader to read, Database User to change rows,
  Database Admin to change structure;
- **Project**: whose instances are shown. Left empty, it is the project of
  the account's key;
- **Instance**: show only this one. Left empty, every instance of the project
  is shown;
- **Console database**: the database the console runs in. Left empty, the
  console runs in the project's only database, and asks you to name one when
  there are several.

**The Spanner emulator** is a second way in, for tests on your own machine:
an address (`http://localhost:9020` is the emulator's REST port) and a
project, no account. It takes any request and keeps everything in memory.
**Spanner emulator** among the services starts one here with a lab: an
instance `lab` with a GoogleSQL and a PostgreSQL database to try everything
on.

## The catalog

- The first level is the project's instances.
- Inside an instance are its databases, each a folder, and above them
  **Backups**, on an instance that keeps them.
- Inside a database are its schemas, chosen above the list as a filter: its
  own first — the default schema in GoogleSQL, `public` in PostgreSQL — and
  each named one. The tables of the chosen schemas are listed together, and a
  new table goes into one of them.
- An interleaved table says in its details which table it is kept inside.

## Rows

- A page is read in a strong read, in the order of the table's primary key
  after any order you choose.
- Numbers arrive exactly as stored: a 64-bit integer and a `NUMERIC` are not
  rounded. A float that is not a number is shown as `NaN`.
- Timestamps are shown in UTC with a `Z` and up to nine digits of a second.
- Bytes are shown as hex (`0x0102`), arrays and JSON as JSON.
- Arrays and JSON cannot be sorted or filtered, only checked for being empty.
- A row is named by its primary key. A key column is not edited in place, and
  a generated column is Spanner's own.
- A change is made only if the row still holds what you saw; if someone
  changed it since, nothing is changed and the grid says so. Several cells or
  rows go as one change, all or nothing.
- An array is edited as JSON (`["a","b"]`), bytes as hex (`0x0102`).
  `spanner.commit_timestamp()` writes the commit time into a column that
  allows it.
- A new row's values left empty take their defaults, and the row comes back
  with them, its key included.
- Deleting a row of a parent table deletes its interleaved rows when the child
  table says `ON DELETE CASCADE`; otherwise Spanner refuses.
- A foreign key leads to the row it names, and an interleaved table to its
  parent's row; a table shows what points at it: its interleaved tables and
  the foreign keys of others.

## The console

- The console runs in the connection's console database, in that database's
  own dialect.
- **Read** runs only reads. **Auto-commit** runs changes too: several DML
  statements are one transaction, kept only if every one succeeds.
  **Manual** holds a transaction open across runs until you commit or roll it
  back.
- A parameter is written `@name` in both dialects. Spanner works out its type
  from where it stands, so `WHERE id = @id` takes `1` as a number.
- A structure change (`CREATE`, `ALTER`, `DROP`) runs only with other
  structure changes and never in a held transaction: Spanner does not hold
  them in one. Several are sent as one batch, applied in order; the run says
  which were applied before one was refused.
- `INSERT`, `UPDATE` and `DELETE` with `THEN RETURN` (GoogleSQL) or
  `RETURNING` (PostgreSQL) show the rows they changed.
- **Stop** cancels the running statement.
- Not run here: `BEGIN`, `COMMIT` and `ROLLBACK` written by hand, `SET`, and
  `EXPLAIN` written out; **Explain** is the console's own button and shows
  Spanner's plan as a tree. The emulator does not plan queries.

## Structure

- Every change is sent to Spanner as DDL and waited for; Spanner keeps it at
  once, and it cannot be rolled back.
- Before a column is made required, an index unique or a foreign key added,
  the rows that would stop it are counted and the change is not sent.
- A new column accepts empty values; make it required once every row has one.
- A column's type changes only between text and bytes or to another length,
  and only while no index covers it. A key column does not change.
- A column cannot be renamed: Spanner has no way to.
- In GoogleSQL an index may leave out rows with an empty column
  (`NULL_FILTERED`).
- The table designer writes `CREATE TABLE` with its primary key and indexes
  in the database's dialect. A check, a computed column, a default written as
  an expression and an interleaved table are written in the console.

## Reports

- **Instances** and **Databases** say what the project holds: an instance's
  edition and capacity, a database's dialect, retention and drop protection.
- **Operations** lists each DDL statement a database was sent, when Spanner
  kept it, and the error of the first one it refused; and each backup made
  or copied and each database restored, how far it has come and when it ended.
- **Queries by the hour**, **Running queries** and **Table sizes** are
  Spanner's own statistics, read from every database. The emulator keeps
  none, so they are empty there.

## The catalog's actions

- **New database** on an instance, in GoogleSQL or PostgreSQL; the dialect
  cannot be changed later. **Drop database** says what it holds first, and is
  refused while the database's drop protection is on.
- **New schema** on a database. **Drop schema** works only on an empty one.
- **Rename** a table. In PostgreSQL a table inside a named schema is not
  renamed here: Spanner would move it out of its schema.
- **Drop** tables and views with their indexes. Several are dropped together,
  a child before its parent; a table another one still needs is refused.
- **Load from CSV** makes a table keyed by the file's first column: every
  line needs a value there, each value once. Every column is text.

## Backups

- An instance of a paid edition shows **Backups** above its databases. A free
  instance and the emulator keep none, so they have no such folder, and
  **Back up** on their databases says why.
- A backup opens as its overview: its database, the moment its data is of,
  when it expires, its size, state and encryption. **As JSON** shows what
  Spanner says of it.
- **Back up** on a database makes one: a name, how many days to keep it, and
  if you like a moment inside the database's version retention for its data.
- **Restore to a new database** restores it into a database that does not
  exist yet, in its own instance or another of the same configuration.
  Spanner then optimizes the new database for a while; it can be used
  meanwhile.
- **Copy to an instance** keeps a copy in this instance or another, for as
  many days as you say. **Change expiry** moves when Spanner deletes it.
- Making, restoring and copying take Spanner minutes even for a small
  database, so each runs as a job in **Activity**; **Stop** cancels it in
  Spanner too. **Operations** among the reports shows how far each has come.
- **Schedules**, first in **Backups**, lists every database's backup
  schedules; a paid instance gives each new database a daily one of its
  own. **New backup schedule** on a database or on the folder takes a name,
  how often (every day, twice a day, weekly, monthly), a time from the clock
  and days to keep each backup. The time is UTC, which is all Spanner reads;
  the field says it by your clock too. Runs are at least twelve hours apart,
  and a crontab can still be written under **By a crontab**. **Change
  schedule** and **Delete schedule** answer at once; backups already made
  stay until they expire.
- **Delete backup** says first what it removes, and is refused while a restore or a
  copy still reads the backup. An account that makes backups
  may still lack `spanner.backups.restoreDatabase`, which restoring needs; the refusal names it.

## Copying tables

- Tables are copied into a database or a schema of another Spanner
  connection, or of this one, in either dialect: a GoogleSQL table becomes a
  PostgreSQL one and back.
- A table arrives with its columns, primary key, rows, indexes and the foreign
  keys you keep. Defaults, computed columns, checks, the commit-timestamp
  option and interleaving stay behind; the plan says which.
- If anything fails, every table the copy made is dropped again.

## Metrics

- Switch on reporting for the connection and pick the **Spanner instances**
  layout: CPU by instance and database, queries a minute, open sessions,
  storage used and processing units, as Cloud Monitoring keeps them.
- The account needs the Monitoring Viewer role. The emulator reports nothing.

