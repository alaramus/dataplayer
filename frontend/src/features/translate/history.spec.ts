import { describe, expect, it } from "vitest"

import {
  alreadyRecorded,
  historyPreview,
  restoredSourceChoice,
} from "./history"

describe("the translation history's own rules", () => {
  it("shows about the first five words of a source text", () => {
    expect(historyPreview("one two three four five six seven")).toBe("one two three four five…")
    expect(historyPreview("just these words")).toBe("just these words")
    expect(historyPreview("  spaced   out\nwords here  ")).toBe("spaced out words here")
    expect(historyPreview("")).toBe("")
  })

  it("cuts one huge word at the character ceiling", () => {
    const preview = historyPreview("x".repeat(200))
    expect(preview.endsWith("…")).toBe(true)
    expect(preview.length).toBe(81)
  })

  it("knows an unchanged text is already the entry being edited", () => {
    const recorded = { text: "Hello", sourceLanguage: "de" }
    expect(alreadyRecorded(recorded, "Hello", "de-DE")).toBe(true)
    expect(alreadyRecorded(recorded, "Hello", "en")).toBe(false)
    expect(alreadyRecorded(recorded, "Hello again", "de")).toBe(false)
    expect(alreadyRecorded(null, "Hello", "de")).toBe(false)
  })

  it("restores an entry's language where the window offers it", () => {
    const offered = ["auto", "en", "ru", "de"]
    expect(restoredSourceChoice("de", offered)).toBe("de")
    expect(restoredSourceChoice("de-DE", offered)).toBe("de")
    expect(restoredSourceChoice("auto", offered)).toBe("auto")
    expect(restoredSourceChoice("ja", offered)).toBe("auto")
  })
})
