# The foot of the screen

The bar at the foot of the screen, holding what hangs off nothing else, and
the card above it where what is watched beside the work opens. The panel
engine and the columns are [workspace.md](workspace.md); notifications are
[notifications.md](notifications.md).

Decisions here: D69, D143.

## D69. The bar at the foot of the screen holds what hangs off nothing else

Almost every button hangs off the thing it acts on: a table's commands are in its
grid, a node's are in the catalog's menu, a connection's form opens from its row
or from the icon of its tab. A few have no such thing — a query console is written
against a connection and belongs to a person, so there is no node whose toolbar it
could live in. Those go in the bar at the foot of the screen.

Consequences:

- **One rule, in one place.** A command is enabled while a connection is being
  read and that connection can do the thing; otherwise it stays in the bar, greyed
  out, its tooltip naming which of the two is missing.
  `features/workspace/commands.ts` is that rule as plain functions, tested without
  mounting anything; `CommandBar.vue` only renders it.
- **Shape before content.** Hiding what does not apply would make the bar change
  as somebody walks about, which is a bar they have to read every time. The same
  reason the catalog's action menu greys out rather than shortens.
- **The bar does not repeat which connection it is about.** Two places already say
  it — the marked row in the connections column and the tab of the catalog being
  read — so a third copy only took room from the commands. Each tooltip names the
  connection instead, answering the doubt at the moment a button is aimed at.
  Which connection is read is `activeConnectorId`, derived from the layout tree
  rather than kept beside it.
- **What is open and not on the screen is on this bar too.** A window put aside
  (D92) and a column put aside are the same fact about the screen, so they are
  drawn as one shape, `AppTaskbarItem`, in one row. A column is named by its role
  rather than by its active tab: it is part of the window and not a document, and
  a button whose word changed as the tab behind it changed could not be aimed at
  twice. The words — "Navigation", "Data" — and the icon beside each are
  `sectionLook` in `features/workspace/panels.ts`, the one table to edit to rename
  a column; the engine only asks it, and a role it does not name is a column that
  cannot be put aside at all.
- **Whether a command applies is the source's own answer**, never a branch on the
  adapter type (D62). Copying a database out is the example: a driver that can name
  a program to dump it declares the capability, and one that cannot does not.
- **What acts on the open connection sits in that connection's menu.** Copying a
  database out is a line there, last of the client's own, drawn only for a source
  that declares the capability and greyed out with the server's reason when the
  machine cannot run a dump (D87). It is not in this bar, which holds what belongs
  to the person and to the server.
- **The library of queries is not a connection's.** It belongs to a person and
  outlives the connections in it (D65), so it is never greyed out: what it says
  changes — which connection it would open against, or simply what it holds —
  and pressing it always opens.
- **"Not asked yet" is not "no".** Three states rather than two, because half a
  second of "this source does not run queries" about a PostgreSQL connection is a
  worse answer than saying nothing.
- **The library opens filtered to the connection it was opened from**, when that
  connection runs queries. The filter and the chosen place are module state
  (`features/queries/library.ts`), kept while the panel at the foot is hidden.
- **What is about the machine stands at the other end of the bar.** The services
  this server runs belong to the person rather than to whatever is open, so their
  button sits apart from the connection's commands. It opens them in the panel at
  the foot of the screen (D143), empty or not, and while a job is working it says
  the step: once the window that asked for a service has closed, this is the only
  place a start is visible.

Known deviations:

- **The right half holds only the services.** What a status line is usually also
  for — what the last request cost — is still not said anywhere.
- **A disabled command explains itself only on hover.** The tooltip hangs off the
  slot around the button, because a disabled Quasar button takes no pointer events;
  on a touch screen there is no hover and therefore no reason.

Spec: [The bar at the foot of the screen](../decisions/2026-09-02-connection-command-bar-design.md)

## D143. What is watched beside the work opens in a card at the foot of the screen

Some tools are watched while working rather than worked in: what the server runs,
terminals ([D149](terminals.md)) and the library of queries. A window covers the
work and has to be moved off it, and a column is a role panels are dragged to. So,
as in an IDE, they open in one card along the foot of the screen, between the
rails and under whichever space is shown.

Consequences:

- **One tool at a time, switched by its rail button.** Pressing it shows the tool,
  replacing another; pressing it again hides the panel, as does the button in the
  card's head. The rail button is drawn pressed meanwhile.
- **The button is always pressable.** An empty tool says it is empty; a greyed-out
  Services button left nobody able to learn where services live.
- **The height is dragged by the gap above**, like a column's width, and kept per
  browser with the open tool. The columns keep 160 px whatever was stored.
- **The tools are one registry**, `bottomTools.ts`; the state is `bottomPanel.ts`,
  pure, and `useBottomPanel`, shared by the button and the card.
- **The query library is a tool here, not a tab.** It used to be a panel in the
  navigation column. A stored layout or tab group that still holds that tab drops
  it (`isRetiredPanel`) rather than being refused whole. Its rail block has a new
  id, `queries-library`, so an arrangement stored with it on the top rail does not
  keep it there. The panel is wide and low, so its places, the new-query button,
  the connection and the search share one row above the list.
- **What a tool opens goes to Data.** A console opened from the library shows the
  Data space, as anything opened from another space does.

Spec: [The panel at the foot of the workspace](../decisions/2026-09-18-bottom-panel-design.md)
