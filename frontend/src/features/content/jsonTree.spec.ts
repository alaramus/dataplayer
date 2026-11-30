import { describe, expect, it } from "vitest"

import { childrenOf, cloneText, closedSummary, documentId, jsonText, scalarOf, typedScalar } from "./jsonTree"
import type { JsonValue } from "./jsonTree"

const text = (value: string): JsonValue => ({ kind: "string", value })
const number = (value: string): JsonValue => ({ kind: "number", value })
const object = (entries: Record<string, JsonValue>): JsonValue => ({
  kind: "object",
  entries: Object.entries(entries).map(([name, value]) => ({ name, value })),
})

describe("a value of a JSON tree", () => {
  it("draws a one-field $ object as the BSON value it stands for", () => {
    expect(typedScalar(object({ $oid: text("65aa") }))).toEqual({ type: "ObjectId", text: "65aa", tone: "typed" })
    expect(typedScalar(object({ $date: text("2026-01-02T00:00:00Z") }))?.type).toBe("Date")
    expect(typedScalar(object({ $date: object({ $numberLong: text("253402300800000") }) }))?.text).toBe(
      "253402300800000"
    )
    expect(typedScalar(object({ $numberDecimal: text("1.10") }))?.text).toBe("1.10")
    expect(typedScalar(object({ $binary: object({ base64: text("eA=="), subType: text("05") }) }))).toEqual({
      type: "Binary(05)",
      text: "eA==",
      tone: "typed",
    })
    expect(typedScalar(object({ $regularExpression: object({ pattern: text("^a"), options: text("i") }) }))?.text)
      .toBe("/^a/i")
  })

  it("leaves an ordinary object to be opened", () => {
    expect(typedScalar(object({ city: text("Riga") }))).toBeNull()
    expect(typedScalar(object({ $oid: text("1"), other: text("2") }))).toBeNull()
    expect(scalarOf(object({ city: text("Riga") }))).toBeNull()
  })

  it("reads JSON's own scalars, a string in its quotes", () => {
    expect(scalarOf(text("Ann"))?.text).toBe('"Ann"')
    expect(scalarOf(number("9007199254740993"))?.text).toBe("9007199254740993")
    expect(scalarOf({ kind: "null", value: null })?.tone).toBe("word")
  })

  it("draws an empty object or array as itself, with nothing to open", () => {
    expect(scalarOf(object({}))?.text).toBe("{ }")
    expect(scalarOf({ kind: "array", items: [] })?.text).toBe("[ ]")
  })

  it("names an array's children by position and says how much is closed inside", () => {
    const array: JsonValue = { kind: "array", items: [text("a"), text("b")] }

    expect(childrenOf(array).map((child) => child.name)).toEqual(["0", "1"])
    expect(closedSummary(array)).toBe("[ 2 ]")
    expect(closedSummary(object({ a: text("x") }))).toBe("{ 1 }")
  })

  it("names a document by its _id", () => {
    expect(documentId(object({ _id: object({ $oid: text("65aa") }), name: text("Ann") }))).toBe("65aa")
    expect(documentId(object({ _id: number("7") }))).toBe("7")
    expect(documentId(object({ name: text("no id") }))).toBe("")
  })
})

describe("a document written back as text", () => {
  const document = object({
    _id: object({ $oid: text("65aa") }),
    name: text('Ann "A"'),
    big: number("9007199254740993"),
    tags: { kind: "array", items: [text("a"), { kind: "boolean", value: "true" }, { kind: "null", value: null }] },
    empty: object({}),
  })

  it("keeps every number as the server wrote its digits", () => {
    expect(jsonText(document)).toBe(
      [
        "{",
        '  "_id": {',
        '    "$oid": "65aa"',
        "  },",
        '  "name": "Ann \\"A\\"",',
        '  "big": 9007199254740993,',
        '  "tags": [',
        '    "a",',
        "    true,",
        "    null",
        "  ],",
        '  "empty": {}',
        "}",
      ].join("\n")
    )
  })

  it("leaves the _id out of a clone", () => {
    const clone = cloneText(document)
    expect(clone).not.toContain("_id")
    expect(clone).toContain('"big": 9007199254740993')
    expect(clone.startsWith('{\n  "name"')).toBe(true)
  })
})

describe("an item in DynamoDB's JSON (D519)", () => {
  const array = (items: JsonValue[]): JsonValue => ({ kind: "array", items })
  const boolean = (value: string): JsonValue => ({ kind: "boolean", value })

  it("draws a scalar and a set as the value with its type named", () => {
    expect(scalarOf(object({ S: text("ada") }), true)).toEqual({ type: "String", text: '"ada"', tone: "typed" })
    expect(scalarOf(object({ N: text("1.50") }), true)).toEqual({ type: "Number", text: "1.50", tone: "typed" })
    expect(scalarOf(object({ BOOL: boolean("true") }), true)?.text).toBe("true")
    expect(scalarOf(object({ NULL: boolean("true") }), true)?.text).toBe("null")
    expect(scalarOf(object({ SS: array([text("a"), text("b")]) }), true)).toEqual({
      type: "String Set",
      text: '["a", "b"]',
      tone: "typed",
    })
    expect(scalarOf(object({ NS: array([text("1"), text("2")]) }), true)?.text).toBe("[1, 2]")
  })

  it("opens a list and a map into what they hold, and names them closed", () => {
    const map = object({ M: object({ sku: object({ S: text("x") }) }) })
    expect(scalarOf(map, true)).toBeNull()
    expect(childrenOf(map, true).map((child) => child.name)).toEqual(["sku"])
    expect(closedSummary(map, true)).toBe("Map { 1 }")
    const list = object({ L: array([object({ N: text("1") })]) })
    expect(childrenOf(list, true).map((child) => child.name)).toEqual(["0"])
    expect(closedSummary(list, true)).toBe("List [ 1 ]")
    expect(scalarOf(object({ L: array([]) }), true)?.text).toBe("[ ]")
  })

  it("reads an object of one type name as plain JSON where values are not typed", () => {
    expect(scalarOf(object({ S: text("ada") }))).toBeNull()
  })

  it("keeps the key in a clone, which the person changes", () => {
    const item = object({ id: object({ S: text("a") }), n: object({ N: text("1") }) })
    expect(cloneText(item, "dynamodb_json")).toBe('{\n  "id": {\n    "S": "a"\n  },\n  "n": {\n    "N": "1"\n  }\n}')
  })
})
