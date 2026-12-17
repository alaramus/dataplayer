# A view of a document

For a source that describes a node through a bounded JSON document or typed
protocol facts — Docker's inspect, an API resource, or a topic's metadata —
and wants to say what those facts mean. How a node opens at all is
[content.md](content.md) (D47); the JSON tree beside a view is D295 there.
Docker's views and pages are D422–D423 in [docker.md](docker.md).

A page of documents drawn as cards built by rules rather than by its source is
D525; an address outside the application and a picture as values are D526; a
JSON file's records drawn by the same rules are D535; a page of a relation's
or a report's rows drawn by them is D543.

Decisions here: D419, D420, D421, D424, D444, D445, D525, D526, D535, D543.

## D419. A node may open as a view of its document

**`view` is a representation kind** beside `tree`, declared in a node's ordered
`representations` (D47) like any other. When the source has a suitable bounded
JSON document, it declares the view first and that document second:
`[view, tree]`. A view over protocol facts with no source JSON document may be
the only content representation (D444); the source does not invent a JSON tree.
A node without a view opens as before.

- **The source builds it.** `read_content` with `representation="view"`
  answers a `DocumentView`, a member of the content union, from the same
  document it answers as `tree`, or from the bounded typed facts it already
  reads when there is no JSON document. No second request to the server it reads.
- **The client draws it knowing no source.** `ViewPanel`
  (`features/content/view/`) renders any `DocumentView` by its blocks, with no
  code per source type, node kind or field. A new source's view is a function
  in its adapter and no client change.
- **The document is one click away.** The view's head has a button for each
  other representation the node declared, in the source's words: **As JSON**
  for `tree`. It opens a tab of its own named `<node> — <title>` (D424); the
  view's tab stays. A content panel carries the node's `representations` only
  where one is a view, so a stored panel of any other kind is unchanged.
- **Other pages open separately.** A `DocumentView` may carry source-owned
  `pages`, each with a node id, title and ordered representations. `ViewPanel`
  draws one button per page and opens its preferred representation in a new
  tab named for the node and page. Because pages arrive with the view, a node opened from search or a link gets
  the same buttons without a client rule for its source.
- **A link opens what the catalog would.** A `link` value carries a node id
  of the same connection, never taken apart (D21); the client reads the
  source's path to it. A node without readable content shows its level in the
  catalog; an openable node opens by its first representation.
- **Read only.** A view shows; a node's actions are run as anywhere else,
  through the action's own window (D9). The ones the source puts over the
  view are D424.
- **Bounded.** At most 200 blocks, counting a section's children; a table of
  at most 500 rows; pairs and a list at most 500; a text value at most 16 KB,
  cut with `truncated` rather than refused. Past a ceiling the block carries
  `omitted`; when `tree` is also offered, the full source document remains one
  click away.

Known deviations:

- **Docker, Kafka and RabbitMQ have views**: Docker's container, image, volume
  and network (D422), Kafka's topic, and RabbitMQ's queue, stream and exchange
  (D444).
- **Docker pages are no longer catalog levels** (D423). Its nodes open
  directly on their view; the view advertises the separate table pages. A
  linked or searched Docker node resolves to the same view and buttons.

Spec: [A view of a document](../../decisions/2026-11-21-document-views-design.md)

## D420. The blocks of a view

`DocumentView` (`app/adapters/views.py`) is Pydantic with `extra="forbid"`
throughout, its blocks and its values discriminated unions, so a block the
client cannot draw fails on the server. Every word in it is the source's,
through `say()`; every value is already what is shown.

- **Header** — once: a title, a subtitle that is any value (Docker's image is
  a link) and an optional **state**: a word and a **tone** from `good`,
  `busy`, `warning`, `bad`, `neutral`. The kit turns a tone into the theme's
  colour (`stateTone` in `tokens.ts`, `AppStateTag`); neutral is muted text,
  not a fifth message colour.
- **Section** — a title and blocks under it, possibly `collapsed` when it
  opens. Sections do not nest: the type of a section's children leaves the
  section out.
