import { describe, expect, it } from "vitest"

import { groupConnectorsByType, shownConnectors } from "./connectorListSettings"

function connector(name: string, adapterType: string, active = true) {
  return { name, adapter_type: adapterType, active }
}

describe("which connections the list shows", () => {
  const rows = [
    connector("shop", "postgres"),
    connector("old-shop", "postgres", false),
    connector("cache", "redis"),
  ]
  const isActive = (one: (typeof rows)[number]) => one.active

  it("shows every connection while inactive ones are allowed", () => {
    expect(shownConnectors(rows, { onlyActive: false, groupByType: false }, isActive)).toEqual(rows)
  })

  it("drops inactive connections when only active ones are asked for", () => {
    expect(
      shownConnectors(rows, { onlyActive: true, groupByType: false }, isActive).map((one) => one.name)
    ).toEqual(["shop", "cache"])
  })

  it("shows nothing when no connection is active", () => {
    const off = [connector("old-shop", "postgres", false)]
    expect(shownConnectors(off, { onlyActive: true, groupByType: true }, isActive)).toEqual([])
  })
})

describe("connections grouped by type", () => {
  it("puts every connection of a type under one heading, in arrival order", () => {
    const rows = [
      connector("shop", "postgres"),
      connector("cache", "redis"),
      connector("analytics", "postgres"),
    ]
    const titles = new Map([
      ["postgres", "PostgreSQL"],
      ["redis", "Redis"],
    ])

    const groups = groupConnectorsByType(rows, (type) => titles.get(type))

    expect(groups.map((group) => group.title)).toEqual(["PostgreSQL", "Redis"])
    expect(groups[0]?.connectors.map((one) => one.name)).toEqual(["shop", "analytics"])
    expect(groups[1]?.connectors.map((one) => one.name)).toEqual(["cache"])
  })

  it("stands a type under its own name while nobody titles it", () => {
    const groups = groupConnectorsByType([connector("vault", "unknown-type")])

    expect(groups).toEqual([
      {
        adapterType: "unknown-type",
        title: "unknown-type",
        connectors: [connector("vault", "unknown-type")],
      },
    ])
  })

  it("groups nothing into nothing", () => {
    expect(groupConnectorsByType([])).toEqual([])
  })
})
