import { describe, expect, it } from "vitest"

import { listPlace, MAX_OPEN_BRANCHES, samePlace, treePlace } from "./place"

describe("where a catalog's tab says it stands", () => {
  it("keeps nothing for the top of the connection", () => {
    expect(listPlace(null)).toEqual({})
    expect(listPlace("")).toEqual({})
    expect(listPlace("/reports")).toEqual({ startAt: "/reports" })
  })

  it("keeps a tree's branches once each, the last opened when there are too many", () => {
    expect(treePlace([])).toEqual({})
    expect(treePlace(["a", "b", "a"])).toEqual({ open: ["a", "b"] })
    const many = Array.from({ length: MAX_OPEN_BRANCHES + 5 }, (_, index) => `n${index}`)
    const kept = treePlace(many).open ?? []
    expect(kept).toHaveLength(MAX_OPEN_BRANCHES)
    expect(kept.at(-1)).toBe(`n${MAX_OPEN_BRANCHES + 4}`)
  })

  it("tells the same place from another", () => {
    expect(samePlace({}, { open: [] })).toBe(true)
    expect(samePlace({ startAt: "a" }, { startAt: "a" })).toBe(true)
    expect(samePlace({ open: ["a", "b"] }, { open: ["a"] })).toBe(false)
  })
})
