# A file loaded into DynamoDB, tables as code

Date: 2026-11-30. Decision D523.

## Why

Every SQL type and MongoDB take a CSV file dropped at the top of a database
as a new table (D45), and write their tables out as code (D73). A DynamoDB
connection had neither: a person with a spreadsheet had to write PartiQL
`INSERT`s by hand.

## What was weighed

- **Which column is the key.** A file says nothing of keys. A separate field
  in the upload window would be a DynamoDB-only control in a shared window.
  The first column kept is the key: the window already orders and picks the
  columns, so the person chooses the key by what comes first. Chosen.
- **Types.** Guessing numbers from digits loses leading zeros and turns
  `1e3` into a thousand. Every value is a String, as every column of a loaded
  table is text elsewhere; the key is a String too.
- **Repeated keys.** A put replaces an item with the same key. A file of
  customers with one repeated id would arrive one line short without a word,
  so a key missing or met twice refuses the file before a table is made.
- **Capacity.** On-demand: a new table of unknown use should not be given
  units somebody pays for while idle.
- **A larger file.** The job that loads a file past the ceilings writes rows
  into a relation made of columns (D45). DynamoDB makes no such relation, so
  the file is refused with the ceiling said.

The upload window offered only schemas; a connection with none now sees no
schema field, and the file goes to its top level.

## Decision

**D523.** *Load from CSV* makes an on-demand table keyed by the first column
kept, every value a String, an empty cell no attribute; a key missing or met
twice refuses the file first. It is made, waited for, written 25 items a
batch and deleted again on failure, as a copied table is (D522). *Model as
code* writes the tables' relation models through the shared writer.

Checked on DynamoDB Local 3.1.0. No real account was used.
