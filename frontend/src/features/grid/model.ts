import type { ColumnType, FetchResult } from "@/client"
import { t } from "@/shared/i18n"

import type { GridRow } from "./types"

export function toGridRows(result: FetchResult, offset: number): GridRow[] {
  return result.rows.map((values, index) => ({
    id: String(offset + index),
    values,
  }))
}

export interface CellPresentation {
  text: string
  align: "left" | "right" | "center"
  tone: "default" | "null"
  monospace?: boolean
}

export function cellPresentation(
  value: string | null,
  type: ColumnType
): CellPresentation {
  if (value === null) return { text: "null", align: "left", tone: "default" }

  switch (type.category) {
    case "number":
      return { text: value, align: "right", tone: "default" }
    case "boolean":
      return { text: value, align: "center", tone: "default" }
    case "binary":
    case "uuid":
      return { text: value, align: "left", tone: "default", monospace: true }
    case "string":
    case "datetime":
    case "json":
    case "network":
    case "geometric":
    case "range":
    case "enum":
    case "composite":
    case "array":
    case "other":
      return { text: value, align: "left", tone: "default" }
    default:
      return assertNever(type.category)
  }
}

/**
 * What a cell of this type takes, in the words of the person editing it.
 *
 * Shown beside the column's own type name in the cell editor, so the question
 * "what may I type here" is answered where it is asked rather than in the
 * dialog's title.
 */
export function inputHint(type: ColumnType): string {
  switch (type.category) {
    case "number":
      return t("grid.input_hint.number")
    case "boolean":
      return t("grid.input_hint.boolean")
    case "datetime":
      return t("grid.input_hint.datetime")
    case "enum":
      return t("grid.input_hint.enum", { values: (type.enum_values ?? []).join(", ") })
    case "json":
      return "JSON"
    case "array":
      return t("grid.input_hint.array")
    case "uuid":
      return t("grid.input_hint.uuid")
    case "binary":
      return t("grid.input_hint.binary")
    case "network":
      return t("grid.input_hint.network")
    case "string":
      return t("grid.input_hint.string")
    case "geometric":
    case "range":
    case "composite":
    case "other":
      return t("grid.input_hint.other")
    default:
      return assertNever(type.category)
  }
}

/**
 * Which surface edits a cell: a choice, the JSON code editor, the plain code
 * editor, or one line.
 *
 * JSON is recognised by the value as well as by the column's type: a text
 * column can hold a JSON document (a MongoDB document read as text, say), and
 * forcing that through a one-line field is how a document got edited blind.
 * Only an object or an array counts from the text — a scalar parses as JSON
 * too, and a number does not need a code editor.
 */
export type CellEditorSurface = "choice" | "json" | "multiline" | "text"

export function cellEditorSurface(
  type: ColumnType,
  value: string | null
): CellEditorSurface {
  if (type.category === "boolean") return "choice"
  if (type.category === "json" || isJsonText(value)) return "json"
  if (value !== null && (value.includes("\n") || shouldOpenViewer(value, type))) {
    return "multiline"
  }
  return "text"
}

export type DateTimeColumnKind = "date" | "time" | "timestamp"

/**
 * Which part of a moment this cell holds, for the picker's button beside
 * its field; none for anything a calendar cannot write back as written.
 *
 * The value as opened decides first — a BSON `date` is a moment, a plain
 * `date` is a day, and both arrive spelled `date` — and its type decides
 * an empty cell. An interval, datetime by category in some sources, has
 * no instant to pick; neither does a value in neither shape (`infinity`).
 */
function dateTimeShape(value: string): DateTimeColumnKind | null {
  if (/^\d{4}-\d{2}-\d{2}$/.test(value)) return "date"
  if (/^\d{2}:\d{2}/.test(value)) return "time"
  if (/^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}/.test(value)) return "timestamp"
  return null
}

export function dateTimeColumnKind(
  type: ColumnType,
  value: string | null
): DateTimeColumnKind | null {
  if (type.category !== "datetime") return null
  const sql = type.sql.trim().toLowerCase()
  if (sql.includes("interval")) return null
  if (value !== null && value !== "") return dateTimeShape(value)
  if (sql === "date" || sql === "date32") return "date"
  if (sql.includes("timestamp") || sql.startsWith("datetime")) return "timestamp"
  if (sql.startsWith("time")) return "time"
  return null
}

