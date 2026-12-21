import { describe, expect, it, vi } from "vitest"

import { createTabNamesControl } from "./tabNames"

describe("tab names control", () => {
  it("toggles and says so", () => {
    const told = vi.fn()
    const control = createTabNamesControl(false, told)

    control.toggleExpanded()
    expect(control.expanded.value).toBe(true)
    expect(told).toHaveBeenCalledWith(true)

    control.toggleExpanded()
    expect(control.expanded.value).toBe(false)
    expect(told).toHaveBeenCalledWith(false)
  })
})
