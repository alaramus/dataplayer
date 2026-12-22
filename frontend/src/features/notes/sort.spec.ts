import { describe, expect, it } from "vitest"

import { sortNotes } from "./sort"
import type { Note } from "./notes"

const notes: Note[] = [
  { id: "a", title: "Zebra", body: "", updatedAt: 1, revision: 1 },
  { id: "b", title: "Alpha", body: "", updatedAt: 3, revision: 1 },
  { id: "c", title: "", body: "Beta\nDetails", updatedAt: 2, revision: 1 },
]

describe("note sorting", () => {
  it("sorts by modification time in either direction", () => {
    expect(sortNotes(notes, "date_desc", "en", "Untitled").map((note) => note.id)).toEqual(["b", "c", "a"])
    expect(sortNotes(notes, "date_asc", "en", "Untitled").map((note) => note.id)).toEqual(["a", "c", "b"])
  })

  it("sorts by the displayed heading in either direction without changing the input", () => {
    expect(sortNotes(notes, "name_asc", "en", "Untitled").map((note) => note.id)).toEqual(["b", "c", "a"])
    expect(sortNotes(notes, "name_desc", "en", "Untitled").map((note) => note.id)).toEqual(["a", "c", "b"])
    expect(notes.map((note) => note.id)).toEqual(["a", "b", "c"])
  })
})
