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

  it("keeps the strips with an icon-only tab, once each", () => {
    const control = createTabNamesControl(false)

    control.reportIconTabs("a", true)
    control.reportIconTabs("a", true)
    control.reportIconTabs("b", true)
    expect([...control.iconOnlyStrips.value].sort()).toEqual(["a", "b"])

    control.reportIconTabs("a", false)
    expect([...control.iconOnlyStrips.value]).toEqual(["b"])
  })
})
