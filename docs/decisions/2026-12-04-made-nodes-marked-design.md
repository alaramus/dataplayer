# What an action made, marked in the catalog

Date: 2026-12-04. Decision D536.

## Why

After an action the catalog reads again the branches the server named
(`reload_node_ids`) and shows them as they are now. Nothing on screen says
which row is the new one: a file uploaded into a folder of twenty like it had
to be found by reading every name. The catalog already knew how to point at a
row — "Show in catalog" outlines it for a few seconds (D112, D205) — but only
for one node it was told about from a tab.

`ActionResult` had a field for this, `created_node_id`, filled by about thirty
actions and read by nothing on the client. It named at most one node, and the
file actions — upload, paste, new folder, new file, rename — never filled it.

## What was weighed

- **The client guesses what is new** by comparing the level before and after
  the reload. No API change, but a replaced file, a rename onto a name that was
  there and a level read by somebody else in between all guess wrong, and it
  is a computation the server can do exactly. Rejected.
- **Keep `created_node_id` and add a list beside it.** Two fields for one
  question, and the single one would still be read by nothing: its comment
  promised a client that *offers* to open what was made, which was never
  built. Rejected.
- **One list, `made_node_ids`, in place of `created_node_id`.** Every action
  that makes nodes names all of them; one that makes one names one. Chosen.

## What it names

- **Every node made, and the new id of every node renamed.** Upload names the
  file under the name it was kept as, `report (1).csv` when both were kept;
  paste names each node where it landed; a new folder, file, archive, bucket,
  schema, database, keyspace, collection, table, topic, queue, Redis key or
  znode names itself; a CSV loaded as a table names the table.
- **A rename is named once.** Where an action answers with a `replacement`,
  the model adds `replacement.new_node_id` to the list itself, so the thirteen
  renames and moves that already said it do not say it twice.
- **The source's own ids** (D21). The client marks the rows whose ids are in
  the list and takes none of them apart.
- **A set done one request per node** merges the lists, as it merges the
  branches to read again.
- **What an archive unpacked into its own folder** is that folder; unpacked
  beside the archive it names nothing, because unpacking counts what it
  wrote rather than listing it.

## Where the rest comes from

- **A paste between connections done in the request** answers with
  `made_node_id` already (D178); the client puts it in the list.
- **A transfer** records each item's `published_id` as it arrives (D178). When
  a transfer the tab started has ended, what arrived is handed to the
  destination's catalogs with the reading it asks for. Not while it runs:
  rows lit as files arrive would flicker for minutes.
- **A copy of tables** used to compose each copy's id as `place.name`, which is
  wrong for a DynamoDB table (its id is its name), for a Spanner table pasted
  into a database (the id holds the default schema) and wherever the place
  named was a table. `SupportsTableCopy.copied_node_id` makes the destination
  say it.

## On screen

- The mark is the reveal's outline, its three seconds and its fading; the
  catalog's mark became a set, and "Show in catalog" is a set of one.
- It is set after the branches have been read again: before, it would fall on
  rows that are not drawn yet.
- Only rows the level draws are marked. A level walked away from, a filter or
  a search hiding the rows, a branch of a tree nobody opened: nothing is
  marked, and nothing walks, opens a catalog or clears a filter to show it.
  Two hundred pasted, forty drawn: forty marked, the first scrolled to, no
  count.
- Reading a level again after an action keeps its filter, as it keeps its
  ticks. Before, the reload cleared the filter, which both showed rows the
  user had put out of sight and made "hidden by a filter" impossible to honour.
- The key space's tree draws the same outline on its rows; a pointing from a
  tab still lands on its selection.
