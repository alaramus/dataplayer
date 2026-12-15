# Dashboards

The space that draws metrics: dashboards, their widgets and who may see them.
Read this before changing how a metric is shown. The store, the collecting
process, who owns a series and what an agent sends are
[metrics.md](metrics.md) (D126–D128, D130).

Decisions here: D125, D129.

## What exists today

**Data | Dashboards | AI** at the foot of the screen chooses the application
space (D141); Dashboards covers the workspace with its card. Before a store
exists the card offers the administrator to start TimescaleDB or connect an existing
one, and tells anybody else that an administrator sets it up — with a button
asking that administrator to, which waits as a durable ask until the store is
set up or the ask is declined (D554). With a store it
lists the person's dashboards and the sources their agents reported. A dashboard
is a 12-column grid of charts and tiles; widgets are added by ticking series in
a tree of sources that opens shut, a branch opening as its name is pressed,
moved by their header, resized by their corner, renamed in place and expanded to
fill the grid, and the whole is saved a moment after the last change. The
Dashboards rail head can become a name filter; filtering changes the rail list
without changing the open dashboard. The head also holds Sources and, for the
administrator, the metrics store. The dashboards run to the foot of the rail, where
the sources that report are folded under one line; opened, they take its lower
half, and the rail remembers which. The Sources window opens on its Agents
view, which names a new agent to register, lists the person's agents and the
hosts they report — the system, processors and memory, the agent's version,
how long each has been up and when it was last heard. Registering one, an
agent's key button and rotating a key open a setup window of its own: the
key, the host name to report under, and the way to start the agent — Docker in
two steps, a downloadable Compose file whose text is shown only on request
and then the command that starts it, or a local
Linux binary in three steps standing open together, choosing amd64 or arm64,
downloading `dpm-agent.env` and `dpm-agent.service` built for that key, and
the install commands naming the chosen binary — or the same three steps for
an OpenWrt router, choosing the binary for its chip (arm64, arm, mips or
mipsle), with the procd init script in the service's place and commands
that copy the files to the router by `scp` (D128). Connections are its
second view.

Points an agent sends appear on open charts and tiles within a couple of
seconds, without the dashboard re-reading anything. A host that sends its process
table has a `processes` leaf in the tree, which becomes a table sorted by CPU,
memory or PID, with each process's state, resident size and how long it has run,
and how many processes the host has. Selecting a host in the Add window offers
its ready-made layouts — today one, *Linux host* — filled with what that host
reports and placed under what the dashboard already holds. Any widget opens in a
floating window, which stays when the screen is switched back to Data.

A PostgreSQL, MySQL or Redis connection reports about itself once its owner switches
reporting on in the Connections view of the Sources window, choosing how often. Its series sit beside the
agents in the tree under the connection's own name, anybody the connection is
shared with can draw them, and selecting it offers the layout its type declares:
*PostgreSQL database*, *MySQL server* (D241) or *Redis server*. Counters of a connection are drawn as
rates per second.

The store keeps raw samples for a week, compressed after a day, and averages over
five minutes and over an hour for longer; a long range is read from them without
the screen knowing. The administrator sees where the store is, what it takes and how
long it keeps what in the *Metrics store* window, opened from the rail or from a
store that stopped answering, and removes it from there. A host that keeps
restarting is an item in the activity sheet.

The owner of a dashboard shares it from its Share window, with a person, to view
or to edit, and the window says that this shows them the owner's agents' hosts on
it. The person finds it under *Shared with you* in the rail and draws it from
series they could not read otherwise. Somebody who may only view can pick another
range for themselves, and nothing they do is saved. The window also carries the
dashboard's link, which opens it for anybody holding access and tells anybody
else that it does not exist or was not shared with them.

The `metrics` process receives agents' datagrams, checks them and writes samples,
process tables, restarts and what each host is; the web process answers the
catalog of what a person's agents reported and the history of chosen series, raw
or bucketed. Development starts an agent in the `monitor-agent` Compose profile
under `METRICS_DEV_AGENT_KEY`, which prestart registers for the first superuser.

