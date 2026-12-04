import { describe, expect, it } from "vitest"

import { adapterIcon } from "@/features/connectors/adapters"

import {
  catalogPanelId,
  chartPanelId,
  collapsedOf,
  panelComponents,
  contentPanelId,
  emptyOf,
  headOf,
  isRetiredPanel,
  kindOf,
  lookOf,
  nodesOpenOn,
  openConnectorIds,
  panelsOn,
  panelsOnNodes,
  panelSchema,
  PANEL_ROLES,
  queryDraftPanelId,
  queryPanelId,
  resultPanelId,
  roleOf,
  recordPanelId,
  rowsPanelId,
  SEARCH_PANEL_ID,
  serviceLogsPanelId,
  mailPanelId,
  followingPanelId,
  structurePanelId,
  summaryPanelId,
  widgetPanelId,
} from "./panels"
import type { Panel, PanelKind } from "./panels"

const KINDS: PanelKind[] = [
  "connectors",
  "catalog",
  "rows",
  "content",
  "structure",
  "summary",
  "chart",
  "query",
  "result",
  "relationships",
  "widget",
  "service-logs",
  "search",
  "mail",
  "following",
]

const samples: Record<PanelKind, Panel> = {
  relationships: {
    id: "relationships:selection-1", kind: "relationships", connectorId: "c1", connectorName: "local pg", adapterType: "postgres", nodes: [{ id: "orders", label: "orders" }],
  },
  connectors: { id: "connectors", kind: "connectors" },
  catalog: {
    id: catalogPanelId("c1"),
    kind: "catalog",
    connectorId: "c1",
    title: "local pg",
    adapterType: "postgres",
  },
  rows: {
    id: rowsPanelId("c1", "public.orders"),
    kind: "rows",
    connectorId: "c1",
    nodeId: "public.orders",
    title: "orders",
    connectorName: "local pg",
    adapterType: "postgres",
    describable: true,
  },
  record: {
    id: recordPanelId("c1", "public.orders"),
    kind: "record",
    connectorId: "c1",
    nodeId: "public.orders",
    title: "orders",
    connectorName: "local pg",
    adapterType: "postgres",
    describable: true,
    request: { node_id: "public.orders", limit: 100, offset: 0 },
    index: 3,
  },
  content: {
    id: contentPanelId("c1", "people.json", "json"),
    kind: "content",
    connectorId: "c1",
    nodeId: "people.json",
    title: "people.json",
    connectorName: "my files",
    adapterType: "file",
    representation: "json",
    tableTitle: "View as table",
  },
  structure: {
    id: structurePanelId("c1", "public.orders"),
    kind: "structure",
    connectorId: "c1",
    nodeId: "public.orders",
    title: "orders",
    connectorName: "local pg",
    adapterType: "postgres",
  },
  summary: {
    id: summaryPanelId("c1", "notes.txt"),
    kind: "summary",
    connectorId: "c1",
    nodeId: "notes.txt",
    title: "notes.txt",
    connectorName: "my files",
    adapterType: "file",
  },
  chart: {
    id: chartPanelId("view-1"),
    kind: "chart",
    viewKey: "view-1",
    connectorId: "c1",
    title: "orders",
    connectorName: "local pg",
    adapterType: "postgres",
    request: { node_id: "public.orders", limit: 100, offset: 0, filters: [], sort: [] },
    columns: ["created_at", "total"],
  },
  result: {
    id: resultPanelId("r1"),
    kind: "result",
    resultId: "r1",
    connectorId: "c1",
    title: "Daily counts",
  },
  query: {
    id: queryPanelId("d1"),
    kind: "query",
    documentId: "d1",
    connectorId: "c1",
    title: null,
    connectorName: "local pg",
  },
  widget: {
    id: widgetPanelId("dash-1", "w1", "abc"),
    kind: "widget",
    dashboardId: "dash-1",
    widget: {
      type: "stat",
      id: "w1",
      title: "CPU",
      layout: { x: 0, y: 0, w: 3, h: 5 },
      series_id: 7,
    },
    rangeSeconds: 900,
    refreshSeconds: 30,
  },
  "service-logs": {
    id: serviceLogsPanelId("svc-1"),
    kind: "service-logs",
    serviceId: "svc-1",
    serviceName: "warehouse",
  },
  search: { id: SEARCH_PANEL_ID, kind: "search" },
  mail: {
    id: mailPanelId("c1"),
    kind: "mail",
    connectorId: "c1",
    connectorName: "Work mail",
    adapterType: "mail",
  },
  following: {
    id: followingPanelId("u1"),
    kind: "following",
    title: "public.organizations",
    connectorId: "c1",
    connectorName: "local pg",
  },
}

