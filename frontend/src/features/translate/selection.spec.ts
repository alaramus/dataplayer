import { afterEach, beforeEach, describe, expect, it } from "vitest"

import { documentSelection, fieldSelection, nonEmpty } from "./selection"

describe("reading a selection", () => {
  let area: HTMLTextAreaElement

  beforeEach(() => {
    area = document.createElement("textarea")
    area.value = "Hello brave new world"
    document.body.appendChild(area)
  })

  afterEach(() => {
    area.remove()
    window.getSelection()?.removeAllRanges()
  })

  it("reads a field's selected slice, and none where nothing is selected", () => {
    area.setSelectionRange(6, 11)
    expect(fieldSelection(area)).toBe("brave")
    area.setSelectionRange(4, 4)
    expect(fieldSelection(area)).toBe("")
    expect(fieldSelection(null)).toBe("")
  })

  it("reads rendered text, and only inside the surface asked for", () => {
    const prose = document.createElement("p")
    prose.textContent = "Read this passage aloud"
    document.body.appendChild(prose)
    const range = document.createRange()
    range.selectNodeContents(prose)
    range.collapse(true)
    range.setEnd(prose.firstChild as Node, 9)
    window.getSelection()?.addRange(range)

    expect(documentSelection()).toBe("Read this")
    expect(documentSelection(prose)).toBe("Read this")
    const elsewhere = document.createElement("div")
    document.body.appendChild(elsewhere)
    expect(documentSelection(elsewhere)).toBe("")
    prose.remove()
    elsewhere.remove()
  })

  it("calls only real text non-empty", () => {
    expect(nonEmpty(" hello ")).toBe(true)
    expect(nonEmpty("   ")).toBe(false)
    expect(nonEmpty("")).toBe(false)
  })
})
