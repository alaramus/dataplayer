import { describe, expect, it } from "vitest"

import {
  applyColumnMove,
  columnMoveIndex,
  draggedRowBlock,
  rowMoveInsertion,
  spanBeforeId,
} from "./dragMove"

describe("where a drag lands", () => {
  it("names the span whose first half the pointer is over, and the end past the last", () => {
    const spans = [
      { id: "a", start: 0, end: 100 },
      { id: "b", start: 100, end: 200 },
      { id: "c", start: 200, end: 300 },
    ]

    expect(spanBeforeId(spans, 10)).toBe("a")
    expect(spanBeforeId(spans, 140)).toBe("b")
    expect(spanBeforeId(spans, 240)).toBe("c")
    // Past the last span's midpoint is the end, which is null.
    expect(spanBeforeId(spans, 260)).toBeNull()
    expect(spanBeforeId(spans, 400)).toBeNull()
    expect(spanBeforeId([], 10)).toBeNull()
  })

  it("puts a column before the one it was dropped on, from either side", () => {
    const physical = ["id", "name", "note"]

    expect(columnMoveIndex(physical, "note", "id")).toBe(0)
    expect(columnMoveIndex(physical, "id", "note")).toBe(1)
    expect(columnMoveIndex(physical, "id", null)).toBe(2)
    expect(columnMoveIndex(physical, "name", null)).toBe(2)
  })

  it("refuses a column drop that leaves the column where it stands", () => {
    const physical = ["id", "name", "note"]

    expect(columnMoveIndex(physical, "id", "name")).toBeNull()
    expect(columnMoveIndex(physical, "note", null)).toBeNull()
    expect(columnMoveIndex(physical, "name", "name")).toBeNull()
    expect(columnMoveIndex(physical, "ghost", "id")).toBeNull()
    expect(columnMoveIndex(physical, "id", "ghost")).toBeNull()
  })

  it("applies a column move to the source's own order", () => {
    expect(applyColumnMove(["id", "name", "note"], "note", 0)).toEqual([
      "note",
      "id",
      "name",
    ])
    expect(applyColumnMove(["id", "name", "note"], "id", 2)).toEqual([
      "name",
      "note",
      "id",
    ])
    expect(applyColumnMove(["id"], "id", 5)).toEqual(["id"])
  })

  it("carries every ticked row when the dragged row is one of them", () => {
    expect(draggedRowBlock([2, 0], 2, 5)).toEqual([0, 2])
    expect(draggedRowBlock([0, 2], 4, 5)).toEqual([4])
    expect(draggedRowBlock([], 1, 5)).toEqual([1])
    expect(draggedRowBlock([0, 9], 0, 5)).toEqual([0])
    expect(draggedRowBlock([0], 9, 5)).toEqual([])
  })

  it("accepts a row drop that changes the order, counted as read", () => {
    // Before the row that stood third, and past the last row of the page.
    expect(rowMoveInsertion(5, [0], 2)).toBe(2)
    expect(rowMoveInsertion(5, [0], 5)).toBe(5)
    expect(rowMoveInsertion(5, [4], 0)).toBe(0)
    expect(rowMoveInsertion(5, [1, 3], 5)).toBe(5)
  })

  it("refuses a row drop that leaves every row where it stood", () => {
    expect(rowMoveInsertion(5, [2], 2)).toBeNull()
    expect(rowMoveInsertion(5, [2], 3)).toBeNull()
    expect(rowMoveInsertion(5, [1, 2], 1)).toBeNull()
    expect(rowMoveInsertion(5, [1, 2], 3)).toBeNull()
    // A block that is not contiguous still changes when dropped between its
    // own rows: the second row of it comes along.
    expect(rowMoveInsertion(5, [1, 3], 2)).toBe(2)
  })

  it("refuses a row drop outside the page", () => {
    expect(rowMoveInsertion(5, [0], -1)).toBeNull()
    expect(rowMoveInsertion(5, [0], 6)).toBeNull()
    expect(rowMoveInsertion(5, [], 2)).toBeNull()
  })
})
