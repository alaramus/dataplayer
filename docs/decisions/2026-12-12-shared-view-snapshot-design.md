# Sharing a snapshot of a view

Date: 2026-12-12. Settles D552, an addition to D58–D61.

## The goal, as stated by the user

Keep the live share link exactly as it is, and add a second kind beside it:
press Share on a grid, and instead of an address to the live view, send a
copy of what is on screen — those rows, those visible columns, nothing else.
The recipient opens it and sees that page, without being given the
connection, its catalog, or any other table.

Two scope decisions were made with the request:

1. **Only what the sender sees.** Not every row matching the filters: the
   page currently on screen, with the columns currently drawn.
2. **Accounts first.** The recipient signs in with an installation account,
   but needs no grant on the connection. Opening a snapshot with no account
   at all is a later, separate task with its own decision.

## Why this is a snapshot and not a narrower grant

The original shared-view spec deferred exactly this design until a
recipient who must not hold a grant appeared. That recipient has now
appeared, and the request is for the frozen copy, not for a second
dimension of grants: node-scoped grants remain a different contract
(catalog filtering, the D33 funnel, `node_id` stability), and neither was
built here. The live link, its request flow and D58 are untouched.

A snapshot link is the one place where D58 inverts: the link does carry
something — the captured rows. It is therefore a credential in the weak
sense: anyone signed in who holds it can open those rows, and deleting the
link is what closes it. The dialog says both halves out loud, where the
live link says the opposite.

## What is captured, and how

Creation is an explicit act, never a side effect of opening the dialog:
capturing reads the source, and a source may charge for the read. The
dialog offers the two modes side by side; the live link keeps its current
automatic creation, the snapshot is made by pressing its button.

The server re-reads the page under the sender's own standing (`read`, the
same the grid itself needed), through the one door to a live source:

- the fetch is the grid's own request — its filters, its sort, its page
  size — at the sender's current page. The page number travels only in
  the capture request; the stored view still carries no page, as D59
  settled for live links.
- only the columns drawn in the grid are kept, in drawn order, with the
  type the grid draws them by. A hidden column's values never enter the
  stored copy, so the recipient cannot unhide what the sender hid.
- a source that asks about money first (D490) is asked before anything is
  read, and the sender's accepted `spend_bytes` is honoured on the retry.

Bounds are a fetch page's bounds, because a snapshot is a grid page:
`page_size` rows at the `MAX_LIMIT` ceiling, and a byte ceiling over the
serialised capture. A page over the byte ceiling is refused, not
truncated: a snapshot that quietly dropped rows would stop being "what
the sender sees", which is the whole of its promise.

The capture is stored beside the share record (`ShareSnapshot`: columns,
rows, `captured_at`), validated through a typed model on the way in and
out like the view body. It is never deduplicated: capturing again later
is a new copy of a page that may have moved, so each creation mints its
own address.

What is *not* promised: atomicity. The capture is one fetch, so it is as
consistent as one page read is; no source transaction is held open for it.

## Opening a snapshot

Resolving a snapshot token answers a third state beside D60's two:
`snapshot`, carrying the labels, the sender's view (for its layout), the
captured columns and rows, and when they were taken. It carries no
connector or node id — there is nothing a reader could ask the source
with them, and nothing is asked: no grant is checked, no catalog is
walked, no tab is opened. The landing screen draws the captured page
read-only, with the sender's column order, widths and pins, and says when
it was captured.

Consequences kept deliberately:

- Opens are recorded as for a live link (D59): who reached the copy is
  still the question the log answers.
- Renaming or dropping the node, switching the connection off, or the
  author losing their grant do not close a snapshot: the rows are already
  copied. The author can still take their own link back, and the owner
  any link to the connection; deleting the connection deletes its shares
  and their captures with them.
- No expiry in this step. The copy lives until the link is deleted, as a
  live link does; giving it a lifetime belongs with the later task that
  opens snapshots to readers with no account, where the token is the only
  credential there is.

## Where the code goes

Backend: `ShareSnapshot` beside `Share` in `app/shares/models.py`, the
typed capture in `app/shares/view.py`, creation and the third resolved
state in `app/shares/routes.py`, capture and lookup in `app/shares/crud.py`,
one migration. The capture goes through `connectors.access.resolve_source`
like every other read; no adapter learns that snapshots exist.

Frontend: the dialog gains the mode choice (live links unchanged, the
snapshot created only on pressing its button, with the cost confirmation
a download already has); the landing page gains the snapshot branch,
drawn by the shared tabular presentation fed from the capture.

## What the tests have to cover

Backend: a snapshot captures only the sender's page and only the drawn
columns, re-read server-side (the rows the client never sends); it opens
for a signed-in reader with no grant and sends no connector or node id;
deleting the link closes it; making one needs `read`; an unknown column
is refused; a cost question is asked before anything is read and honoured
on the retry. Frontend: the captured page maps to the read-only grid
exactly (columns, rows, layout), and the landing renders the third state
without touching the workspace.
