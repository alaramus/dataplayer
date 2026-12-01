# Documents as cards

Date: 2026-11-30. Decisions D525, D526.

## Why

A page of documents (D295, D459, D519) draws each document as its JSON tree.
That is exact and editable, but a reader looking for what a document is about
reads every brace. MongoDB's `sample_mflix.embedded_movies` shows it: a film's
title, year and plot sit among `tomatoes.viewer.numReviews`, a date written as
`{"$date": {"$numberLong": "-2085523200000"}}` and three vectors of 6 and 8 KB
of base64 each.

Docker, Kafka and RabbitMQ already open as views (D419, D444): a closed set of
blocks built by the source and drawn by one panel that knows no source. Those
views are written by hand for documents whose shape the adapter knows. A
collection's documents have no shape anybody knows, so a hand-written view is
impossible; a rough one built by rules is not.

## What was weighed

- **A JSON-to-HTML library** (json2html and the like). It renders nested
  tables, which is the tree again with more borders. Its HTML is built from
  data nobody here wrote, which opens a way for a script into a page that has
  none today, and it is drawn past the kit, the theme and the checks on
  colours and spaces. Rejected.
- **Rules on the client.** The page already carries the tree, so the cards
  would cost no bytes. But the same reading of a notation would then live in
  two places, and an agent or a share link could not have the cards. Rejected
  for the server.
- **Rules on the server, into `DocumentView`.** The cards are views like any
  other: the theme, the copy button, moments with "how long ago", bytes in the
  reader's units, a sensitive value hidden, the ceilings, all for nothing. The
  rules read the tree the page already built from its notation, so no source
  writes a line. Chosen.
- **A model choosing the layout.** It would guess better, but it sends the
  documents to a third party. Left for later, behind the connection's policy
  on third parties (D135).
- **Rules per document or per page.** Chosen per page: when one document's
  title comes from `name` and its neighbour's from `title`, or fields arrive
  in the order each document was written, cards of one collection stop
  looking alike. MongoDB keeps a document's fields in the order they were
  set, so `num_mflix_comments` is first in one film and last in the next.

The picture is weighed apart in D526.

## Decision

**D525.** A page of documents may be drawn as cards. The client asks for them
with `DocumentsRequest.cards`; each `DocumentItem` then carries a `view`, a
`DocumentView` built on the server by one module,
`app/adapters/document_cards.py`, from the item's tree and the page's
`notation`. No source has code for it: a source that answers documents has
cards. The tree and the text still arrive, since editing, Copy and Clone read
them, and the page is bounded by its size as before.

The module reads in two steps.

1. **A notation is read into plain kinds.** Extended JSON: `$oid` as an
   identifier; `$date` from `$numberLong` or ISO text as a moment; `$numberInt`
   and `$numberDouble` as numbers; `$numberLong` and `$numberDecimal` as
   numbers only while they fit a double exactly, otherwise as their text (D23);
   `$binary` of subtype 9 as a vector whose first byte names the element type
   (`0x03` int8, `0x27` float32, `0x10` bits) and whose length gives its
   dimensions, of subtype 4 as a UUID, otherwise as bytes; `$timestamp`,
   `$regularExpression` and the rest as code. DynamoDB JSON: `S`, `N`, `BOOL`,
   `NULL`, `M`, `L`, a set of strings or numbers as a list, `B` and `BS` as
   bytes. Text that reads as an ISO date and time is a moment in either.
