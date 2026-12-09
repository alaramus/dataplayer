import { describe, expect, it } from "vitest"

import { pickedValue, pickerValue } from "./dateTime"

describe("the date-time picker's value", () => {
  it("feeds the UTC spellings to the picker as they stand", () => {
    expect(pickerValue("instant", "2026-01-15T03:00:00Z")).toBe("2026-01-15T03:00:00Z")
    expect(pickerValue("clock", "03:00")).toBe("03:00")
    expect(pickerValue("date", "2026-01-15")).toBe("2026-01-15")
    expect(pickedValue("instant", "2026-01-15T03:00:00Z", "2026-01-20T03:00:00Z")).toBe(
      "2026-01-20T03:00:00Z"
    )
    expect(pickedValue("date", "2026-01-15", "2026-01-20")).toBe("2026-01-20")
  })

  it("writes a picked day and time back around the offset and separator that were there", () => {
    const current = "2026-01-15 03:00:00+03:00"
    expect(pickerValue("timestamp", current)).toBe("2026-01-15T03:00:00")
    expect(pickedValue("timestamp", current, "2026-01-20T04:30:00")).toBe(
      "2026-01-20 04:30:00+03:00"
    )
  })

  it("keeps a fraction and a Z a pick does not touch", () => {
    expect(pickedValue("timestamp", "2026-01-15T03:00:00.123Z", "2026-01-20T03:00:00")).toBe(
      "2026-01-20T03:00:00.123Z"
    )
    expect(pickedValue("timestamp", "2026-01-15T03:00:00+00:00", "2026-01-20T03:00:00")).toBe(
      "2026-01-20T03:00:00+00:00"
    )
  })

  it("does not invent seconds a value never had, and honours seconds a pick chose", () => {
    const current = "2026-01-15T03:00+03:00"
    expect(pickerValue("timestamp", current)).toBe("2026-01-15T03:00:00")
    expect(pickedValue("timestamp", current, "2026-01-20T03:00:00")).toBe(
      "2026-01-20T03:00+03:00"
    )
    expect(pickedValue("timestamp", current, "2026-01-20T03:00:05")).toBe(
      "2026-01-20T03:00:05+03:00"
    )
  })

  it("writes a whole moment for a value that had none", () => {
    expect(pickerValue("timestamp", "")).toBe("")
    expect(pickedValue("timestamp", "", "2026-01-20T00:00:00")).toBe("2026-01-20T00:00:00")
    expect(pickedValue("time", "", "04:30:00")).toBe("04:30:00")
  })

  it("keeps a time's seconds, fraction and zone around a pick", () => {
    expect(pickerValue("time", "03:00:00+03:00")).toBe("03:00:00")
    expect(pickedValue("time", "03:00:00+03:00", "04:30:00")).toBe("04:30:00+03:00")
    expect(pickedValue("time", "03:00:00.5Z", "04:30:00")).toBe("04:30:00.5Z")
    expect(pickedValue("time", "03:00", "04:30:00")).toBe("04:30")
  })

  it("leaves a value the picker cannot read to the picker, and a pick as it came", () => {
    expect(pickerValue("timestamp", "2026-01-15T03:")).toBe("2026-01-15T03:")
    expect(pickedValue("timestamp", "not a moment", "2026-01-20T00:00:00")).toBe(
      "2026-01-20T00:00:00"
    )
    expect(pickedValue("time", "never", "04:30:00")).toBe("04:30:00")
  })
})
