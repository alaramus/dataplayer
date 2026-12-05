import { describe, expect, it } from "vitest"

import { at, first } from "@/shared/testing/collections"
import bundledIcons from "@quasar/extras/material-symbols-outlined/icons.json"

import {
  FEED_ICONS,
  ICONS,
  callsDatabases,
  MATERIALIZED_VIEW_ICON,
  REPORT_SECTION_ICON,
  TIMESCALE_ICON,
  ZNODE_BRANCH_ICON,
  ZNODE_LOCKED_ICON,
  groupTitle,
  groupsOf,
  levelPath,
  roleOf,
  showsPath,
  toListNodes,
} from "./nodes"
import type { CatalogNode } from "./nodes"

function group(id: string) {
  return first(
    toListNodes([{ kind: "schema", id, name: id, has_children: true, representations: [] }])
  )
}

const leaf = (kind: "table" | "view" | "file" | "dataset", hasChildren = false) =>
  kind === "file"
    ? ({
        kind,
        id: "a",
        name: "a",
        has_children: hasChildren,
        size_bytes: 1,
        representations: [],
      } as CatalogNode)
    : ({
        kind,
        id: "a",
        name: "a",
        has_children: hasChildren,
        representations: [],
      } as CatalogNode)

describe("what the catalog does with a node", () => {
  it("puts a schema in the filter rather than in the list", () => {
    expect(
      roleOf({ kind: "schema", id: "public", name: "public", has_children: true, representations: [] })
    ).toBe("group")
  })

  it("walks into a directory, empty or not", () => {
    expect(
      roleOf({ kind: "directory", id: "d", name: "d", has_children: false, representations: [] })
    ).toBe("container")
  })

  it("opens a table, a view and a file", () => {
    expect(roleOf(leaf("table"))).toBe("leaf")
    expect(roleOf(leaf("view"))).toBe("leaf")
    expect(roleOf(leaf("file"))).toBe("leaf")
    expect(roleOf(leaf("dataset"))).toBe("leaf")
  })

  it("opens nodes with source-owned pages by their preferred representation", () => {
    const docker = (kind: "container" | "image" | "volume" | "network") =>
      ({
        kind,
        id: `${kind}:id`,
        name: "node",
        has_children: false,
        representations: [
          { kind: "view", title: "Overview" },
          { kind: "tree", title: "As JSON" },
        ],
      }) as CatalogNode

    for (const kind of ["container", "image", "volume", "network"] as const) {
      expect(roleOf(docker(kind))).toBe("leaf")
    }
  })

  it("draws a container as up or not, and leaves its state out of the caption", () => {
    const container = (state: string) =>
      first(
        toListNodes([
          {
            kind: "container",
            id: `container:${state}`,
            name: state,
            has_children: false,
            representations: [],
            state,
            image: "redis:8",
            ports: [],
          } as CatalogNode,
        ])
      )
    for (const state of ["running", "healthy", "unhealthy", "starting"]) {
      expect(container(state).up).toBe(true)
    }
    for (const state of ["stopped", "failed", "paused", "restarting", "created", "dead", "unknown"]) {
      expect(container(state).up).toBe(false)
    }
    expect(container("failed").caption).toBe("redis:8")
    expect(group("public").up).toBeUndefined()
  })

  it("walks into a file that says it holds nodes and nothing else", () => {
    // An archive: what is inside it has the viewers, and the file itself has
    // none of its own.
    expect(roleOf(leaf("file", true))).toBe("container")
  })

  it("opens a file that holds nodes and also says how it opens", () => {
    // A workbook does both. Walking into a spreadsheet before a single figure
    // can be seen is a file behaving like a directory because of how it is
    // built rather than because of what it is (D51).
    const workbook = {
      kind: "file",
      id: "budget.xlsx",
      name: "budget.xlsx",
      has_children: true,
      size_bytes: 1,
      representations: [{ kind: "table", title: "View as table" }],
    } as CatalogNode

    expect(roleOf(workbook)).toBe("leaf")
    // And it is drawn as what opening it shows, not as a folder.
    expect(first(toListNodes([workbook])).icon).toBe("grid_on")
  })

  it("names the grouping a node was listed under, when it was", () => {
    const mapped = first(
      toListNodes(
        [
          {
            kind: "table",
            id: "sales.orders",
            name: "orders",
            has_children: true,
            representations: [{ kind: "table", title: "View as table" }],
          },
        ],
        "sales"
      )
    )

    expect(mapped.group).toBe("sales")
  })

  it("leaves the grouping out when a level was listed on its own", () => {
    const mapped = first(
      toListNodes([
        {
          kind: "table",
          id: "t",
          name: "t",
          has_children: true,
          representations: [{ kind: "table", title: "View as table" }],
        },
      ])
    )

    expect(mapped.group).toBeUndefined()
  })
})

