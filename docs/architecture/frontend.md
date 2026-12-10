# Frontend

How a screen is built and where state lives. The panel engine, the layout and floating windows are in
[workspace.md](workspace.md); the grid, its downloads and its charts are in
[grid.md](grid.md); 2D and 3D graph viewers are in [graphs.md](graphs.md);
the component kit, its tokens and the scale of type, heights, icons and text
colours are in [design-system.md](design-system.md).

Decisions here: D99, D131, D6, D7, D50.

## What exists today

Vue 3, TypeScript, Quasar, Vite, TanStack Query, Pinia. What the application
already does is recorded by the spec index and by git; this file keeps what
shapes the code of a screen.

```
frontend/public/icons/services/   the logo of a source type, one SVG per type

frontend/src/
├── client/              generated from OpenAPI, never edited by hand
├── shared/
│   ├── ui/              the component kit; tokens.ts, theme.css, metrics.css
│   │                    and layers.css turn meaning into props, colours,
│   │                    geometry and stacking; index.ts is the one import path
│   ├── api/             client setup, and one reading of an API error
│   ├── auth/            the current account and session, watched across tabs
│   ├── SchemaForm/      JSON Schema to form, framework-independent core
│   ├── windows/         floating windows — see workspace.md
│   ├── workspace/       the panel engine — see workspace.md
│   └── testing/         helpers for tests, not shipped by any screen
├── stores/              Pinia: client-side state only
└── features/
    ├── admin/           the administration page; users.ts is the account form
    ├── auth/
    ├── preferences/     what an account chose; checks.ts words a server-owned set
    ├── catalog/         the level list and key-space tree; nodes.ts maps each
    │                    catalog kind, the menu says what selected nodes admit
    ├── charts/          line, bar and pie views over one bounded page
    ├── content/         source editing, rendered documents, verified viewers
    ├── grid/            the data explorer — see grid.md
    ├── structure/       a relation's columns, constraints and indexes
    ├── connectors/      the list of sources, source types, the connection window
    ├── shares/          links and access requests — see sharing.md
    ├── workspace/       panels and their roles; panels.ts is that table
    ├── dashboards/      the space that covers the workspace — see dashboards.md
    └── dev/             /ui-kit and /workspace-demo, dev builds only
```

## D131. Window forms use neutral surfaces and restrained borders

Grey surfaces, a distinct title bar, compact fields with persistent left-aligned
labels, and spacing rather than nested cards to group content. Borders belong
mainly to inputs and the window, and quiet separators distinguish major regions;
blue-tinted chrome and decorative accent stripes are out. Shared tokens and
components own the appearance, with Quasar as the base. The spec holds the
accepted visual example and the rejected directions.