```
backend/app/metrics/
├── protocol.py     DPMA/1: a datagram, its signature, its body, its freshness; pure
├── counters.py     a connection's counters as rates
├── keys.py         issuing, fingerprinting and sealing agent keys
├── models.py       MetricsAgent, MetricsStoreSetting, and the API models
├── crud.py         application-database access
├── migrations.py   the store's numbered schema
├── store.py        the store: series ids, writes, catalog, history, purge
├── holder.py       the web process's handle on the store
├── history.py      raw or which bucket width, from which table; pure
├── access.py       who may read a series and a dashboard
├── setup.py        store status, starting it, connecting one, an ask for it
├── store_topic.py  an ask arrived, an ask was declined
├── jobs.py         the service create job, delivering a store setting
├── collector.py    the metrics process
├── dashboards.py   Dashboard, its widget union and limits, its grants
├── presets.py      ready-made layouts and resolving them against a host
├── live.py         the `metrics.points` topic
├── poller.py       connections polled for metrics, in the metrics process
├── restarts.py     a restart from a new agent process, and when restarts need a person; pure
└── routes.py       /metrics

backend/app/adapters/
├── metrics.py            SupportsMetrics, a sample, a recipe and a layout
├── postgres/metrics.py   pg_stat_database and pg_stat_activity; its layout
└── redis/metrics.py      INFO; its layout

frontend/src/
├── stores/space.ts               which space fills the screen
├── shared/workspace/WorkspaceRoot.vue
│                                 `covered` and the `cover` slot: sections
│                                 not drawn, panels parked alive; the slot
│                                 drawn uncovered too, for what it keeps alive
└── features/dashboards/
    ├── api.ts                    vue-query for everything above
    ├── gridLayout.ts             grid arithmetic; pure
    ├── dashboardModel.ts         changes to a dashboard's content; pure
    ├── widgetSpecs.ts, catalog.ts
    │                             ticked series into widgets; the catalog as
    │                             index and tree; pure
    ├── seriesFormat.ts, chartOption.ts, statReading.ts, setupStage.ts,
    │   agentSnippet.ts, storeFacts.ts, hostFacts.ts, railWidth.ts, railEntry.ts
    │                             what is drawn and said; pure
    ├── attention.ts              a host that keeps restarting, for the sheet
    ├── sharing.ts                what a standing allows, a dashboard's link; pure
    ├── intent.ts                 a followed link waiting for the dashboards
    ├── livePoints.ts             socket points onto a history; pure
    ├── onScreen.ts               whether the space is shown, for its queries
    ├── DashboardsSpace.vue       the card
    ├── StoreSetup.vue            before there is a store
    ├── StoreAsk.vue, StoreRequests.vue
    │                             asking the administrator for a store, and
    │                             declining who is waiting (D554)
    ├── DashboardView.vue, DashboardGrid.vue, WidgetFrame.vue
    ├── WidgetBody.vue            the widget of a type, on the grid or in a window
    ├── TimeseriesWidget.vue, StatWidget.vue, ProcessesWidget.vue, SeriesChart.vue
    ├── WidgetWindow.vue          one widget in a floating window
    ├── DashboardsRailNarrow.vue  the rail pushed aside to its icons
    ├── AddWidgetsDialog.vue, AgentsDialog.vue, StoreDialog.vue
    ├── DashboardShareDialog.vue  who may see a dashboard, and its link
    ├── DashboardLinkPage.vue     the /dashboards/:id address
    └── SpaceSwitch.vue
```