describe("a key-value database", () => {
  const db = (index: number, keys: number | null, preferred = false) =>
    ({
      kind: "database" as const,
      id: `d${String(index)}`,
      name: `db${String(index)}`,
      has_children: true,
      preferred,
      keys,
      representations: [],
    })

  it("is a grouping, like a schema and unlike a folder", () => {
    // Which is the whole of D91's "the number in the connection says where to
    // start, not where to stay": a grouping is switched in the head of the
    // panel, a folder is walked into.
    expect(roleOf(db(0, 0))).toBe("group")
  })

  it("says how full it is, and says so when it is empty", () => {
    expect(first(toListNodes([db(0, 110)])).caption).toBe("110 keys")
    expect(first(toListNodes([db(1, 1)])).caption).toBe("1 key")
    expect(first(toListNodes([db(2, 0)])).caption).toBe("empty")
    expect(first(toListNodes([db(3, null)])).caption).toBeUndefined()
  })

  it("carries the source's word for which one to open on", () => {
    const [plain, named] = toListNodes([db(0, 0), db(3, 2, true)])

    expect(plain?.preferred).toBe(false)
    expect(named?.preferred).toBe(true)
  })

  it("is called a database above the control that picks one", () => {
    // The word comes off the kind, never off the type of the source:
    // "Schemas" over a list of Redis databases would be one word with two
    // meanings.
    expect(groupTitle(toListNodes([db(0, 0)]))).toBe("Databases")
    expect(groupTitle([group("public")])).toBe("Schemas")
    expect(groupTitle([])).toBe("Groups")
  })

  it("is called a database where the source calls its schema one (D229)", () => {
    const shop = {
      kind: "schema" as const,
      id: "shop",
      name: "shop",
      term: "database" as const,
      has_children: true,
      representations: [],
    }

    expect(groupTitle(toListNodes([shop]))).toBe("Databases")
    expect(callsDatabases([shop])).toBe(true)
    expect(callsDatabases([{ ...shop, term: "schema" as const }])).toBe(false)
  })

  it("is called a keyspace where the source calls its schema one (D341)", () => {
    const shop = {
      kind: "schema" as const,
      id: "shop",
      name: "shop",
      term: "keyspace" as const,
      has_children: true,
      representations: [],
    }

    expect(groupTitle(toListNodes([shop]))).toBe("Keyspaces")
    expect(toListNodes([shop])[0]?.term).toBe("keyspace")
  })
})

describe("a Kafka topic and consumer group (D305)", () => {
  const topic = (over: Partial<Extract<CatalogNode, { kind: "topic" }>> = {}) => ({
    kind: "topic" as const,
    id: "topic:orders",
    name: "orders",
    has_children: false,
    representations: [{ kind: "table" as const, title: "View the messages" }],
    partitions: 3,
    messages: 1,
    ...over,
  })
  const group = (over: Partial<Extract<CatalogNode, { kind: "consumer_group" }>> = {}) => ({
    kind: "consumer_group" as const,
    id: "group:billing",
    name: "billing",
    has_children: false,
    representations: [{ kind: "table" as const, title: "View the positions" }],
    state: "stable" as const,
    members: 2,
    ...over,
  })

  it("says how many partitions a topic has and the messages they span", () => {
    expect(first(toListNodes([topic()])).caption).toBe("3 partitions · 1 message")
    expect(first(toListNodes([topic({ messages: null, partitions: 1 })])).caption).toBe(
      "1 partition"
    )
    expect(first(toListNodes([topic()])).icon).toBe(ICONS.topic)
  })

  it("says how a group stands and how many are reading", () => {
    expect(first(toListNodes([group()])).caption).toBe("stable · 2 consumers")
    expect(first(toListNodes([group({ state: "empty", members: 0 })])).caption).toBe(
      "no consumers"
    )
    expect(roleOf(group())).toBe("leaf")
  })
})

