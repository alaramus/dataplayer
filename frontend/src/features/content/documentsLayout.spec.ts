import { beforeEach, describe, expect, it } from "vitest"

import { loadDocumentLayout, saveDocumentLayout } from "./documentsLayout"

describe("trees or cards, kept per collection (D525)", () => {
  beforeEach(() => localStorage.clear())

  it("reads as a tree until a collection is set to cards", () => {
    expect(loadDocumentLayout("c1", "films")).toBe("tree")
    saveDocumentLayout("c1", "films", "cards")
    expect(loadDocumentLayout("c1", "films")).toBe("cards")
    expect(loadDocumentLayout("c1", "people")).toBe("tree")
    expect(loadDocumentLayout("c2", "films")).toBe("tree")
    saveDocumentLayout("c1", "films", "tree")
    expect(loadDocumentLayout("c1", "films")).toBe("tree")
  })

  it("forgets the oldest past its ceiling, and survives what it cannot read", () => {
    for (let index = 0; index < 205; index += 1) saveDocumentLayout("c", `n${index}`, "cards")
    expect(loadDocumentLayout("c", "n0")).toBe("tree")
    expect(loadDocumentLayout("c", "n204")).toBe("cards")
    for (const key of Object.keys(localStorage)) localStorage.setItem(key, "{not json")
    expect(loadDocumentLayout("c", "n204")).toBe("tree")
  })
})