- **Fields** — labels and values. A value is one of `text`, `code`
  (monospaced, with a copy button), `number` with an optional unit, `bytes`
  (the reader's units), `moment` (date and how long ago), `duration`,
  `boolean`, `state`, `list` (chips), `link` and `empty` (a dash, so "not set"
  is told from "not shown").
- **Pairs** — names and values, filterable past twenty; a pair may be
  sensitive (D421).
- **Table** — named columns and rows of values, one per column, checked. An
  empty table keeps its columns and says it has none.
- **Notice** — a sentence with a tone.

A block is never a layout instruction: no widths, no columns of the page. A
number that is an identifier — a port — is sent as text, since a number is
drawn with the reader's grouping.

Where it lives: the blocks read the client's types, so they sit in
`features/content/view/` beside the panel; what any screen could use — the
state with its tone — is in the kit as `AppStateTag`. The `/ui-kit` showcase
draws every block and value kind from `sample.ts`, which the unit tests mount
too.

Spec: [A view of a document](../../decisions/2026-11-21-document-views-design.md)

## D421. A sensitive value is hidden until asked for

The source marks a pair sensitive; the view draws it as dots with an eye that
shows it, and its copy button works only once it is shown. A filter over the
pairs never matches a hidden value, which would say what it is.

This hides from a glance, not from a reader: the value arrives with the view,
and the JSON beside it shows it plainly. That is no new exposure — whoever
opens the view can open the JSON — and the guide keeps saying that anybody
the connection is shared with sees a container's environment. Withholding the
value from a grantee would be a decision about the document itself, not about
views.

Spec: [A view of a document](../../decisions/2026-11-21-document-views-design.md)

## D424. A view's head: icons, the node's actions, separate tabs

Every command in a view's head is an icon whose title is its tooltip and its
accessible name, as the workspace's toolbars are. In order: the node's
actions, the other representations, the pages, then the panel's own reload,
reveal and window.

- **The source names the pictures.** `ViewPage.icon` is a Material Symbols
  name; a page without one is drawn by its first representation's icon. A
  `NodeRepresentation` may also name its icon; otherwise the client uses the
  representation kind's icon (`REPRESENTATION_ICONS`). The title remains the
  tooltip and accessible name. These are Material Symbols names, not source
  specific frontend rules. Docker's Logs is `receipt_long` and Processes
  `dns`, the pictures of the workspace's own logs and services.
- **Actions over the view.** An action declaring `in_view` (and an `icon`) is
  also drawn over the view of a node it is applicable to, asked by
  `readActions` for that one node. It opens the same window the catalog opens
  (`ActionDialog`), or the connection form for one that prepares a
  connection. An action may also name its `view_group`, an id compared and
  never read: the head draws a rule between commands of different groups, so
  a family the source orders together ends with a line without the client
  naming its members — Docker's lifecycle verbs are one group and its Open as
  connection another. The catalog keeps it: a ticked set is still acted on there.
  After it is done, a single result's `open_node_id` is opened through the
  source's node path in its preferred representation, as in the catalog. The
  catalog hears of the change and the view reads the node again; a node now
  answering 404 closes the tab rather than leaving one that cannot be read.
- **Every other representation opens a tab of its own,** named
  `<node> — <title>`, as a page does: the view and its JSON are no longer
  switched in one tab, and `switchRepresentation` is gone. One binding still
  draws both kinds, so a tab stored before this opens as it was saved.

The other viewers do the same with the representations they offer: a file's
editor, a tree, a SQL definition and a rendered document draw *View as table*,
*View as cards* and *View as text* as icons titled by the source's words, a
rule (`AppToolbarRule`) between the viewer's own commands, those
representations and the panel's reload, reveal and window. Commands of the
viewer itself — Save, Export, Contents — keep their words.

Docker puts each container's lifecycle verbs, Remove, Commit to an image,
Terminal and Open as connection over its view. The lifecycle verbs also act on
a Compose project, which has no view.

Spec: [A view's head](../../decisions/2026-11-22-view-head-design.md)

## D444. A view may stand alone when the source has no JSON document

A source may return structured protocol facts without owning a JSON document.
It offers `view` without `tree` in that case; an adapter does not serialize its
summary model merely to create an artificial raw JSON alternative. When an API
already returns a bounded JSON resource document, the source offers
`[view, tree, ...existing representations]` and both representations read that
same endpoint once per request.

- **Kafka topic** — librdkafka's metadata, offsets and topic configuration are
  typed protocol results, not a source JSON document. Its card is built from
  the same `KafkaTopicContents` facts as the existing node summary; the
  messages table remains an alternate representation.
- **RabbitMQ queue, stream and exchange** — their Management API answers are
  JSON resource documents. The card maps the already-read response into the
  existing summary facts and message counters, while `tree` keeps the API's
  JSON bounded at 4 MB. Their bindings or messages table remains an alternate
  representation.

The view's normal block ceilings still apply. A `tree` representation is the
place to inspect details omitted from a card when the source has one.

Spec: [Kafka and RabbitMQ document views](../../decisions/2026-11-22-source-document-views-design.md)

## D445. A representation may name its icon

`NodeRepresentation.icon` is an optional Material Symbols name used by the
generic view head for that representation. With no icon, `ViewPanel` falls
back to the established icon for its kind. The title remains the button's
tooltip and accessible name, and opening the representation is unchanged.
RabbitMQ uses `receipt_long` for messages and `hub` for bindings; Kafka uses
`receipt_long` for messages.

Spec: [Icons for view representations](../../decisions/2026-11-22-view-representation-icons-design.md)

## D525. A page of documents may be drawn as cards

A source whose rows are documents (D295) gets cards without a line of its own.
`DocumentsRequest.cards` asks for them; each `DocumentItem` then carries a
`view` built by `app/adapters/document_cards.py` from the item's tree and the
page's `notation`, after the source has answered. Tree and text still arrive:
editing, Copy and Clone read them.

- **Notation first.** Extended JSON and DynamoDB JSON are read into plain
  kinds: identifier, moment, number, text, list, bytes, vector. A `$numberLong`
  or `$numberDecimal` that a double cannot hold exactly stays text (D23). A
  BSON vector (binary subtype 9) is said by its element type and dimensions,
  never drawn.
- **Planned per page, not per document.** The title, summary, picture and
  state fields are each chosen once from known names, by what at least half
  the page holds; the fields are ordered by first appearance across the page,
  so cards of one collection look alike.
- **Drawn with the existing blocks.** Header; the first eight plain fields,
  the rest in a collapsed *More fields*; an object as a section, deeper levels
  as labels with a path; a list of alike objects as a table of at most twelve
  columns; long text, vectors and bytes in collapsed sections; a field named
  like a secret as a sensitive pair (D421); anything else as code.
- **Labels are the document's words** and are not translated; the module's
  own words go through `say()`.
- **A way of reading.** The documents panel switches between trees and
  cards, kept per collection; each card keeps the document's Copy, Edit,
  Clone and Delete, and Edit opens the same editor. The card and a node's view
  panel draw the same header and blocks (`ViewDocument`).

Known deviations:

- **Rules the spec left open.** A picture is the first field of the first
  block, and `_id` its last. A deeper list of objects becomes a section of its
  own named by its path, since sections do not nest. Long text and those
  deeper tables open folded and do not spend the two open places. A number in
  a field named `year` or ending in `_year` or `Year` is text, as an
  identifier is. ISO text without an offset names no zone and stays text.
  Sections past the block ceiling are left out with a notice saying how many.
- **One button, not a pair.** The documents panel's head has one button that
  shows what it turns the page into, a tree's `data_object` or a card's
  `view_agenda`, so it is not taken for Definition's `account_tree`. A page
  opens as cards until the collection is set to trees; that choice is kept
  per collection in the browser, the newest 200, while the page size stays
  one for all.

Spec: [Documents as cards](../../decisions/2026-11-30-document-cards-design.md)

## D526. An outside address and a picture as values

`url` is an `http` or `https` address drawn as its host and opened in a new
tab without opener or referrer; any other scheme is text. `link` remains a
node of the same connection (D419). `image` is an address naming a picture,
drawn as a frame naming its host and loaded only when the reader asks, since
loading it tells that host the document was opened; then an `<img>` without a
referrer, opening full size in a new tab. The server fetches and keeps
nothing.

Spec: [Documents as cards](../../decisions/2026-11-30-document-cards-design.md)

## D535. A JSON file's records may be drawn as cards

A `.json`, `.jsonl` or `.ndjson` file offers `cards` between its text and its
table: `[json, cards, table]`, `[jsonl, cards, table]` (D47). It is a content
representation answered by the explorer (`app/adapters/explorer/cards.py`), so
every file source has it and none has a line of its own; an archive entry has
it too (D53). `CardsContent` carries a page of `DocumentView`s drawn by
`plain_cards` in `document_cards.py`, the rules of D525.

- **The shape decides.** An array of objects, each line of JSON lines, the one
  array of objects among an object's values (its key said as `found_in`), or a
  lone object. Anything else is `refusal` with its reason and no items: a
  scalar, an array of scalars or of mixed values, several arrays of objects,
  JSON that does not parse, a line that is not an object, a file past the
  4 MB a JSON document is parsed whole under. An empty array is no records.
- **Plain JSON.** The notation `plain_json` reads no key as a type, so a
  `$date` or `$oid` in somebody's file is a field; ISO text with an offset is
  still a moment.
- **Paged as the viewers are.** `limit` and `offset`, one plan per page. A
  whole document is parsed per page under its ceiling and `total` said; JSON
  lines are read a page at a time under the JSON lines viewer's ceilings.
- **Read only, in a tab of its own.** The editor offers it beside the table and
  opens it as the table opens; the tab draws the documents panel's entry, card
  and pager (`features/content/documents/`) and no commands. A card with no
  title of its own is called *Record n* or *Line n*, so the entry draws no
  number beside the title: it would repeat the place.

Spec: [A JSON file's records as cards](../../decisions/2026-12-04-json-file-cards-design.md)

## D543. A page of rows may be drawn as cards

A node may declare `row_cards` beside `table`; whichever of the two comes first
is what it opens as. `POST /connectors/{id}/row-cards` takes the grid's own
`FetchRequest` and reads the page through the same read cache and key as
`/fetch`, so cards and table show one page under one set of filters and order.
`RowCardsPage` carries a `DocumentView` per row, drawn by `row_cards` in
`app/adapters/row_cards.py` with the rules of D525.

- **The source may lay a card out.** `SupportsRowCards.row_card(node_id)`
  names a `RowCard`: the columns the title is joined from, the subtitle, the
  boolean columns gathered into one list of those that are true, and the
  columns left off. Without one, the rules choose, and an untitled card is
  *Row n*. Values are read by their column's type category.
- **One tab, switched in place.** The grid's head has *View as cards* and the
  cards' head *View as table*; each replaces the tab with the other, as a
  workbook's sheets do, rather than opening a tab beside it (unlike D424).
  The choice is kept per node in the browser, the newest 200.
- **A section may be read when opened.** `SectionBlock.deferred` names a node
  of the same connection and the `sql` representation; such a section has no
  blocks, and the client reads the content only when it is opened.
- **A card offers what its row offers.** `RowCardsPage` carries the node's
  row commands (D70), filtered by the caller's access as `/fetch` filters
  them, and for each card `row_keys`: its values in the columns those commands
  read. They are drawn in the card's head and run as from the grid's corner.
  The actions a source offers over the rows (D79), a new role, are drawn in the
  panel's head. Both are run by the same composables the grid uses
  (`features/grid/useRowCommands.ts`). Actions over picked rows (D209) need a
  selection and stay in the table.

PostgreSQL's routines, roles and tablespaces open as cards, its processes,
settings and extensions as tables. A routine's card reads its definition,
`pg_get_functiondef`, from `pg_dataplayer.routines.<oid>` when *Definition* is
opened; an aggregate says it has none.

MySQL's and MariaDB's users, routines, triggers, events and engines open as
cards, its processes, variables and status as tables. A user is titled
`user@host`, and its lock, role and expired password, kept as `Y` and `N`,
are one list of what is set; `password_expired` would otherwise be hidden as
a secret by its name. A routine's, a trigger's and an event's card reads its statement
by `SHOW CREATE` from `\system/definition/` and the values naming it as a
JSON list, the routine's kind first and a trigger's or an event's before the
list; the object is looked for in `information_schema` first, so one dropped
since is a missing node, and a body the server keeps from this account says
so rather than showing nothing.

**Every report may be read as cards**, so the button is never there in one
report and missing in the next. A list of things with several columns is a
card a row; it opens as them when it is short and read one thing at a time
(users, roles, nodes, triggers, datasets), and as a table, switchable, when it
is long or scanned down a column (processes, events, sizes, metrics). A
statement a report has already read — SQLite's trigger SQL, DuckDB's macros
and sequences, a ClickHouse mutation's command, a job's or a query's text — is
a `RowCard.code` column, drawn monospaced with a copy button. TimescaleDB's
reports are PostgreSQL's and are found by `row_card` beside them.

**A report of a name and a value per row is one card, its passport**
(`SheetCard`, `sheet_cards.py`): a card per pair would be a line with a border.
The route reads the whole report for it, the first `MAX_LIMIT` rows under the
table's filters and order, and answers `single`, so no pager is drawn; past
that, a notice says the table holds the rest. Each value is read as what it
is: a whole number as a count, `true` and `false` as a flag, a moment, a JSON
list as chips, a name ending in `bytes` as a size; a name holding `id`, `port`,
`pid` or `version` keeps its number as text, since a separator of thousands
would misread it. A layout may take the title and subtitle from pairs, group
pairs under titles (what no group names follows under *Other*), name a value's
kind where a guess would be wrong, and give pairs a tone — `0` partitions
without a leader is good, anything else bad — one of them shown in the card's
head. A report of one column is one card of its values as chips, with one state
for all of them: SQLite's integrity check is good only when every finding is
`ok`.

Passports laid out by hand open as their card: SQLite's file, DuckDB's
database, Docker's engine, Kubernetes' overview, GKE and EKS, Kafka's cluster,
RabbitMQ's overview, Redis's server, SSH's connection and filesystem, and
ZooKeeper's server. Long lists of pairs — MySQL's variables and status, a
broker's settings, Redis's settings, ZooKeeper's counters — open as a table and
may be switched to their card. Every other report of Kafka, RabbitMQ, Redis,
SSH and ZooKeeper is a sheet by default. An exchange's reports are short
passports and open as their cards; its status is good while it says `normal`,
compared in English and as the source words it.

Spec: [A report's rows as cards](../../decisions/2026-12-05-report-row-cards-design.md)