describe("a RabbitMQ queue, stream and exchange (D326)", () => {
  const queue = (over: Partial<Extract<CatalogNode, { kind: "amqp_queue" }>> = {}) => ({
    kind: "amqp_queue" as const,
    id: "queue:%2F/billing",
    name: "billing",
    has_children: false,
    representations: [{ kind: "table" as const, title: "View the bindings" }],
    queue_type: "classic",
    ready: 3,
    unacknowledged: 0,
    consumers: 0,
    ...over,
  })
  const stream = {
    kind: "amqp_stream" as const,
    id: "stream:%2F/orders.log",
    name: "orders.log",
    has_children: false,
    representations: [{ kind: "table" as const, title: "View the messages" }],
    messages: 61,
    consumers: 1,
  }
  const exchange = (over: Partial<Extract<CatalogNode, { kind: "exchange" }>> = {}) => ({
    kind: "exchange" as const,
    id: "exchange:%2F/dp.orders",
    name: "dp.orders",
    has_children: false,
    representations: [{ kind: "table" as const, title: "View the bindings" }],
    exchange_type: "topic",
    ...over,
  })

  it("says a queue's type, what waits in it and who takes it", () => {
    expect(first(toListNodes([queue()])).caption).toBe("classic · 3 messages")
    expect(
      first(toListNodes([queue({ queue_type: "quorum", unacknowledged: 2, consumers: 1 })])).caption
    ).toBe("quorum · 3 messages · 2 unacknowledged · 1 consumer")
    expect(first(toListNodes([queue()])).icon).toBe(ICONS.amqp_queue)
    expect(roleOf(queue())).toBe("leaf")
  })

  it("says a stream's messages and readers", () => {
    expect(first(toListNodes([stream])).caption).toBe("61 messages · 1 consumer")
  })

  it("says an exchange's type, and whether only exchanges may publish to it", () => {
    expect(first(toListNodes([exchange()])).caption).toBe("topic")
    expect(first(toListNodes([exchange({ internal: true })])).caption).toBe("topic · internal")
  })
})

describe("a Binance symbol and its feeds (D317)", () => {
  const symbol = {
    kind: "symbol" as const,
    id: "spot:symbol:BTCUSDT",
    name: "BTCUSDT",
    has_children: true,
    representations: [],
    base: "BTC",
    quote: "USDT",
  }
  const feed = (feed: "candles" | "order_book") => ({
    kind: "feed" as const,
    id: `spot:symbol:BTCUSDT:${feed}`,
    name: feed,
    has_children: false,
    representations: [{ kind: "table" as const, title: "View as table" }],
    feed,
  })

  it("walks into a symbol, captioned by its assets", () => {
    expect(roleOf(symbol)).toBe("container")
    expect(first(toListNodes([symbol])).caption).toBe("BTC / USDT")
    expect(first(toListNodes([symbol])).icon).toBe(ICONS.symbol)
  })

  it("opens a feed, drawn by what it holds", () => {
    expect(roleOf(feed("candles"))).toBe("leaf")
    expect(first(toListNodes([feed("candles")])).icon).toBe(FEED_ICONS.candles)
    expect(first(toListNodes([feed("order_book")])).icon).toBe(FEED_ICONS.order_book)
  })
})

describe("a ZooKeeper znode (D298)", () => {
  const znode = (over: Partial<Extract<CatalogNode, { kind: "znode" }>> = {}) =>
    ({
      kind: "znode" as const,
      id: "/app/config",
      name: "config",
      has_children: false,
      representations: [{ kind: "text" as const, title: "Edit the data" }],
      data_length: 2048,
      children: 0,
      ...over,
    })

  it("opens for its data and holds its children as well", () => {
    const withChildren = znode({ has_children: true, children: 3 })

    expect(roleOf(withChildren)).toBe("leaf")
    expect(first(toListNodes([withChildren])).holdsNodes).toBe(true)
  })

  it("says how much data it holds and how many children", () => {
    expect(first(toListNodes([znode()])).caption).toBe("2.0 KB")
    expect(
      first(toListNodes([znode({ data_length: 0, children: 1, has_children: true })])).caption
    ).toBe("1 child")
    expect(first(toListNodes([znode({ ephemeral: true, children: 2 })])).caption).toBe(
      "2.0 KB · 2 children · ephemeral"
    )
  })

  it("is drawn as a branch with no data, and locked when it cannot be read", () => {
    expect(first(toListNodes([znode()])).icon).toBe(ICONS.znode)
    expect(
      first(toListNodes([znode({ data_length: 0, children: 1, has_children: true })])).icon
    ).toBe(ZNODE_BRANCH_ICON)
    const locked = first(
      toListNodes([znode({ readable: false, representations: [], data_length: 0 })])
    )
    expect(locked.icon).toBe(ZNODE_LOCKED_ICON)
    expect(locked.caption).toBe("no access")
    expect(locked.readable).toBe(false)
  })

  it("keeps ZooKeeper's own subtree marked as the server's", () => {
    expect(first(toListNodes([znode({ id: "/zookeeper", is_system: true })])).system).toBe(true)
  })
})

