# A report's rows as cards

Date: 2026-12-05. Decision D543.

## Why

The System section of a connection is a set of reports the server publishes
about itself (D55), and every one opened as a table because a table was the
only thing a page of rows could be drawn as. Some of them read badly that way:
a routine's argument list runs off the edge of its cell, a role is six columns
of true and false, a tablespace is three rows of a wide table. Cards built by
rules on the server already exist for documents (D525) and a JSON file's
records (D535). A row of a report is a flat object of named values, which those
rules can draw as well.

## What was weighed

- **Cards as a content representation, as a JSON file's are.** `read_content`
  takes a node, a limit and an offset, and nothing else. The cards would then
  not follow the filters and order of the table over the same report, and
  switching between the two would show different rows. Rejected.
- **Cards drawn in the browser from the grid's page.** No new request, but the
  rules of D525 would live twice. Rejected, as D525 rejected it.
- **A page of rows drawn as cards on the server, from the grid's own request.**
  The route reads the page through the same read cache the grid does, under
  the same key, so the two show one page and a switch costs no second read.
  Chosen.
- **A separate tab for each, as other representations open (D424).** Two tabs
  of one report, which somebody has to close one by one. The person asked for
  one tab that is read either way. A switch in place, as a workbook's sheets
  switch (D51), is chosen; the SQL of the report still opens a tab of its own.

## What it is

- A node may declare `row_cards` beside `table`. The first of the two in its
  order is what it opens as, until the reader switches; the reader's choice is
  kept per node in the browser, the newest 200.
- `POST /connectors/{id}/row-cards` takes a `FetchRequest` and answers
  `RowCardsPage`: the page's cards, `has_more`, the offset and the refresh
  interval the source asked for. Any source that fetches rows can answer it;
  a source that wants its cards laid out names a `RowCard` for the node
  through `SupportsRowCards`, otherwise the rules of D525 choose.
- A `RowCard` names the columns the title is made of, the subtitle, the
  boolean columns gathered into one list of what is true, and the columns left
  off the card. Values are read by their column's type category: a boolean, a
  number, a moment with its offset, JSON.
- **A section may be read when opened.** `SectionBlock.deferred` names a node
  and a representation; the section has no blocks of its own, and the client
  reads that content only when the reader opens it. The first one is a
  routine's definition: `pg_get_functiondef` of one routine, which costs a
  query per routine and is not wanted for a whole page.

## PostgreSQL first

Routines, roles and tablespaces open as cards; processes, settings and
extensions open as tables and may be switched. The routines report gains its
`oid`, which names the routine's definition (`pg_dataplayer.routines.<oid>`)
and is left off the card. An aggregate has no definition PostgreSQL writes
out, and says so.

## MySQL and MariaDB

Users, routines, triggers, events and engines open as cards; processes,
variables and status, long lists of a name and a value, open as tables and
may be switched. `SHOW CREATE` writes a routine's, a trigger's and an event's
statement whole, and is read per card when *Definition* opens, as PostgreSQL's
is. These reports have no number naming a row, so the definition's id carries
the database and the name as a JSON list, which holds a backtick or a quote
in a name without escaping of its own; a `RowDeferred` names several columns
for that. MySQL hides a routine's body from an account that neither defined it
nor may read every routine, and the card says so.

## What may be done from a card

A first version left every action in the table, and Processes and Roles lost
what they had there when read as cards. Now a card carries its row's commands
(D70) in its head, and the panel's head the actions over the rows (D79), run
by the same code the grid runs. The page carries the commands and, per card,
only the values of the columns they read (`row_keys`), so a hidden column still
names its row. Actions over picked rows (D209) need ticks on cards and stay in
the table until a report that has them opens as cards.

## Every other source

Decided by one rule rather than one review a source, at the owner's request: a
list of things gets cards, opened as them when it is short and each row is read
whole, and offered beside the table when it is long or read down a column.
Columns holding a statement the report already read are drawn as code on the
card (`RowCard.code`) rather than read again when opened, which a deferred
section is for.

## Names and values as one card

A first pass left reports of names and values as tables alone, since a card a
pair is a line with a border. The owner found two things wrong with that. A
button there in one report and missing in the next is a rule the reader has to
guess. And these are the reports most worth drawing well: SQLite's file, a
cluster's overview, an engine's versions are the passport of the thing, which a
table of strings shows least well.

So every report may be read as cards, and a report of pairs is one card. What
was weighed:

- **One card, its values guessed.** Every such report at once, with no work a
  report; a size, a moment or a count still read as text where its name or form
  does not say so. Kept as the floor.
- **A layout a report.** Groups, the title from a pair, tones for what says all
  is well. Work for each, worth it where the report is read whole. Done for the
  passports, the reports of a single thing.
- **Pairs rewritten as typed values by each source.** The truest reading, and
  a change to every report's rows, the table's included. Rejected: the table
  keeps its two columns of text, which filters and downloads rely on.

The card reads the whole report rather than the grid's page, up to the ceiling
a read has; a card cut at twenty pairs would be a page of a passport. Numbers
that are labels — a port, an id, a version — are not guessed as counts, since
they would be drawn with a separator of thousands.
