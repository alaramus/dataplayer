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

  it("is off only outside Data", () => {
    expect(expandTabsBlock("dashboards")).toBe("data")
    expect(expandTabsBlock("ai")).toBe("data")
    expect(expandTabsBlock("pipelines")).toBe("data")
    // In Data it is always pressed, both ways: neither direction waits on
    // a strip having shrunk tabs to their icons first.
    expect(expandTabsBlock("data")).toBeNull()
  })

  it("reads anything else as collapsed", () => {
    localStorage.setItem(KEY, "something else")

    expect(storedExpandedTabs()).toBe(false)
  })
})