describe("groupsOf", () => {
  it("offers the schemas of a level and nothing else", () => {
    const nodes = toListNodes([
      { kind: "schema", id: "public", name: "public", has_children: true, representations: [] },
      {
        kind: "table",
        id: "t",
        name: "t",
        has_children: true,
        representations: [{ kind: "table", title: "View as table" }],
      },
    ])

    expect(groupsOf(nodes).map((node) => node.id)).toEqual(["public"])
  })

  it("marks a system schema so it is not the one selected by default", () => {
    const nodes = toListNodes([
      {
        kind: "schema",
        id: "pg_catalog",
        name: "pg_catalog",
        has_children: true,
        is_system: true,
        representations: [],
      },
      { kind: "schema", id: "public", name: "public", has_children: true, representations: [] },
    ])

    expect(at(nodes, 0).system).toBe(true)
    expect(at(nodes, 1).system).toBe(false)
  })
})

describe("toListNodes", () => {
  it("offers structure where the source says the node has one", () => {
    expect(
      first(
        toListNodes([
          {
            kind: "table",
            id: "public.orders",
            name: "orders",
            has_children: false,
            describable: true,
            representations: [{ kind: "table", title: "View as table" }],
          },
        ])
      ).describable
    ).toBe(true)
    expect(
      first(
        toListNodes([
          {
            kind: "file",
            id: "a.csv",
            name: "a.csv",
            has_children: false,
            size_bytes: 1,
            representations: [{ kind: "table", title: "View as table" }],
          },
        ])
      ).describable
    ).toBe(false)
    expect(
      first(
        toListNodes([
          {
            kind: "dataset",
            id: "b.xlsx/1",
            name: "Revenue",
            has_children: false,
            describable: true,
            representations: [{ kind: "table", title: "View as table" }],
          },
        ])
      ).describable
    ).toBe(true)
  })

  it("says what a sheet holds before it is opened", () => {
    const node = first(
      toListNodes([
        {
          kind: "dataset",
          id: "b.xlsx/1",
          name: "Revenue",
          has_children: false,
          row_count: 120,
          column_count: 3,
          representations: [{ kind: "table", title: "View as table" }],
        },
      ])
    )

    expect(node.caption).toBe("120 rows · 3 columns")
    expect(node.icon).toBe("grid_on")
  })

  it("counts one row as one, and says when a sheet is hidden", () => {
    const node = first(
      toListNodes([
        {
          kind: "dataset",
          id: "b.xlsx/3",
          name: "Working notes",
          has_children: false,
          row_count: 1,
          column_count: 1,
          hidden: true,
          representations: [{ kind: "table", title: "View as table" }],
        },
      ])
    )

    expect(node.caption).toBe("1 row · 1 column · hidden")
  })

  it("draws an entry of an archive by what opening it shows", () => {
    const [file, folder, link] = toListNodes([
      {
        kind: "entry",
        id: "bundle.zip/readme.md",
        name: "readme.md",
        has_children: false,
        size_bytes: 2048,
        representations: [{ kind: "markdown", title: "View as document" }],
      },
      {
        kind: "entry",
        id: "bundle.zip/docs",
        name: "docs",
        has_children: true,
        representations: [],
      },
      {
        kind: "entry",
        id: "bundle.zip/elsewhere",
        name: "elsewhere",
        has_children: false,
        is_link: true,
        representations: [],
      },
    ])

    expect(file?.icon).toBe("article")
    expect(file?.caption).toBe("2.0 KB")
    expect(file?.role).toBe("leaf")
    expect(folder?.icon).toBe("folder_open")
    expect(folder?.role).toBe("container")
    expect(link?.caption).toBe("link")
  })

  it("draws a workbook as a place, since that is what it is", () => {
    const node = first(
      toListNodes([
        {
          kind: "file",
          id: "b.xlsx",
          name: "b.xlsx",
          has_children: true,
          size_bytes: 4096,
          representations: [],
        },
      ])
    )

    expect(node.role).toBe("container")
    expect(node.icon).toBe("folder_open")
  })

  it("keeps id and name", () => {
    const nodes: CatalogNode[] = [
      { kind: "schema", id: "public", name: "public", has_children: true, representations: [] },
    ]

    const node = first(toListNodes(nodes))

    expect(node.id).toBe("public")
    expect(node.label).toBe("public")
  })

  it("shows the row estimate of a table as the caption", () => {
    const node = first(
      toListNodes([
        {
          kind: "table",
          id: "public.users",
          name: "users",
          has_children: true,
          row_count_estimate: 1234,
          representations: [{ kind: "table", title: "View as table" }],
        },
      ])
    )

    expect(node.caption).toContain("1234")
  })

  it("says so in the same column when a table has no estimate yet", () => {
    const node = first(
      toListNodes([
        {
          kind: "table",
          id: "public.users",
          name: "users",
          has_children: true,
          row_count_estimate: null,
          representations: [{ kind: "table", title: "View as table" }],
        },
      ])
    )

    // Filled rather than blank: a column empty on some rows reads as one
    // nobody filled in, and "no answer" must not look like "no rows".
    expect(node.caption).toBe("N/A")
    expect(node.captionHint).toContain("analysed")
  })

  it("draws a hypertable as Timescale and a plain table as a table", () => {
    const [plain, hyper] = toListNodes([
      {
        kind: "table",
        id: "public.events",
        name: "events",
        has_children: true,
        representations: [{ kind: "table", title: "View as table" }],
      },
      {
        kind: "table",
        id: "public.metrics",
        name: "metrics",
        has_children: true,
        representations: [{ kind: "table", title: "View as table" }],
        specialization: { kind: "timescale_hypertable" },
      },
    ])

    expect(plain?.icon).toBe(ICONS.table)
    expect(hyper?.icon).toBe(TIMESCALE_ICON)
  })

  it("draws a continuous aggregate as Timescale, not as a stored view", () => {
    const [plain, aggregate] = toListNodes([
      {
        kind: "view",
        id: "public.daily",
        name: "daily",
        has_children: true,
        is_materialized: true,
        representations: [{ kind: "table", title: "View as table" }],
      },
      {
        kind: "view",
        id: "public.hourly",
        name: "hourly",
        has_children: true,
        is_materialized: true,
        representations: [{ kind: "table", title: "View as table" }],
        specialization: { kind: "timescale_continuous_aggregate" },
      },
    ])

    expect(plain?.icon).toBe(MATERIALIZED_VIEW_ICON)
    expect(aggregate?.icon).toBe(TIMESCALE_ICON)
  })

  it("distinguishes a materialized view from a plain one", () => {
    const plain = first(
      toListNodes([
        {
          kind: "view",
          id: "v",
          name: "v",
          has_children: true,
          representations: [{ kind: "table", title: "View as table" }],
        },
      ])
    )
    const materialized = first(
      toListNodes([
        {
          kind: "view",
          id: "m",
          name: "m",
          has_children: true,
          is_materialized: true,
          representations: [{ kind: "table", title: "View as table" }],
        },
      ])
    )

    // By its icon and by nothing else, the way every other kind says what it
    // is. A word beside the eye made the view the one row in the list that
    // named its kind twice.
    expect(plain.icon).toBe(ICONS.view)
    expect(materialized.icon).toBe(MATERIALIZED_VIEW_ICON)
    // Both stand in the counted column with a word saying nothing is stored
    // to count, which is the question a table answers with an estimate.
    expect(plain.caption).toBe("N/A")
    expect(materialized.caption).toBe("N/A")
    expect(plain.captionHint).toContain("stores no rows")
  })

  it("gives every visible kind its own icon", () => {
    const icons = toListNodes([
      { kind: "schema", id: "s", name: "s", has_children: true, representations: [] },
      {
        kind: "table",
        id: "t",
        name: "t",
        has_children: true,
        representations: [{ kind: "table", title: "View as table" }],
      },
      {
        kind: "view",
        id: "v",
        name: "v",
        has_children: true,
        representations: [{ kind: "table", title: "View as table" }],
      },
      { kind: "directory", id: "d", name: "d", has_children: true, representations: [] },
    ]).map((node) => node.icon)

    expect(new Set(icons).size).toBe(4)
  })

  it("carries the row estimate only for tables", () => {
    const mapped = toListNodes([
      { kind: "schema", id: "s", name: "s", has_children: true, representations: [] },
      {
        kind: "table",
        id: "t",
        name: "t",
        has_children: true,
        row_count_estimate: 12,
        representations: [{ kind: "table", title: "View as table" }],
      },
    ])

    expect(at(mapped, 0).rowEstimate).toBeNull()
    expect(at(mapped, 1).rowEstimate).toBe(12)
  })
})

