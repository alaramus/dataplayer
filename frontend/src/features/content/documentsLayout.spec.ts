import { beforeEach, describe, expect, it } from "vitest"

import { loadDocumentLayout, saveDocumentLayout } from "./documentsLayout"

describe("cards or trees, kept per collection (D525)", () => {
  beforeEach(() => localStorage.clear())

  it("reads as cards until a collection is set to trees", () => {
    expect(loadDocumentLayout("c1", "films")).toBe("cards")
    saveDocumentLayout("c1", "films", "tree")
    expect(loadDocumentLayout("c1", "films")).toBe("tree")
    expect(loadDocumentLayout("c1", "people")).toBe("cards")
    expect(loadDocumentLayout("c2", "films")).toBe("cards")
    saveDocumentLayout("c1", "films", "cards")
    expect(loadDocumentLayout("c1", "films")).toBe("cards")
  })

  it("forgets the oldest past its ceiling, and survives what it cannot read", () => {
    for (let index = 0; index < 205; index += 1) saveDocumentLayout("c", `n${index}`, "tree")
    expect(loadDocumentLayout("c", "n0")).toBe("cards")
    expect(loadDocumentLayout("c", "n204")).toBe("tree")
    for (const key of Object.keys(localStorage)) localStorage.setItem(key, "{not json")
    expect(loadDocumentLayout("c", "n204")).toBe("cards")
  })
})
