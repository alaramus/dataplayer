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

## Not done

Actions over a row (D70, D79) stay in the table; a card does not carry them.
Other sources' reports are decided one source at a time.
