import { beforeEach, describe, expect, it } from "vitest"

import { serverStorageKey } from "@/shared/servers/context"

import {
  expandTabsBlock,
  rememberExpandedTabs,
  storedExpandedTabs,
} from "./expandedTabs"

const KEY = serverStorageKey("dataplayer-tab-names-expanded")

describe("remembered expanded tabs", () => {
  beforeEach(() => localStorage.clear())

  it("starts collapsed, as strips have always shrunk", () => {
    expect(storedExpandedTabs()).toBe(false)
  })

  it("remembers the choice either way", () => {
    rememberExpandedTabs(true)
    expect(storedExpandedTabs()).toBe(true)

    rememberExpandedTabs(false)
    expect(storedExpandedTabs()).toBe(false)
  })

  it("is off outside Data, and in Data while nothing is shrunk", () => {
    expect(expandTabsBlock("dashboards", true, 2)).toBe("data")
    expect(expandTabsBlock("ai", false, 0)).toBe("data")
    expect(expandTabsBlock("data", false, 0)).toBe("none")
    expect(expandTabsBlock("data", false, 2)).toBeNull()
    // Expanded stays pressable with nothing shrunk: it hands the names back.
    expect(expandTabsBlock("data", true, 0)).toBeNull()
  })

  it("reads anything else as collapsed", () => {
    localStorage.setItem(KEY, "something else")

    expect(storedExpandedTabs()).toBe(false)
  })
})