describe("file sources", () => {
  it("labels a directory and does not call it readable", () => {
    const node = first(
      toListNodes([
        {
          kind: "directory",
          id: "reports",
          name: "reports",
          has_children: true,
          representations: [],
        },
      ])
    )

    expect(node.label).toBe("reports")
    expect(node.role).toBe("container")
    expect(node.readable).toBe(false)
  })

  it("shows the size of a file as the caption", () => {
    const node = first(
      toListNodes([
        {
          kind: "file",
          id: "reports/q3.csv",
          name: "q3.csv",
          has_children: false,
          size_bytes: 2048,
          representations: [{ kind: "table", title: "View as table" }],
        },
      ])
    )

    expect(node.caption).toContain("2")
    expect(node.caption).toMatch(/KB/i)
  })

  it("marks a readable file as readable and an opaque one as not", () => {
    const mapped = toListNodes([
      {
        kind: "file",
        id: "a.csv",
        name: "a.csv",
        has_children: false,
        size_bytes: 1,
        representations: [{ kind: "table", title: "View as table" }],
      },
      {
        kind: "file",
        id: "b.txt",
        name: "b.txt",
        has_children: false,
        size_bytes: 1,
        representations: [
          { kind: "text", title: "View as text" },
          { kind: "table", title: "View as table" },
        ],
      },
      {
        kind: "file",
        id: "c.png",
        name: "c.png",
        has_children: false,
        size_bytes: 1,
        representations: [],
      },
    ])

    expect(at(mapped, 0).readable).toBe(true)
    expect(at(mapped, 1).readable).toBe(true)
    expect(at(mapped, 2).readable).toBe(false)
  })

  it("has no row estimate for a file: counting rows means reading it", () => {
    const node = first(
      toListNodes([
        {
          kind: "file",
          id: "a.csv",
          name: "a.csv",
          has_children: false,
          size_bytes: 1,
          representations: [{ kind: "table", title: "View as table" }],
        },
      ])
    )

    expect(node.rowEstimate).toBeNull()
  })

  it("tells the three kinds of file apart by icon", () => {
    const icons = toListNodes([
      {
        kind: "file",
        id: "a.csv",
        name: "a.csv",
        has_children: false,
        size_bytes: 1,
        representations: [{ kind: "table", title: "View as table" }],
      },
      {
        kind: "file",
        id: "b.txt",
        name: "b.txt",
        has_children: false,
        size_bytes: 1,
        representations: [{ kind: "text", title: "View as text" }],
      },
      {
        kind: "file",
        id: "c.png",
        name: "c.png",
        has_children: false,
        size_bytes: 1,
        representations: [],
      },
    ]).map((node) => node.icon)

    expect(new Set(icons).size).toBe(3)
  })

  it("marks a table and a view as readable and a schema as not", () => {
    const mapped = toListNodes([
      {
        kind: "table",
        id: "t",
        name: "t",
        has_children: true,
        representations: [{ kind: "table", title: "View as table" }],
      },
      {
        kind: "view",
        id: "v",
        name: "v",
        has_children: true,
        representations: [{ kind: "table", title: "View as table" }],
      },
      { kind: "schema", id: "s", name: "s", has_children: true, representations: [] },
    ])

    expect(at(mapped, 0).readable).toBe(true)
    expect(at(mapped, 1).readable).toBe(true)
    expect(at(mapped, 2).readable).toBe(false)
  })

  it("shows where we are once a step has been taken", () => {
    expect(showsPath(2, [group("public")])).toBe(true)
  })

  it("shows the path at the top of a level that offers no groupings", () => {
    // A personal directory: nothing to filter by, so the head has room for
    // the path and it is there before the first step rather than appearing
    // on it. Read off what the level holds, never off the type of source.
    expect(showsPath(1, [])).toBe(true)
  })

  it("hides a path of one step next to a choice of groupings", () => {
    // A database at its root: the head says which schema is on, and a path
    // of one step beside it would say nothing.
    expect(showsPath(1, [group("public")])).toBe(false)
  })

  it("writes the path of a level from the root of the connection", () => {
    expect(levelPath("reports/2026")).toBe("/reports/2026")
  })

  it("calls the root itself a path", () => {
    // The level nothing has been opened from is still somewhere, and "/" is
    // what its owner would type into the folder of a connection.
    expect(levelPath(null)).toBe("/")
  })

  it("walks into the section of reports and opens a report", () => {
    // One kind covers both, as `entry` does for an archive: the section has
    // children and a report does not (D55).
    const section: CatalogNode = {
      kind: "report",
      id: "pg_dataplayer",
      name: "System",
      has_children: true,
      representations: [],
    }
    const report: CatalogNode = {
      kind: "report",
      id: "pg_dataplayer.processes",
      name: "Processes",
      description: "Backends connected now",
      has_children: false,
      representations: [{ kind: "table", title: "View as table" }],
    }

    expect(roleOf(section)).toBe("container")
    expect(roleOf(report)).toBe("leaf")

    const mapped = toListNodes([section, report])
    expect(at(mapped, 0).readable).toBe(false)
    expect(at(mapped, 1).readable).toBe(true)
    // The source writes the line; the list does not invent one.
    expect(at(mapped, 0).caption).toBeUndefined()
    expect(at(mapped, 1).caption).toBe("Backends connected now")
    expect(at(mapped, 0).icon).not.toBe(at(mapped, 1).icon)
  })
})