describe("the panel registry", () => {
  it.each(KINDS)("reads the current connector color for %s", (kind) => {
    const panel = samples[kind]
    const colors = new Map<string, string | null>([["c1", "#246abc"]])
    const belongsToConnector =
      kind !== "connectors" && kind !== "widget" && kind !== "service-logs" && kind !== "search"
    expect(lookOf(panel, colors).color).toBe(belongsToConnector ? "#246abc" : null)
    colors.set("c1", "#ffffff")
    expect(lookOf(panel, colors).color).toBe(belongsToConnector ? "#ffffff" : null)
    colors.set("c1", null)
    expect(lookOf(panel, colors).color).toBeNull()
    expect(lookOf(panel, new Map([["other", "#123456"]])).color).toBeNull()
  })

  it.each(KINDS)("has a component for %s", (kind) => {
    expect(panelComponents()(samples[kind], `k-${kind}`)).toBeDefined()
  })

  it("keeps one component per key, so a console that is kept is not rebuilt", () => {
    // The engine renames the panel when a console becomes a document. Bound to
    // the id, that rename would answer with a component of another identity
    // and Vue would build the panel again, losing the results in it (D65).
    const draft: Panel = {
      id: queryDraftPanelId("d9"),
      kind: "query",
      draftId: "d9",
      connectorId: "c1",
      title: null,
      connectorName: "local pg",
    }
    const kept: Panel = { ...draft, id: queryPanelId("doc-9"), documentId: "doc-9", draftId: undefined }
    const componentOf = panelComponents()

    expect(componentOf(kept, "same-key")).toBe(componentOf(draft, "same-key"))
    expect(componentOf(kept, "other-key")).not.toBe(componentOf(kept, "same-key"))
  })

  it("draws a workspace mounted again with its own panels, not the last one's", () => {
    // A workspace hands its keys out from k1 again each time it is mounted —
    // back from Preferences, say. Remembered for the module, k1 came back as
    // whatever panel held it before, and a table's tab showed a catalog.
    const before = panelComponents()
    const after = panelComponents()

    expect(after(samples.rows, "k1")).not.toBe(before(samples.catalog, "k1"))
  })

  it("does not offer reload for a console's live editor text", () => {
    // A temporary console has nothing on the server to reload. A saved one
    // protects its in-progress text from refetch, so reload cannot replace it.
    const draft: Panel = {
      id: queryDraftPanelId("d9"),
      kind: "query",
      draftId: "d9",
      connectorId: "c1",
      title: null,
      connectorName: "local pg",
    }

    expect(lookOf(draft).reloadTooltip).toBeUndefined()
    expect(
      lookOf({ ...draft, id: queryPanelId("doc-9"), documentId: "doc-9", draftId: undefined })
        .reloadTooltip
    ).toBeUndefined()
  })

  it.each(KINDS)("has a title and an icon for %s", (kind) => {
    const look = lookOf(samples[kind])
    expect(look.title.length).toBeGreaterThan(0)
    expect(look.icon.length).toBeGreaterThan(0)
  })

  it("draws a tab of rows the way the catalog drew the node", () => {
    // A file whose one view is a table is a grid in the list, and a tab of it
    // showing its source's folder is the same node saying two different things
    // about itself.
    const file: Panel = {
      ...(samples.rows as Extract<Panel, { kind: "rows" }>),
      adapterType: "file",
      representations: [{ kind: "table", title: "View as table" }],
    }

    expect(lookOf(file).icon).toBe("grid_on")
  })

  it("draws a plain table tab with the table icon", () => {
    // A table of a database is not a node with a choice of views; it is a
    // table, and the tab says so the way the catalog does. Which connection
    // it came from is the tooltip's answer, not the icon's.
    expect(lookOf(samples.rows).icon).toBe("grid_on")
  })

  it.each(KINDS)("reports the kind of %s", (kind) => {
    expect(kindOf(samples[kind])).toBe(kind)
  })

  it.each(KINDS)("puts %s into a column that exists", (kind) => {
    expect(PANEL_ROLES).toContain(roleOf(samples[kind]))
  })

  // The panel of connections has no parameters: closing it would leave a
  // column that could say nothing about how to get it back. See T3.
  it("offers no cross on the panel of connections", () => {
    expect(lookOf(samples.connectors).closable).toBe(false)
  })

  it.each([
    "catalog",
    "rows",
    "content",
    "structure",
    "chart",
    "query",
    "result",
    "relationships",
    "widget",
    "service-logs",
    "search",
  ] as PanelKind[])(
    "lets %s be closed",
    (kind) => {
      expect(lookOf(samples[kind]).closable).not.toBe(false)
    }
  )

  it.each(KINDS)("accepts a stored %s panel", (kind) => {
    expect(panelSchema.safeParse(samples[kind]).success).toBe(true)
  })

  it("keeps no words in a stored Search tab, so one restored comes back empty (D205)", () => {
    const parsed = panelSchema.safeParse({ ...samples.search, words: "orders" })
    expect(parsed.success).toBe(true)
    expect(parsed.data).toEqual({ id: SEARCH_PANEL_ID, kind: "search" })
  })

  it("puts the Search tab beside the catalogs, so what it opens leaves it in sight", () => {
    expect(roleOf(samples.search)).toBe(roleOf(samples.catalog))
  })

  it("refuses a panel of a kind it does not know", () => {
    expect(panelSchema.safeParse({ id: "x", kind: "sql" }).success).toBe(false)
  })

  it("refuses empty, repeated or unbounded relationship scopes from storage", () => {
    const node = { id: "orders", label: "Orders" }
    for (const nodes of [[], [node, node], Array.from({ length: 101 }, (_, index) => ({ ...node, id: String(index) }))]) {
      expect(panelSchema.safeParse({ ...samples.relationships, nodes }).success).toBe(false)
    }
  })

  it("keeps that a node of a relationship scope is drawn as what it holds", () => {
    // Dropped on the way back from storage, a workbook was read as a relation
    // and drawn as one that could not be read, instead of as its sheets.
    const nodes = [{ id: "budget.xlsx", label: "budget.xlsx", holdsNodes: true }]
    const parsed = panelSchema.parse({ ...samples.relationships, nodes })
    expect(parsed.kind === "relationships" && parsed.nodes).toEqual(nodes)
  })

  it("gives a data tab the name of the node and nothing else", () => {
    // The connection used to stand beside it. It moved into the tooltip when
    // the icon started leading to the catalog: the tab is a fifth of a narrow
    // column and the node is what the eye looks for.
    const look = lookOf(samples.rows)
    expect(look.title).toBe("orders")
    expect(look.subtitle).toBeUndefined()
  })

  it("still says which connection a data tab came from, in the tooltip", () => {
    // Two `users` from two databases are otherwise the same tab. Hover text
    // and nothing more: the way back to the node is a button in the panel.
    expect(lookOf(samples.rows).iconTooltip).toBe("local pg")
    expect(lookOf(samples.rows).iconCommand).toBeUndefined()
  })

  it("draws a data tab with the table icon rather than a generic one", () => {
    expect(lookOf(samples.rows).icon).toBe("grid_on")
    expect(lookOf(samples.rows).icon).not.toBe(lookOf(samples.connectors).icon)
  })

  it("draws a catalog tab with the icon of its source rather than a generic one", () => {
    expect(lookOf(samples.catalog).icon).toBe(adapterIcon("postgres"))
    expect(lookOf(samples.catalog).icon).not.toBe(lookOf(samples.connectors).icon)
  })

  // The catalog is the one tab whose icon is still a button: the connection
  // behind it is not reachable from the catalog's own row of commands, and
  // everything a panel offers about the node it shows is (D112).
  it("lets the icon of a catalog tab open the window of that connection", () => {
    expect(lookOf(samples.catalog).iconTooltip).toBe("Edit connection")
    expect(lookOf(samples.catalog).iconCommand).toBe(true)
  })

  // The defect this replaced: an icon was drawn as a button wherever it had a
  // tooltip, so four kinds offered a press with nothing behind it. Every kind
  // but the catalog now says so.
  it("asks for no icon command anywhere but the catalog", () => {
    const commanding = Object.values(samples)
      .filter((panel) => lookOf(panel).iconCommand === true)
      .map((panel) => panel.kind)

    expect(commanding).toEqual(["catalog"])
  })

  it("restores a row view stored before it remembered which row", () => {
    // Every field added to a stored panel is optional, because a layout
    // written before it exists must still restore. A required one fails the
    // whole layout and the workspace comes back empty.
    const older = { ...samples.record } as Record<string, unknown>
    delete older.request
    delete older.index

    expect(panelSchema.safeParse(older).success).toBe(true)
  })

  it("leaves the icon of the connections tab inert", () => {
    expect(lookOf(samples.connectors).iconTooltip).toBeUndefined()
  })

  it("refuses a rows panel that does not say whose it is", () => {
    expect(
      panelSchema.safeParse({
        id: "x",
        kind: "rows",
        connectorId: "c1",
        nodeId: "n",
        title: "t",
      }).success
    ).toBe(false)
  })

  it("refuses a rows panel with no node", () => {
    expect(
      panelSchema.safeParse({ id: "x", kind: "rows", connectorId: "c1", title: "t" }).success
    ).toBe(false)
  })

  it("has nothing to put in the column of catalogs, so it never appears empty", () => {
    // A column appears with what goes in it: there is no view of a middle
    // column with no catalog in it, and the engine leaves such a column off
    // the screen. See P5.
    expect(emptyOf(roleOf(samples.catalog))).toBeNull()
  })

  it("puts the scene in the column of data, which is therefore always there", () => {
    expect(emptyOf(roleOf(samples.rows))).not.toBeNull()
  })

  it("has nothing to say about a role it does not know", () => {
    expect(emptyOf("sql")).toBeNull()
  })

  it("keeps the connections reachable while their column is pushed aside", () => {
    expect(collapsedOf(samples.connectors)).not.toBeNull()
  })

  it.each([
    "catalog",
    "rows",
    "content",
    "structure",
    "chart",
    "query",
    "result",
    "widget",
    "service-logs",
  ] as PanelKind[])(
    "has nothing worth forty pixels for %s",
    (kind) => {
      expect(collapsedOf(samples[kind])).toBeNull()
    }
  )

  it("answers with the same component every time it is asked", () => {
    /* The engine renders this on every frame; a fresh wrapper each time would
       be a different component each time. */
    expect(collapsedOf(samples.connectors)).toBe(collapsedOf(samples.connectors))
  })

  it("heads the column of connections with its commands instead of a tab", () => {
    expect(headOf(samples.connectors)).not.toBeNull()
    expect(headOf(samples.connectors)).toBe(headOf(samples.connectors))
  })

  it.each(["catalog", "rows", "query"] as PanelKind[])(
    "keeps the tab of %s, which shares its column",
    (kind) => {
      expect(headOf(samples[kind])).toBeNull()
    }
  )

  it("takes the query library and a reference being followed for retired kinds, and nothing else", () => {
    // It moved to the panel at the foot (D143); a stored layout drops its tab.
    expect(isRetiredPanel({ id: "queries", kind: "queries" })).toBe(true)
    // What it waited for went with the page that asked (D537).
    expect(isRetiredPanel(samples.following)).toBe(true)
    for (const kind of KINDS) {
      if (kind !== "following") expect(isRetiredPanel(samples[kind])).toBe(false)
    }
    expect(isRetiredPanel(null)).toBe(false)
  })

  it("names the connections that have a catalog open", () => {
    // The list shows two states now: open, and the one being looked at. See P7.
    const other = {
      ...samples.catalog,
      id: catalogPanelId("c2"),
      connectorId: "c2",
    } as Panel
    expect(openConnectorIds([samples.connectors, samples.catalog, other, samples.rows])).toEqual(
      new Set(["c1", "c2"])
    )
  })

  it("names none while no catalog is open", () => {
    expect(openConnectorIds([samples.connectors])).toEqual(new Set())
  })

  it("gives the same panel of a table the same id every time", () => {
    expect(rowsPanelId("c1", "public.orders")).toBe(rowsPanelId("c1", "public.orders"))
    expect(rowsPanelId("c1", "public.orders")).not.toBe(rowsPanelId("c2", "public.orders"))
  })

  it("identifies two representations of one node as different work", () => {
    expect(contentPanelId("c1", "people.json", "json")).not.toBe(
      contentPanelId("c1", "people.json", "jsonl")
    )
    expect(contentPanelId("c1", "people.json", "json")).not.toBe(rowsPanelId("c1", "people.json"))
    expect(contentPanelId("c1", "people.json", "json")).not.toBe(
      contentPanelId("c1", "people.json", "image")
    )
  })

  it("accepts an image as bounded content with its own component and icon", () => {
    const panel: Panel = {
      id: contentPanelId("c1", "logo.png", "image"),
      kind: "content",
      connectorId: "c1",
      nodeId: "logo.png",
      title: "logo.png",
      connectorName: "my files",
      adapterType: "file",
      representation: "image",
    }

    expect(panelSchema.safeParse(panel).success).toBe(true)
    expect(panelComponents()(panel, panel.id)).toBeDefined()
    expect(lookOf(panel).icon).toBe("image")
  })

  it("accepts source-issued SQL as read-only content with its own component", () => {
    const panel: Panel = {
      id: contentPanelId("c1", "public.orders", "sql"),
      kind: "content",
      connectorId: "c1",
      nodeId: "public.orders",
      title: "orders",
      connectorName: "local pg",
      adapterType: "postgres",
      representation: "sql",
      tableTitle: "View as table",
    }

    expect(panelSchema.safeParse(panel).success).toBe(true)
    expect(panelComponents()(panel, panel.id)).toBeDefined()
    expect(lookOf(panel).icon).toBe("code")
    expect(lookOf(panel).reloadTooltip).toBe("Re-read this DDL")
  })

  it("puts structure in the column of work", () => {
    expect(
      roleOf({
        id: "s",
        kind: "structure",
        connectorId: "c1",
        nodeId: "public.orders",
        title: "orders",
        connectorName: "db",
        adapterType: "postgres",
      })
    ).toBe("work")
  })

  it("identifies a structure panel by what it shows", () => {
    expect(structurePanelId("c1", "public.orders")).toBe(structurePanelId("c1", "public.orders"))
    expect(structurePanelId("c1", "public.orders")).not.toBe(rowsPanelId("c1", "public.orders"))
  })

  it("puts a bounded chart view in the column of work", () => {
    expect(roleOf(samples.chart)).toBe("work")
    expect(lookOf(samples.chart).title).toBe("orders chart")
  })

  it("distinguishes a chart tab from its source and rows", () => {
    expect(lookOf(samples.chart).icon).toBe("insert_chart")
    expect(lookOf(samples.chart).icon).not.toBe(adapterIcon("postgres"))
    expect(lookOf(samples.chart).iconTooltip).toBe("local pg")
  })

  it("identifies a chart by its complete view key", () => {
    expect(chartPanelId("one-view")).toBe(chartPanelId("one-view"))
    expect(chartPanelId("one-view")).not.toBe(chartPanelId("another-view"))
  })

  it("refuses a stored chart with an unbounded page", () => {
    expect(
      panelSchema.safeParse({
        ...samples.chart,
        request: { node_id: "public.orders", limit: 501, offset: 0 },
      }).success
    ).toBe(false)
  })

  it("refuses a stored chart whose visible columns are not a real ordered set", () => {
    expect(panelSchema.safeParse({ ...samples.chart, columns: ["total", "total"] }).success).toBe(
      false
    )
    expect(panelSchema.safeParse({ ...samples.chart, columns: [""] }).success).toBe(false)
  })

  it("names a widget tab as the window it was lifted from was (D155)", () => {
    const look = lookOf(samples.widget)
    expect(look.title).toBe("CPU")
    expect(look.icon).toBe("dashboard")
  })

  it("names a service's tab the way its window was named", () => {
    expect(lookOf(samples["service-logs"]).title).toBe("Output of warehouse")
    expect(lookOf(samples["service-logs"]).icon).toBe("notes")
  })

  it("puts a widget tab and a service's output in the column of work", () => {
    expect(roleOf(samples.widget)).toBe("work")
    expect(roleOf(samples["service-logs"])).toBe("work")
  })

  it("refuses a stored widget tab whose widget is not one", () => {
    expect(
      panelSchema.safeParse({ ...samples.widget, widget: { type: "gauge", id: "w1" } }).success
    ).toBe(false)
  })

  it("identifies a service's output by the service, so asking again brings the tab forward", () => {
    expect(serviceLogsPanelId("svc-1")).toBe(serviceLogsPanelId("svc-1"))
    expect(serviceLogsPanelId("svc-1")).not.toBe(serviceLogsPanelId("svc-2"))
  })

  it("gives two tabs lifted from one widget different ids", () => {
    // A widget window is a copy, and two of them are two tabs; identified by
    // the widget alone, the second press would raise the first tab instead.
    expect(widgetPanelId("dash-1", "w1", "one")).not.toBe(widgetPanelId("dash-1", "w1", "two"))
  })
})

