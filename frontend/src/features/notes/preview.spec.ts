import { describe, expect, it } from "vitest"

import { noteHeading } from "./notes"

describe("note headings in the preview", () => {
  it("uses the title when one was written", () => {
    expect(noteHeading({ title: "  Meeting  ", body: "First line" })).toBe("Meeting")
  })

  it("uses the first line when the title is empty", () => {
    expect(noteHeading({ title: "", body: "\nFirst line\nSecond line" })).toBe("First line")
  })

  it("leaves an empty note without a heading", () => {
    expect(noteHeading({ title: " ", body: "\n " })).toBe("")
  })
})