```
GET    /api/v1/metrics/store
POST   /api/v1/metrics/store/start          administrator
POST   /api/v1/metrics/store/connect        administrator
GET    /api/v1/metrics/store/usage          administrator
DELETE /api/v1/metrics/store                administrator
GET    /api/v1/metrics/store/requests       administrator's list, empty otherwise
POST   /api/v1/metrics/store/request        anybody but the administrator
DELETE /api/v1/metrics/store/request        the caller's own ask
POST   /api/v1/metrics/store/requests/{request_id}/decline  administrator
GET    /api/v1/metrics/restarts
GET    /api/v1/metrics/hosts
GET    /api/v1/metrics/agents
POST   /api/v1/metrics/agents
PATCH  /api/v1/metrics/agents/{agent_id}
DELETE /api/v1/metrics/agents/{agent_id}
GET    /api/v1/metrics/agents/{agent_id}/key
POST   /api/v1/metrics/agents/{agent_id}/key
POST   /api/v1/metrics/agents/{agent_id}/purge
GET    /api/v1/metrics/catalog
POST   /api/v1/metrics/history                   a dashboard_id reads through it
GET    /api/v1/metrics/processes?agent_id=&host=&sort=&limit=&dashboard_id=
GET    /api/v1/metrics/presets?agent_id=&host=  |  ?connector_id=
GET    /api/v1/metrics/connectors
PUT    /api/v1/metrics/connectors/{connector_id}      owner
POST   /api/v1/metrics/connectors/{connector_id}/purge   owner
GET    /api/v1/metrics/dashboards
POST   /api/v1/metrics/dashboards
GET    /api/v1/metrics/dashboards/{dashboard_id}            read
GET    /api/v1/metrics/dashboards/{dashboard_id}/catalog    read
PUT    /api/v1/metrics/dashboards/{dashboard_id}            write
DELETE /api/v1/metrics/dashboards/{dashboard_id}            owner
GET    /api/v1/metrics/dashboards/{dashboard_id}/grants     owner
PUT    /api/v1/metrics/dashboards/{dashboard_id}/grants     owner
DELETE /api/v1/metrics/dashboards/{dashboard_id}/grants/{user_id}  owner
```

