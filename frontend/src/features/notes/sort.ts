import { noteHeading } from "./notes"
import type { Note } from "./notes"

export type NoteSort = "date_desc" | "date_asc" | "name_asc" | "name_desc"

export function sortNotes(
  notes: readonly Note[],
  order: NoteSort,
  locale: string,
  untitled: string
): Note[] {
  const collator = new Intl.Collator(locale, { sensitivity: "base", numeric: true })
  const heading = (note: Note) => noteHeading(note) || untitled
  return [...notes].sort((a, b) => {
    const name = collator.compare(heading(a), heading(b))
    const date = a.updatedAt - b.updatedAt
    const result = order === "name_asc" || order === "name_desc"
      ? (order === "name_asc" ? name : -name) || -date
      : (order === "date_asc" ? date : -date) || name
    return result || a.id.localeCompare(b.id)
  })
}
