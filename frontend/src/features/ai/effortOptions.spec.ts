import { describe, expect, it } from "vitest"

import { EFFORTS, EFFORT_DEFAULT, effortOptions } from "./modelOptions"

describe("the effort choices", () => {
  it("offers the provider default first, then the one scale every provider maps", () => {
    const options = effortOptions()

    expect(options.map((option) => option.value)).toEqual([EFFORT_DEFAULT, ...EFFORTS])
    expect(options[0]?.label).toBe("Provider default")
    expect(options.map((option) => option.label)).toEqual([
      "Provider default",
      "Low",
      "Medium",
      "High",
      "Extra high",
      "Max",
    ])
  })
})