Traps in the tests. The store tests need a TimescaleDB whose role may create
databases; by default the compatibility source `v2_30_pg18`, at `127.0.0.1`
rather than `localhost`, which on Windows tries IPv6 first and waits out the
connect timeout on every connection. `TEST_METRICS_STORE_URL` names another, and
without one answering the store tests are skipped
([backend.md](backend.md#tests-and-the-servers-they-need)). The suite shares the
development database, so the metrics tests put back the store setting they found.
`dashboards.spec.ts` starts the store when the stack has none and sends signed
DPMA/1 datagrams to `METRICS_UDP_PORT` itself. Tests write points days in the
past, outside every refresh policy's window, so a test reading a rollup refreshes
it first (`refresh_rollups` in the metrics conftest); their moments are counted
back from now rather than fixed, because which table history reads depends on how
old a range is.

## D125. Dashboards are a space of their own

A **Data | Dashboards** choice at the foot of the screen, extended with AI by
D141 and Pipelines by D175, replaces the whole workspace with one dashboards card: dashboards and
sources on the left, a 12-column grid of widgets on the right.

- The data workspace is hidden, not closed: panels, their state and an open
  transaction (D66) survive the switch.
- A panel of the hidden space is not on screen for D67's pause rule.
- Anything opened into the data workspace switches back to it first.
- Floating windows and the taskbar belong to every space: a window a space
  opened stays open while another space is shown.
- The chosen space is remembered per browser.
- Agents and adding widgets are floating windows (D14); a widget's own settings
  are edited on the widget.

Rejected: a route of its own, which unmounts the panels; a panel in the work
column, which keeps the columns the user wants gone.

The engine learns nothing about dashboards: `WorkspaceRoot` takes `covered` and
draws a `cover` slot instead of the sections. Panels lose their targets, park and
deactivate, which is what a grid's pause rule already reads as not on screen.
The slot is drawn uncovered as well, told so, and the page keeps the covering
spaces in a `<KeepAlive>` once shown: a window lives as long as the component
that opened it, so a space unmounted on the way to another took its windows
with it. A dashboard kept behind another space reads nothing — its widgets'
queries stand still and the pushed points are not laid on — and catches up
when it is shown again. The
page switches back to Data on anything it opens, and on any change to the tree or
the panel set while covered — a tab group restored from the header, a column
brought back from the bar.

Known deviations:

- **The rail is resized and pushed aside the way a workspace column is, but it is
  not a section of the workspace.** The gap beside it drags it from 200 pixels to
  two fifths of the space, so the dashboard stays the wider card; the header
  button narrows it to forty pixels of icons — New alone in its head, then the
  dashboards, Sources and the store — and the header button or a press on the gap
  brings it back. Wide, it lists the dashboards by name alone; the icons are
  the narrow rail's. Width and state are kept per browser, and a narrower window
  narrows it. It cannot be put on the bar or moved to the other side.
- **A widget in a window is a copy** taken when it was opened, with the range and
  interval of that moment. Moving or removing it on the dashboard does not reach
  the window, a sort chosen in the window is not saved, and like every window it
  does not survive a reload (D14). The window offers to move its contents into a
  workspace tab, and the tab follows the same snapshot semantics (D155).

Spec: [Dashboards](../decisions/2026-09-13-dashboards-design.md)

## D129. A dashboard is a stored layout of typed widgets, read through one access check

A dashboard has an owner, a name, options and widgets. A widget is a
discriminated union by type, identified by uuid, naming series ids rather than
names. Limits: 12 columns, 20 widgets, 200 series per history request, titles of
120 characters, ranges from 60 s to one year.

- Every read of points — history and live — asks one question: may this user read
  these series, directly or through this dashboard.
- Saving keeps what the dashboard already held and refuses a widget adding a
  series or a process table its saver cannot read directly.
- A save names the version it was read at; a second tab saving in between is
  refused with 409, and the screen reads the dashboard again rather than
  overwriting it.
- Widget types today: `timeseries`, one chart per (metric, unit) of the ticked
  series; `stat`, a tile for a state such as uptime; and `processes`, the newest
  process table of one host of one agent within the last hour, which reads the
  agent rather than a series and so is checked against the agent's owner. There is
  no widget type to choose.
- **A ready-made layout is recipes, resolved on the server.** A recipe names a
  metric and fields, never series ids, which differ on every install; the server
  fills it from one host's catalog and leaves out what that host does not report.
  The gaps are closed on the screen by the grid arithmetic every move uses, so the
  layout is not compacted in two places. Layouts are declared per kind of source:
  agents have *Linux host*, and a connection's type declares its own through
  `SupportsMetrics`.
- **One empty dashboard at a time.** Creating a dashboard while the caller owns
  one without widgets returns that one instead; the screen opens it and says it
  is still empty. A renamed or coloured dashboard is still empty.
- **A dashboard may carry a colour**, `#RRGGBB` as a connection's tab colour is,
  chosen by whoever may change its name and saved with the rest. The rail washes a
  dashboard in it and fills the open one, wide and narrow, and the name at the head
  of the dashboard is filled with it; one without a colour is marked open in blue.
- **A dashboard is shared by a grant**, a row per person, on D33's scale: `read`
  sees it, `write` changes what is on it, its name and options; ownership is a
  column, and grants, deleting and sharing are the owner's. No standing answers
  404 and too little 403, as a connection's do. The listing sends the caller's
  standing and, for a shared dashboard, who shared it, so the screen hides what
  the server would refuse.
- **A grant lets its holder read the series on that dashboard and nothing else**:
  not the agents or connections they came from, not the other series of those
  hosts. There is no grant on an agent, so this is how one person's agent metrics
  are shown to another, and the Share window says it in words.
- **Reading through a dashboard is lent by the people who may fill it.** A series
  on it is read through it while its owner or one of its editors can still read
  that series directly. A connection grant taken from the owner, or an editor
  lowered to `read`, takes those series from everybody reading through them at
  their next read.
- The names a shared dashboard's widgets are drawn with come from a catalog of
  that dashboard alone, merged under what the person reads directly.

Known deviations:

- **The link is the dashboard's address, not a share record.** D58 holds: it
  carries no right. D59–D61 do not: there is no token, no log of who opened it, no
  screen naming what it is to somebody without access, and no request for access
  through it; such a reader is told it does not exist or was not shared with them.
  Links and requests belong to one feature (D61) whose records name a connection,
  and a second copy of that machinery for dashboards is what the shares module
  being made to take either subject should replace.
- **Live points learn a new grant, or a lost one, within ten seconds**: who may
  read what is asked again at that interval rather than every round.
- **A viewer's choice of range and interval is not kept** past the dashboard being
  closed.

Spec: [Dashboards](../decisions/2026-09-13-dashboards-design.md)

