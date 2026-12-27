import { beforeEach, describe, expect, it } from "vitest"

import { rememberedConnectorListSettings, rememberConnectorListSettings } from "./connectorListMemory"

beforeEach(() => {
  localStorage.clear()
})

describe("what the list of connections remembers about its settings", () => {
  it("says nothing at all before anybody has chosen", () => {
    expect(rememberedConnectorListSettings()).toBeUndefined()
  })

  it("gives back exactly what was chosen", () => {
    rememberConnectorListSettings({ onlyActive: true, groupByType: false })

    expect(rememberedConnectorListSettings()).toEqual({
      onlyActive: true, groupByType: false,
    })
  })

  it("still reads settings saved before the animated background moved out of them", () => {
    rememberConnectorListSettings({ onlyActive: true, groupByType: false })
    const key = Object.keys(localStorage).find((one) => one.includes("connector-list-settings"))
    localStorage.setItem(
      key ?? "",
      JSON.stringify({ version: 1, onlyActive: true, groupByType: false, showDataNetwork: false })
    )

    expect(rememberedConnectorListSettings()).toEqual({
      onlyActive: true, groupByType: false,
    })
  })

  it("ignores what it cannot read", () => {
    rememberConnectorListSettings({ onlyActive: true, groupByType: true })
    const key = Object.keys(localStorage).find((one) => one.includes("connector-list-settings"))
    localStorage.setItem(key ?? "", "{ not json")

    expect(rememberedConnectorListSettings()).toBeUndefined()
  })
})