- **`AppForm` supplies the compact form context** to the kit's text, numeric,
  file and select fields. It keeps a permanent label column and moves labels
  above the fields when the container is narrow, or always with
  `labels="above"` — a short form whose fields are of different kinds (the
  pipeline schedule's switch, choice, times and days) reads down one edge
  better than across a column half of them leave empty; companion actions stay beside
  the control, and the field wrappers keep their value types, errors and
  accessible names. Schema-driven rows keep their source-declared grouping and
  stack on a narrow form.
- **A window's border is a panel's**: 1px of `--dp-border`. The window in front
  is marked by a deeper shadow, not by a brighter border.
- **`layout="section"` is the standalone stack**, with shared padding and field
  spacing; the default embedded layout leaves both to its parent.
- **A form window's size is chosen, not measured.** A window whose content
  changes after it opens — a tab, a mode, an answer, a list, an optional field
  or an error — is `sizing="stable"` at a preset: `compact-form` 560 by 360,
  `medium-form` 560 by 440, `form` 560 by 580, `long-form` 560 by 620 and
  `wide-form` 900 by 600 for pairing columns. The smallest that holds its
  fullest state without a scrollbar on an ordinary screen is the right one;
  more scrolls in the body above a fixed footer. A window where nothing appears
  after opening stays content-sized. Which window takes which, and why, is in
  the [migration plan](../decisions/2026-09-20-ui-visual-migration-plan.md).
- **Labels are short enough for the label column**; what a longer one explained
  moves into a hint, a placeholder or the title. A window's only question needs
  no label column at all.
- **A read-only value is a read-only field** with its companion action, a copy
  as a rule; `monospace` sets a value read character by character in the mono
  face, where l and I must differ.
- **What belongs to a field without being one is `AppFormControl`** — a walk's
  trail and the list to pick its next step from — and stands in the control
  column under the field it answers to.
- **A list in a window is flat**, on the window's surface with quiet separators,
  and the window's one purpose is the footer's primary action.
- **Which column becomes which is `AppPairs`**: one pair to a row under a
  legend whose headings stand over their fields, a third column where there is
  one, a count at the legend's end, and a pair that fills nothing kept on the
  list, quieter and without its arrow. A narrow form keeps the pairs side by
  side and drops the arrow.
- **A banner inside `AppForm`** uses a status icon and semantic text on the form
  surface, and the composition provides that context rather than each message
  selecting it. Banners outside a form keep their existing presentation.
- **Form checkboxes align with the control column**, use neutral checked marks
  and reflow with the fields. Switches use the same neutral selected colour in
  forms and panels; a panel switch must not fall back to Quasar blue.
- **A choice among a few is `AppRadioGroup`**, each option with its meaning or
  the reason it is unavailable beside it; a select hides both until opened. In a
  form its label takes the label column and its marks are neutral, like a form
  checkbox's; without a label it spans the form and is named by `aria-label`.
  `q-radio` and `q-option-group` are forbidden outside the kit.
- **Pages of one place are `AppTabs`**: buttons in a row, the one shown on the
  grey `--dp-tab-current` ground. The connection window's pages and the queries
  panel's Favorites and History are drawn by it.
- **Actions carry the hierarchy, not the palette.** Primary is a neutral
  contrasting fill, secondary is neutral text, destructive keeps its semantic
  red, and a filled button has no decorative shadow. Chrome and default panel
  identity surfaces are grey, while user-chosen identity colours, data palettes,
  links and status colours keep their meaning. Compact fields use neutral borders
  and focus, errors keeping the error colour, and connection tabs use a quiet
  filled current state with a visible keyboard focus outline.
- **A connection check result opens in a popup over Test Connection**
  ([windows.md](windows.md)), so the form never moves and the window rectangle
  never changes; long details scroll within the shared operation-result
  height, and copy, dismiss and recovery stay available.

Known deviations:

- **The rollout is unfinished.** Windows the migration plan has not reached keep
  their earlier presentation, and workspace surfaces are still to come.

Spec: [Neutral window design and stable sizing](../decisions/2026-09-13-window-design-and-sizing.md)

## D99. A browser tab belongs to one backend context

The configured default and named server profiles are selectable before login
and from the footer. Profiles are shared in browser storage; the selection is
per browser tab. Changing servers performs a guarded full navigation, leaving
old requests and sockets in the old document. Editing a saved address never
retargets another running tab.

The canonical installation URL identifies a server. HTTP, WebSocket, download
and media URLs use it, including any deployment prefix. Tokens, workspace
layouts, source histories, grid/chart/graph state and query drafts are separated
by server. Legacy keys are pinned once to the original default server; a later
default change cannot inherit that server's credentials. Theme remains shared.

The public `/api/v1/utils/server-info` endpoint identifies the product and API
generation. A separate anonymous client checks a candidate before connecting;
login also checks compatibility. An unknown backend in a shared link requires
explicit selection. Old links belong to the configured default server.

Panel and window close guards run before switching. Server-owned work stays on
its server; unsaved editor changes and transactions are handled before leaving.
The server must allow the frontend origin through CORS.
The Servers control opens an inset panel at the left edge, matching Activity's
non-modal sheet. Its list and add/edit form stay in that panel.

Spec: [Choosing a DataPlayer server](../decisions/2026-09-04-server-profiles-design.md)

## D6. Server state lives in vue-query; Pinia holds only client state

Server data spread across Pinia stores, each with its own cache and
invalidation, falls out of step between them. Enforced by ESLint:
`src/stores/**` may not import the generated client or any feature.

A failed query is asked again only when asking again could answer differently.
vue-query's three growing retries suit a request that never arrived, not a 4xx
the server read and will refuse again — minus the two codes that are about the
moment. A source failure is a 502 whatever it was, so its kind decides: `auth`,
`config` and `locked` are settled. Opening a `.dump` in a file source once waited
five seconds for this, and a locked SSH key held a spinner over its own unlock
button for seven.

Spec: [The connector registry and the adapter contract](../decisions/2026-08-15-connector-registry-design.md)

## D7. The frontend is Vue 3 with Quasar

The value of the project is its backend architecture and end-to-end typing,
not its UI kit. The typed client generated from OpenAPI is kept — it does not
depend on the framework.

Spec: [The connector registry and the adapter contract](../decisions/2026-08-15-connector-registry-design.md)

## Checking the types at all

`vue-tsc` adds `.vue` to TypeScript by patching Node's `fs.readFileSync` while
it loads `tsc`. Bun's module loader does not read through it, so under the bun
runtime every component drops out of the program: as of vue-tsc 3.3 and Bun 1.4
that fails with `TS2307` on every `.vue` import (280 `.vue` files under Node, 0
under bun). `bun run` itself follows the `#!/usr/bin/env node` line and runs it
under Node; `bun --bun` does not. Vitest needs Node as well: under bun its jsdom
workers fail to start and no test runs. A separate trap: `vue-tsc --noEmit`
against `tsconfig.json`, which lists project references and `"files": []`,
reads no file and exits 0. `type-check` therefore runs `vue-tsc -b --force`,
under Node.

## D50. Markdown is rendered in the browser, and everything that becomes DOM is sanitised twice

`.md` and `.markdown` declare two representations under D47 — `markdown` first,
`text` second — so a document opens rendered and its source is one click away.
The server sends the text and nothing else: no HTML crosses the API boundary and
nothing is stored rendered. The ceiling is 1 MB, because a rendered document is
parsed and turned into DOM in the browser; above it the panel says it shows the
first megabyte.

The document is split at fence boundaries first, so a `mermaid`, `echarts` or
`svg` fence never reaches the Markdown parser. Prose is rendered by
`markdown-it` with KaTeX and task lists and sanitised at two levels that are not
duplicates: author-written raw HTML goes through DOMPurify at token level with
`style` forbidden, and the assembled result goes through it again, keeping
inline `style` only inside `.katex`. An `http(s)`, `mailto` or `tel` link opens
in a new window with `rel="noopener noreferrer"`, because following it in place
would take the application with it; an anchor is left alone; anything else
loses its `href` or `src` and is resolved against the source after mounting.
Images are lazy and send no referrer; `iframe`, `object`, `embed`, `form` and
`button` cannot appear. SVG, including Mermaid's under `securityLevel:
"strict"`, goes through the SVG profile with `script` and `foreignObject`
forbidden.

**Remote resources are blocked by default and the block is visible.** A document
can arrive from somebody else's connection through a read grant (D33), and a
remote image in it is a read receipt for whoever hosts it.

Rich blocks are bounded and lazy: a fence over 250 000 characters is refused, and
diagrams, charts, SVG and code mount through an `IntersectionObserver`. Code
fences reuse the editor's CodeMirror read-only and its `language.ts`, and both
take colours from `highlight.ts`, whose palette is theme tokens — CodeMirror's
default put dark purple keywords on a near-black ground. A fence named
`summary`, `warning`, `decision`, `risk`, `file`, `verification`, `command`,
`result` or `question` (optionally prefixed `callout:`) is a card with its kind,
an icon and a field list from leading `Key: value` lines; anywhere else it stays
an ordinary code block. `BlockChrome` gives every rich block one header: what it
is on the left, copy and save on the right, through `shared/clipboard.ts` and
`shared/download.ts`.

Prose is set once, by `ProseBlock`, for a document and for the agent's answer
alike, at `--dp-prose-font-size` (15px) with code at 14px. It is text to read,
so it is larger than the 13px of the chrome around it. The question in a chat
matches its answer.

Traps found by reading real documents:

- **Mermaid is not re-entrant.** It renders through one shared element and
  re-reads global configuration on every call, so ids and a queue live in module
  scope in `mermaid.ts`.
- **Mermaid writes labels into a `foreignObject`** unless `htmlLabels` is off,
  and that element is forbidden here. Without HTML labels it boxes every edge
  label in `rect.background`, which CSS scoped to the diagram hides.
- **ECharts draws an empty box for a series this bundle lacks**, so the option is
  asked first and the series is named in the block. Title and legend both default
  to the top; `normalizeLayout` stacks them and fills in only what was unsaid.

The renderer is built on two-stage sanitisation, fence splitting,
remote-resource gating and block ceilings; it has no tabs, share links or i18n.

Relative document references do not weaken D21. The client never joins a path
to an id: it walks every segment from the open node's source-issued path through
the one-level catalog read and copies the node it finds. A link opens that
node's preferred representation; an image must also declare `image` and travels
through D49's verified preview ticket. HTML/PDF export embeds every local image,
removes viewer controls and exports no script. Progressive rendering and embeds
remain out, and an allowed remote image stays an external reference in an
export.

Spec: [Markdown as a rendered document representation](../decisions/2026-08-31-markdown-document-representation-design.md)

## Screens

Behaviour a screen owns and a later change could quietly undo.

**Application shell.** The header, footer and narrow side rails share one
chrome background, including the gaps between workspace panels. The header
carries no application name: it opens with the page's own leading control —
on the workspace, one button that collapses the first panel of the space
being shown (the leftmost data column, the dashboards rail, or the
chat-history rail), each of which owns its collapsed state. That first
section keeps no chevron of its own; the rest keep theirs. Workspace
panels meet the shell directly with their own rounded corners: no enclosing
border or outer padding surrounds the collection. Ordinary pages retain a
rounded surface and document scrolling; filling workspaces scroll internally.
Rail width and corner radii live in `metrics.css`; the rails contain no commands.
The user menu's tooltip names the account it belongs to: the name where one
is set, the email and the role.

**Catalog.** A list of one level: a click opens what can be read and walks into
what cannot, a tick box picks a node without opening it, the first row goes back,
and the path above starts at a home button. The path's copy button copies the
level's own id from the root (`/reports/2026`; the root is `/`), never the
server, and is drawn only where folders are the source's own, as a storage's
are: a level the catalog draws to sort a source's nodes, as Kafka's Topics is,
has no path to paste. One menu in the head carries everything the source can do,
live for what is ticked and greyed for the rest, Details on every level of a
source that describes its nodes; see D9 in [sources/actions.md](sources/actions.md).
Download and every other action come from there — no screen has an
adapter-specific button. A destructive action asks one plain question naming its
target.

Rows share one set of columns — tick box, icon, name, grouping, search location,
measurement — so a name stands under a name. A report is the exception: its
caption would set the column width for every row, so it lays itself out and
gives its room up before the name does. A row the source owns — one a tick box
is drawn for — has its icon turn into a copy button of the same size under the
pointer or focus; a report, a section of reports or a level the catalog draws
has none, and the connection's mark stands in the tick column where a box would
be, so the column says which source the row belongs to rather than looking like
something missing. The head counts only those rows, and a level with none of
them shows neither the count nor the box that ticks them all. A kind is said by
the icon and never in words; a Timescale hypertable or continuous aggregate
carries the extension's mark. What a relation measures is always said: an
estimate, or `N/A` with a hint saying whether nobody analysed the table or it is
a view.

The catalog opens on the grouping the source named; otherwise on all of the
source's own groupings while there are few, and on the first while there are
many (`DEFAULT_GROUP_CEILING` in `useCatalogLevel.ts`). What groupings are called
is a table keyed by node kind in `nodes.ts`, so no screen asks which source type
it is looking at. Detected frameworks appear below the filter as labels from
schema metadata, so filtering rows does not hide them
([D98](sources/contract.md#d98-framework-detection-belongs-to-the-schemas-catalog-metadata)).

The filter keeps the ten most recent distinct queries per account and connector
in local storage, remembered on Enter, search or leaving an edited field, never
while typing. Focus opens them under the field without taking focus from it;
choosing one returns to the current level and filters; removing one leaves the
current filter alone.

**Files.** Upload stages what was chosen and sends it only from the action's own
button, one request per file; a name conflict offers Replace and Keep both, the
latter under the source-issued numbered name. Rename hides a file extension while
editing, keeps it when none is typed and confirms a change. **Connect folder**
opens the connection form with editable values the source supplied.

**Connections.** A connection is a row of its type's icon, carrying the dot of
the last check, and its name; everything else lives in the window the icon opens.
The gear in the connections head lays the list's own settings over the first
rows, so opening it moves no row, and pressing anywhere outside it (or
Escape) closes it: whether only active connections stand on the list — ones
the last check answered; switched off, failed, or not checked yet are all
inactive — and whether rows are grouped under their type's heading
(`adapter_type`, so every card of one type stands together). They are the
panel's view only — nothing here is saved on a connection or on the account;
they are remembered in this browser for this server, like the catalog's
groupings, and the strip itself starts shut. Pipelines
stands on this same column — one component draws the head's list, its filter
and its settings strip for both spaces — so its settings are the same ones,
as its filter already was. A type is titled from the adapter registry; while
that has not loaded, it stands under its own name.

A connection that belongs to somebody else arrives with `access`, so its window
shows options disabled, names who shared it and drops Apply, Delete and Share.
The one comparison the client makes is `atLeast` in `features/connectors/access.ts`,
whose scale is read off the generated client (D33 in [access.md](access.md)).

A connection's optional tab colour is saved by its owner. Every tab of that
connection is filled with it, text in whichever of black or white contrasts more;
a connection without one uses `--dp-panel-plain`, so a tab's shape never says
whether a colour was chosen. The connections column marks the row being read in
that colour whole and an open one in a wash of it; the hover wash is laid over
the fill, not instead of it. In a catalog the colour marks only the outline
pointing at a row after a table tab's icon was pressed. `connectorColorOf` reads
the colour from the connector list, and `shared/ui/panelColor.ts` is the only
place a colour becomes a fill, text and wash. Everything beyond the tabs is one
commit, "Mark a connection in its own colour where it is listed", so reverting it
takes the marks away and leaves tabs and the picker alone.

**Accounts and preferences.** Administration is `/admin/<section>`, from the user
menu and only for an administrator; sections are entries in
`features/admin/sections.ts`, and `/users` redirects to accounts. Accounts are
created, switched off and removed, and nothing about data is decided there (D34).
The account form asks for no autofill and marks Password `new-password`, with
persistent labels so filled values cannot overlap them. Sign-in reports missing
fields before sending and never trims a password. `/preferences` is for everybody:
one row per preference, saved as it changes. Connection check frequency is the
first (D19); `features/preferences/checks.ts` holds only the wording of the
server's closed set, as a complete record, so a new choice is a type error.
Both pages are a list of sections beside the current one (`AppSectionsLayout`),
and a preference is an `AppSettingRow`. Whether the welcome tour was finished
or skipped is a preference of the account, not of a browser: the tour opens
once per person, on any machine, and is replayed from Preferences → Tours
with the short ones ([tour.md](tour.md)).

**Forms.** A field is drawn from what its schema says: `x-ui-multiline` asks for a
box, `description` is the sentence under it, and `examples` is shown inside the
empty control. A field with an example keeps its label above the box, because
Quasar hides a placeholder until the label floats, exactly where the example
would be. `x-ui-file` — `layout(file=PEM_FILE)` on the server — says the value
is usually a file somebody has, a PEM certificate or a key in JSON: the field
gets a button that opens a picker with those extensions and takes a dropped
file. The browser reads it (`SchemaForm/fieldFile.ts`) and the text replaces the
value as a paste would, so the server validates and encrypts it as before and
no file is uploaded; a binary file or one longer than `maxLength` is refused
under the field. `tests/adapters/test_layout.py` fails on a field described as
PEM, or titled as JSON, that lacks it.

**Structure.** A value the source does not allow changing stays readable text
with its reason in a tooltip, so a missing capability does not dim the schema.

**Table designer.** Arranged after the
[Variant B reference](../decisions/assets/2026-09-06-table-designer/variant-b.html):
object navigation, inspector and SQL preview, with creation review replacing the
definition and breakpoints from a container query. Conditions expand into the
typed editor on click or Enter; tablespace and owner are shown disabled because
the creation API accepts neither.

Known deviations:

- **The ceiling on opened groupings is a number, not a measurement.** Nobody has
  looked at a database with six schemas.
- **Where one was in a catalog is not remembered.** A reload is back at the root.
- **The name of a row loses to the columns beside it in a narrow panel**, down to
  five characters; resizable columns are the only answer today.
- **Every row mounts its copy button.** The list is not virtualised, so five
  thousand tables mount five thousand buttons and tooltips; virtualising is the
  answer when the list gets it.
- **The two states of the connections column agree by arithmetic.** A wide row
  starts its icon three pixels in from the card's edge because the strip centres
  the same 32-pixel button in the 38 pixels inside its 40, a row is that
  button's height (D185) wherever it stands, and both leave four under the head;
  a scenario compares every icon in Data and in Pipelines and fails when one
  drifts.
- **A row of the connections list carries four marks**: the icon, the name, the
  state dot and the open highlight. With several catalogs open the column gets
  busy, and nobody has measured it.
- **A revoked grant is noticed when something is asked.** The row stays until the
  list is read again; every route refuses in the meantime.
- **With no colour chosen the catalog outline barely shows**, deliberately: the
  mark says nothing the tab does not.
