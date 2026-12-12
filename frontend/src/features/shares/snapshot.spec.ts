import { describe, expect, it } from "vitest"

import type { ShareSnapshotTarget } from "@/client"

import { snapshotGrid } from "./snapshot"

const TYPE = { sql: "text", category: "string" } as const

const RESOLVED: ShareSnapshotTarget = {
  state: "snapshot",
  share_id: "share-1",
  connector_label: "warehouse",
  node_label: "orders",
  shared_by: "Maxim",
  view: {
    kind: "rows",
    filters: [{ column: "total", op: "gt", value: "10" }],
    sort: [{ column: "name", descending: true }],
    page_size: 2,
    column_order: ["size", "name"],
    pinned_left: ["size"],
    column_visibility: { secret: false },
    column_sizing: { name: 240 },
  },
  snapshot: {
    columns: [
      { name: "size", type: TYPE },
      { name: "name", type: TYPE },
    ],
    rows: [
      ["3", "c"],
      ["4", "d"],
    ],
    captured_at: "2026-12-12T10:00:00Z",
  },
}

describe("snapshotGrid", () => {
  it("draws exactly the captured columns, read-only, under the sender's layout", () => {
    const grid = snapshotGrid(RESOLVED)

    expect(grid.columns.map((column) => column.id)).toEqual(["size", "name"])
    expect(grid.columns.every((column) => column.sortable === false)).toBe(true)
    expect(grid.columns.every((column) => column.editable === false)).toBe(true)
    expect(grid.rows).toEqual([
      { id: "0", values: ["3", "c"] },
      { id: "1", values: ["4", "d"] },
    ])
    expect(grid.layout.columnOrder).toEqual(["size", "name"])
    expect(grid.layout.pinnedLeft).toEqual(["size"])
    expect(grid.pageSize).toBe(100)
    expect(grid.filters).toEqual(RESOLVED.view.filters)
    expect(grid.sort).toEqual(RESOLVED.view.sort)
  })
})