2. **A page is planned, then each document drawn by the plan.**
   - **Title**: the first of `title`, `name`, `label`, `displayName`,
     `display_name`, `subject`, `headline` that is text in at least half of
     the page; otherwise the item's `title` (D519) or `_id`.
   - **Summary**: the first field named `plot`, `description`, `summary`,
     `abstract`, `excerpt`, `about` or `bio` that is text in half the page.
   - **Picture**: a field whose address names an image in half the page, by
     its name (`poster`, `image`, `avatar`, `thumbnail`, `logo`, `photo`,
     `picture`, `cover`, `icon`) or by its extension (D526).
   - **State**: a field named `status` or `state` whose word the module knows
     (`active`, `running`, `ok`, `failed`, `error`, `pending`…) gives the
     header's state and tone; an unknown word is neutral.
   - **Order**: the page's fields in the order of their first appearance, so
     every card lists them alike.
   - The header holds the title, the summary as subtitle and the state. The
     identifier follows the fields as code.
   - **Fields**: plain values of the top level in the page's order, the first
     eight in a fields block and the rest in a collapsed section *More
     fields*. A number in a field named `id` or ending in `_id` or `Id` is
     text, since it is an identifier, not an amount (D420). A short list of
     text or numbers is a list of chips.
   - **Sections**: an object becomes a section, collapsed past the first two;
     sections do not nest (D420), so what lies deeper is a field whose label
     is its path, `Viewer › rating`. A list of objects alike is a table with
     the union of their keys as columns, at most twelve; a value nested in a
     cell is short JSON as code. Text longer than 160 characters is a
     collapsed section of its own. Vectors, bytes and lists of more than 30
     numbers are gathered into one collapsed section *Vectors and binary*,
     each said as "vector, 1,536 × float32" or by its size, never drawn.
   - **Sensitive**: a field whose name holds `password`, `passwd`, `secret`,
     `token`, `api_key`, `apikey` or `private_key` is drawn as a sensitive
     pair (D421).
   - **Anything else** — a list mixing kinds, a value past the ceilings — is
     code holding its JSON, cut at the view's ceilings with `truncated`.

Labels are the field's name made readable (`num_mflix_comments` →
"Num mflix comments", `numReviews` → "Num reviews"); they are the
document's words, not the application's, so they are not translated. The
module's own words — *More fields*, *Vectors and binary*, "vector, N × type"
— go through `say()`.

The documents panel gets a switch between *Tree* and *Cards* in its head,
kept per collection. (Corrected while building: the page size is one choice
for every collection, so "as its page size is" was wrong; the switch is one
button showing what it turns the page into.) A card has the same Copy, Edit,
Clone and Delete as a tree, and Edit opens the same editor: the card is a way
of reading, never of writing.

**D526.** A view value may be an address outside the application or a
picture.

- **`url`** — an `http` or `https` address, drawn as its host with an
  outward icon and opened in a new tab without an opener or a referrer. Any
  other scheme is text. `link` stays a node of the same connection (D419).
- **`image`** — an address that names a picture. It is drawn as a frame
  naming the host and is loaded only when the reader asks, per picture,
  since loading it tells that host that somebody opened the document. Once
  asked, it is an `<img>` with no referrer, at most 96 by 140 pixels on a
  card, opening full size in a new tab. Nothing is fetched or kept by the
  server.

## Known limits

- The rules guess. A collection whose title is `slug` or whose picture is
  `img_url` gets no title or picture; the tree is one click away and the
  rules can grow. Hints stored per collection ("the title is X") are the
  natural next step and are not part of this.
- A vector of numbers in plain JSON is recognised by its length alone; a list
  of 31 prices is drawn as a vector.
- The cards for a page of 100 large documents roughly double what the page
  sends.

## Slices

1. **Reading and planning.** `document_cards.py`: notations read into plain
   kinds, the page's plan, a card per document, under the view's ceilings.
   Unit tests with an `embedded_movies` film, a DynamoDB item with sets and
   bytes, a page whose documents disagree on their fields, numbers past a
   double, a sensitive name, a deep and a huge document.
2. **The request and the answer.** `DocumentsRequest.cards`,
   `DocumentItem.view`; the route builds the cards after the source answers.
   Tests through the API on MongoDB and on DynamoDB Local, the cards absent
   unless asked for; the client regenerated.
3. **Outside addresses and pictures** (D526). `url` and `image` in
   `views.py`, `ViewValue.vue` and the `/ui-kit` sample; a picture loaded only
   on asking, without a referrer; unit tests.
4. **The panel.** *Tree* and *Cards* in the documents panel, kept per
   collection; a card drawn by the view's blocks under the document's own
   commands. A Playwright scenario on MongoDB's demo collection.
5. **The guide and the architecture.** The user's guide page on documents;
   D525 and D526 in `docs/architecture/sources/views.md`.
