import { describe, expect, it } from "vitest"

import { rowActionsPosition } from "./rowActionsPosition"

describe("row action position", () => {
  const geometry = {
    cellLeft: 360,
    cellWidth: 72,
    numberLeft: 392,
    numberWidth: 8,
    y: 200,
    width: 80,
    height: 32,
    viewportHeight: 600,
  }

  it("places the bubble at the left edge of the cell, clear of the number", () => {
    expect(rowActionsPosition(geometry)).toEqual({
      side: "left",
      left: 284.8,
      top: 184,
      pointerY: 16,
    })
  })

  it("places it to the right when there is no room on the left", () => {
    const position = rowActionsPosition({ ...geometry, cellLeft: 0, numberLeft: 32 })
    expect(position.side).toBe("right")
    expect(position.left).toBe(46)
  })

  it("keeps the bubble inside the vertical viewport", () => {
    expect(rowActionsPosition({ ...geometry, y: 590 })).toMatchObject({
      top: 564,
      pointerY: 24,
    })
  })
})
