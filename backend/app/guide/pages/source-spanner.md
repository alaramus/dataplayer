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

## What you can change

- Nothing yet: rows and structure are changed in a later version

## What Spanner does not have here yet

- A console for GoogleSQL and PostgreSQL statements
- Editing rows in the grid
- Changing columns, indexes and keys
- Reports, search and catalog actions

## Connecting

The window asks for:

- **Google Cloud account**: one of your accounts, added under
  [Cloud accounts](cloud-accounts.md). Its IAM roles decide what it may do:
  Cloud Spanner Database Reader to read, Database User to change rows,
  Database Admin to change structure;
- **Project**: whose instances are shown. Left empty, it is the project of
  the account's key;
- **Instance**: show only this one. Left empty, every instance of the project
  is shown.

**The Spanner emulator** is a second way in, for tests on your own machine:
an address (`http://localhost:9020` is the emulator's REST port) and a
project, no account. It takes any request and keeps everything in memory.

## The catalog

- The first level is the project's instances.
- Inside an instance are its databases.
- Inside a database are its own tables and views, and each named schema
  beside them, holding its own. The database's own schema — unnamed in
  GoogleSQL, `public` in PostgreSQL — is not shown as a level.
- An interleaved table says in its details which table it is kept inside.

## Rows

- A page is read in a strong read, in the order of the table's primary key
  after any order you choose.
- Numbers arrive exactly as stored: a 64-bit integer and a `NUMERIC` are not
  rounded. A float that is not a number is shown as `NaN`.
- Timestamps are shown in UTC with a `Z` and up to nine digits of a second.
- Bytes are shown as hex (`0x0102`), arrays and JSON as JSON.
- Arrays and JSON cannot be sorted or filtered, only checked for being empty.
