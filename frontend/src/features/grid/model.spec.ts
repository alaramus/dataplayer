import { describe, expect, it } from "vitest"

import type { ColumnType } from "@/client"

import {
  cellEditorSurface,
  dateTimeColumnKind,
  dateTimeKindOnPage,
  formatJsonText,
  inputHint,
  shouldOpenViewer,
} from "./model"

function typeOf(category: ColumnType["category"], sql: string = category, enum_values?: string[]): ColumnType {
  return { sql, category, ...(enum_values === undefined ? {} : { enum_values }) }
}

describe("what a cell of a type takes", () => {
  it("names the kind of value each category accepts", () => {
    expect(inputHint(typeOf("number", "numeric"))).toBe("a number")
    expect(inputHint(typeOf("boolean", "bool"))).toBe("true or false")
    expect(inputHint(typeOf("string", "text"))).toBe("any text")
    expect(inputHint(typeOf("uuid", "uuid"))).toBe("a UUID")
    expect(inputHint(typeOf("json", "jsonb"))).toBe("JSON")
  })

  it("lists the values an enum takes", () => {
    expect(inputHint(typeOf("enum", "project_status", ["active", "paused"]))).toBe(
      "one of: active, paused"
    )
  })

  it("opens a json column in the JSON editor, whatever it holds", () => {
    expect(cellEditorSurface(typeOf("json", "jsonb"), '{"a":1}')).toBe("json")
    expect(cellEditorSurface(typeOf("json", "jsonb"), "123")).toBe("json")
    expect(cellEditorSurface(typeOf("json", "jsonb"), null)).toBe("json")
  })

  it("recognises JSON held in a text column by its text", () => {
    expect(cellEditorSurface(typeOf("string", "text"), ' {"a":1} ')).toBe("json")
    expect(cellEditorSurface(typeOf("string", "text"), '[{"a":1}]')).toBe("json")
    // Text that only looks like the start of JSON is edited as the text it is,
    // and a JSON string scalar is still a string.
    expect(cellEditorSurface(typeOf("string", "text"), "{not json")).toBe("text")
    expect(cellEditorSurface(typeOf("string", "text"), '"just a string"')).toBe("text")
  })

  it("gives a long or multi-line value the multiline editor and a short one a line", () => {
    expect(cellEditorSurface(typeOf("string", "text"), "one\ntwo")).toBe("multiline")
    expect(cellEditorSurface(typeOf("string", "text"), "x".repeat(121))).toBe("multiline")
    expect(cellEditorSurface(typeOf("array", "text[]"), "{a,b}")).toBe("multiline")
    expect(cellEditorSurface(typeOf("string", "text"), "short")).toBe("text")
  })

  it("opens the viewer for a value clipped by its column, whatever its length", () => {
    // A Docker process command: short by the >120 rule, yet wider than the
    // column fitted for it, so the row showed it shortened and a double-click
    // owed it nothing.
    const command = "/app/.venv/bin/python -c from multiprocessing.resource_tracker import main;main(7)"
    expect(shouldOpenViewer(command, typeOf("string", "text"))).toBe(false)
    expect(shouldOpenViewer(command, typeOf("string", "text"), true)).toBe(true)
    // Null and empty are not made viewable by clipping.
    expect(shouldOpenViewer(null, typeOf("string", "text"), true)).toBe(false)
    expect(shouldOpenViewer("", typeOf("string", "text"), true)).toBe(false)
  })

  it("opens the viewer for a short multi-line value and for JSON held as text", () => {
    expect(shouldOpenViewer("one\ntwo", typeOf("string", "text"))).toBe(true)
    expect(shouldOpenViewer('{"a":1}', typeOf("string", "text"))).toBe(true)
    expect(shouldOpenViewer("short", typeOf("string", "text"))).toBe(false)
    expect(shouldOpenViewer("short", typeOf("string", "text"), true)).toBe(true)
  })

  it("keeps boolean a choice", () => {
    expect(cellEditorSurface(typeOf("boolean", "bool"), "true")).toBe("choice")
  })

  it("names the part of a moment a datetime cell holds, as written", () => {
    expect(dateTimeColumnKind(typeOf("datetime", "date"), "2026-01-15")).toBe("date")
    expect(dateTimeColumnKind(typeOf("datetime", "time without time zone"), "03:00:00")).toBe("time")
    expect(
      dateTimeColumnKind(typeOf("datetime", "timestamp without time zone"), "2026-01-15T03:00:00")
    ).toBe("timestamp")
    expect(dateTimeColumnKind(typeOf("datetime", "timestamp with time zone"), "2026-01-15T03:00:00+03:00")).toBe(
      "timestamp"
    )
    // A space separator is a spelling, not a different kind of moment.
    expect(dateTimeColumnKind(typeOf("datetime", "DateTime64(3, 'UTC')"), "2026-01-15 03:00:00")).toBe(
      "timestamp"
    )
    // A BSON date is spelled "date" and holds a moment: the value decides.
    expect(dateTimeColumnKind(typeOf("datetime", "date"), "2026-01-15T03:00:00.123Z")).toBe("timestamp")
  })

  it("lets an empty datetime cell's type choose the picker", () => {
    expect(dateTimeColumnKind(typeOf("datetime", "date"), null)).toBe("date")
    expect(dateTimeColumnKind(typeOf("datetime", "time"), null)).toBe("time")
    expect(dateTimeColumnKind(typeOf("datetime", "timestamptz"), null)).toBe("timestamp")
    expect(dateTimeColumnKind(typeOf("datetime", "DATETIME"), "")).toBe("timestamp")
  })

  it("offers no picker for an interval, another category, or a value in neither shape", () => {
    expect(dateTimeColumnKind(typeOf("datetime", "interval"), "11 months")).toBeNull()
    expect(dateTimeColumnKind(typeOf("datetime", "interval"), null)).toBeNull()
    expect(dateTimeColumnKind(typeOf("string", "text"), "2026-01-15")).toBeNull()
    expect(dateTimeColumnKind(typeOf("datetime", "timestamp with time zone"), "infinity")).toBeNull()
  })

  it("reads a text column's kind from one shape held by every value on the page", () => {
    expect(dateTimeKindOnPage(["2026-01-15", null, "", "2026-02-20"])).toBe("date")
    expect(dateTimeKindOnPage(["03:00:00", "04:30:15+03:00"])).toBe("time")
    // Separator, seconds and zone are spellings of the one kind.
    expect(dateTimeKindOnPage(["2026-01-15T03:00:00Z", "2026-01-16 04:00+03:00"])).toBe("timestamp")
    expect(dateTimeKindOnPage(["2026-01-15"])).toBe("date")
  })

  it("gives a page no kind for mixed shapes, a stranger, or nothing to judge", () => {
    expect(dateTimeKindOnPage(["2026-01-15", "2026-01-15T03:00:00"])).toBeNull()
    expect(dateTimeKindOnPage(["2026-01-15", "not a date"])).toBeNull()
    // A human date order is not a shape a picker can write back.
    expect(dateTimeKindOnPage(["01.02.2026"])).toBeNull()
    expect(dateTimeKindOnPage([null, "", null])).toBeNull()
    expect(dateTimeKindOnPage([])).toBeNull()
  })

  it("lays a one-line JSON value out over lines", () => {
    expect(formatJsonText('{"a":1,"b":{"c":[1,2]},"d":[],"e":{}}')).toBe(
      '{\n  "a": 1,\n  "b": {\n    "c": [\n      1,\n      2\n    ]\n  },\n  "d": [],\n  "e": {}\n}'
    )
    expect(formatJsonText('{\n  "a": 1\n}')).toBe('{\n  "a": 1\n}')
    expect(formatJsonText("123")).toBe("123")
  })

  it("keeps a number's digits and a string's spelling exactly", () => {
    // A parse-and-stringify round trip would round the big integer and drop
    // the repeated key; copying the tokens does neither.
    expect(formatJsonText('{"id":123456789012345678901234567890,"id":1.50e+10}')).toBe(
      '{\n  "id": 123456789012345678901234567890,\n  "id": 1.50e+10\n}'
    )
    expect(formatJsonText('{"s":"} not a bracket, \\"quoted\\""}')).toBe(
      '{\n  "s": "} not a bracket, \\"quoted\\""\n}'
    )
  })

  it("leaves text that is not JSON as it stands", () => {
    expect(formatJsonText("{not json")).toBe("{not json")
    expect(formatJsonText("plain text")).toBe("plain text")
  })

  it("covers every category", () => {
    const categories: ColumnType["category"][] = [
      "number",
      "boolean",
      "datetime",
      "enum",
      "json",
      "array",
      "uuid",
      "binary",
      "network",
      "string",
      "geometric",
      "range",
      "composite",
      "other",
    ]
    for (const category of categories) {
      expect(inputHint(typeOf(category)).length).toBeGreaterThan(0)
    }
  })
})