/**
 * The kind a text column's values are shaped as on this page: every
 * non-empty value one shape, as numeric-on-this-page judges a chart
 * measure (D35). A presentation fact for the editor's picker only — the
 * column's category is not rewritten, so the source's declared type
 * keeps governing filters and sorting, and another page may honestly
 * judge its values differently. Mixed shapes (a date beside a moment)
 * have no one picker to write both back in, so they get none.
 */
export function dateTimeKindOnPage(
  values: readonly (string | null)[]
): DateTimeColumnKind | null {
  let kind: DateTimeColumnKind | null = null
  for (const value of values) {
    if (value === null || value === "") continue
    const shape = dateTimeShape(value)
    if (shape === null) return null
    if (kind === null) kind = shape
    else if (kind !== shape) return null
  }
  return kind
}

/**
 * A JSON text laid out over lines, for opening in the editor.
 *
 * The tokens are copied, never parsed into values: a JavaScript number would
 * round a big integer on the way through (D23), a repeated key would be lost,
 * and a string's escapes are the source's own. Whitespace outside strings is
 * the only thing rebuilt. Text that does not parse is returned as it stands.
 */
export function formatJsonText(value: string): string {
  try {
    JSON.parse(value)
  } catch {
    return value
  }
  const out: string[] = []
  let depth = 0
  let index = 0
  const indent = () => "  ".repeat(depth)
  while (index < value.length) {
    const char = value[index]!
    if (char === '"') {
      const start = index
      index += 1
      while (index < value.length) {
        const inside = value[index]!
        index += 1
        if (inside === "\\") index += 1
        else if (inside === '"') break
      }
      out.push(value.slice(start, index))
      continue
    }
    if (char === "{" || char === "[") {
      const closing = char === "{" ? "}" : "]"
      let next = index + 1
      while (next < value.length && " \t\r\n".includes(value[next]!)) next += 1
      if (value[next] === closing) {
        out.push(char + closing)
        index = next + 1
        continue
      }
      depth += 1
      out.push(char + "\n" + indent())
      index += 1
      continue
    }
    if (char === "}" || char === "]") {
      depth = Math.max(0, depth - 1)
      out.push("\n" + indent() + char)
      index += 1
      continue
    }
    if (char === ",") {
      out.push(",\n" + indent())
      index += 1
      continue
    }
    if (char === ":") {
      out.push(": ")
      index += 1
      continue
    }
    if (char !== " " && char !== "\t" && char !== "\r" && char !== "\n") out.push(char)
    index += 1
  }
  return out.join("")
}

function isJsonText(value: string | null): boolean {
  if (value === null) return false
  const trimmed = value.trim()
  if (!trimmed.startsWith("{") && !trimmed.startsWith("[")) return false
  try {
    return typeof JSON.parse(trimmed) === "object"
  } catch {
    return false
  }
}

/**
 * Whether double-clicking owes this cell the read-only viewer.
 *
 * `clipped` is the caller measuring the value against the width its column
 * actually has: a value shortened by a narrow column is shortened whatever
 * its length, and length alone (the >120 below) opened the viewer for a long
 * value in a wide column while refusing a short one in a narrow one — Docker's
 * process `CMD` at eighty-odd characters against a fitted column, say.
 */
export function shouldOpenViewer(
  value: string | null,
  type: ColumnType,
  clipped = false
): boolean {
  if (value === null) return false
  if (clipped && value !== "") return true
  switch (type.category) {
    case "binary":
    case "json":
    case "array":
      return true
    case "number":
    case "boolean":
    case "datetime":
    case "uuid":
    case "network":
    case "geometric":
    case "range":
    case "enum":
    case "composite":
    case "other":
    case "string":
      // A multi-line value and JSON held as text are shortened by a one-line
      // row at any length, exactly as a long one is.
      return value.includes("\n") || isJsonText(value) || value.length > 120
    default:
      return assertNever(type.category)
  }
}

function assertNever(value: never): never {
  throw new Error(`Unsupported column category: ${String(value)}`)
}
