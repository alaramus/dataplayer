import { beforeEach, describe, expect, it } from "vitest"

import { serverStorageKey } from "@/shared/servers/context"

import { rememberExpandedTabs, storedExpandedTabs } from "./expandedTabs"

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

  it("reads anything else as collapsed", () => {
    localStorage.setItem(KEY, "something else")

    expect(storedExpandedTabs()).toBe(false)
  })
})