describe("the tabs a watching source reads again (D303)", () => {
  const elsewhere = { ...samples.content, id: contentPanelId("c2", "people.json", "json"), connectorId: "c2" } as Panel
  const panels = [samples.connectors, samples.catalog, samples.rows, samples.content, samples.summary, samples.query, elsewhere]

  it("names the nodes open on one connection, not the ones elsewhere", () => {
    expect(nodesOpenOn(panels, "c1")).toEqual(["public.orders", "people.json", "notes.txt"])
    expect(nodesOpenOn(panels, "c3")).toEqual([])
  })

  it("names every tab on one connection, its catalog included, for deleting it", () => {
    const ids = panelsOn(panels, "c1")
    expect(ids).toEqual(expect.arrayContaining([samples.catalog.id, samples.rows.id, samples.content.id]))
    expect(ids).not.toContain(elsewhere.id)
    expect(ids).not.toContain(samples.connectors.id)
    expect(ids).not.toContain(samples.query.id)
    expect(panelsOn(panels, "c3")).toEqual([])
  })

  it("reads again only the tabs on the nodes that changed", () => {
    expect(panelsOnNodes(panels, "c1", ["people.json"], false)).toEqual([samples.content.id])
    expect(panelsOnNodes(panels, "c1", ["/nowhere"], false)).toEqual([])
  })

  it("reads again every tab on a node of that connection when everything changed", () => {
    expect(panelsOnNodes(panels, "c1", [], true)).toEqual([
      samples.rows.id,
      samples.content.id,
      samples.summary.id,
    ])
  })
})