describe("a bucket", () => {
  it("is drawn apart from the folders in it (D381)", () => {
    const folder = { kind: "directory" as const, id: "b/x", name: "x", has_children: true, representations: [] }
    const bucket = { ...folder, kind: "bucket" as const, id: "b", name: "b" }

    const [top, inner] = toListNodes([bucket, folder])

    expect(top?.icon).toBe(ICONS.bucket)
    expect(top?.icon).not.toBe(inner?.icon)
    expect(top?.role).toBe("container")
  })
})

describe("the icons a catalog row draws", () => {
  /**
   * Every name must exist in the Symbols Outlined font.
   *
   * An unsupported name makes `q-icon` draw the literal word, which overflows
   * its 18px box and covers the tick box beside it. The bundled list keys
   * `grid_on` as `symOutlinedGridOn`.
   */
  it("are all in the bundled font", () => {
    const bundled: unknown = bundledIcons
    const known = new Set(
      Array.isArray(bundled) ? (bundled as string[]) : Object.keys(bundled as object)
    )
    const keyOf = (name: string) =>
      "symOutlined" + name.split("_").map((part) => part[0]?.toUpperCase() + part.slice(1)).join("")

    const used = [
      ...Object.values(ICONS),
      ...Object.values(FEED_ICONS),
      REPORT_SECTION_ICON,
      MATERIALIZED_VIEW_ICON,
      ZNODE_BRANCH_ICON,
      ZNODE_LOCKED_ICON,
    ]
    expect(used.length).toBeGreaterThan(0)
    expect(used.filter((name) => !known.has(keyOf(name)))).toEqual([])
  })
})

describe("a folder that says what it admits (D542)", () => {
  it("carries its own actions, so a tick is not judged by its kind alone", () => {
    const [folder, plain] = toListNodes([
      {
        kind: "directory",
        id: "inst/schedules",
        name: "Schedules",
        has_children: true,
        representations: [],
        actions: ["create_backup_schedule"],
      },
      { kind: "directory", id: "inst.db", name: "db", has_children: true, representations: [] },
    ])
    expect(folder?.actions).toEqual(["create_backup_schedule"])
    expect(plain && "actions" in plain).toBe(false)
  })
})
