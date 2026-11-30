import type { DocumentItem, DocumentsPage } from "@/client"

/** One value of a JSON tree, as the server sends it (`JsonValue`). */
export type JsonValue = NonNullable<DocumentItem["value"]>

/** How a document is written: MongoDB's relaxed Extended JSON or DynamoDB's own (D519). */
export type Notation = NonNullable<DocumentsPage["notation"]>

/**
 * How a JSON tree is read out, as plain functions (D295).
 *
 * A document arrives in relaxed Extended JSON, where a value JSON has no word
 * for is an object of one `$`-named field: `{"$oid": "65…"}`. Drawn as an
 * object it reads as noise, so it is drawn as the one value it is, with the
 * BSON type it names — the way `mongosh` and Compass show it.
 *
 * In DynamoDB's JSON every value below the item is an object of one type
 * name: `{"S": "a"}`, `{"N": "1"}`, `{"M": {…}}`. A scalar and a set are drawn
 * as the one value they are with the type named; a list and a map open into
 * what they hold. The item itself is a plain object of attributes, so the
 * caller says where typed values begin (`typed`).
 */

const DYNAMODB_TYPES: Record<string, string> = {
  S: "String",
  N: "Number",
  B: "Binary",
  BOOL: "Boolean",
  NULL: "Null",
  SS: "String Set",
  NS: "Number Set",
  BS: "Binary Set",
  L: "List",
  M: "Map",
}

/** A DynamoDB value's type name and what it wraps, or null for anything else. */
export function dynamodbValue(value: JsonValue): { tag: string; inner: JsonValue } | null {
  if (value.kind !== "object" || value.entries.length !== 1) return null
  const [{ name, value: inner }] = value.entries as [{ name: string; value: JsonValue }]
  return DYNAMODB_TYPES[name] === undefined ? null : { tag: name, inner }
}

function dynamodbScalar(tag: string, inner: JsonValue): TreeScalar | null {
  const type = DYNAMODB_TYPES[tag] ?? tag
  if (tag === "L" || tag === "M") {
    const empty = inner.kind === "array" ? inner.items.length === 0 : inner.kind === "object" && inner.entries.length === 0
    return empty ? { type, text: tag === "L" ? "[ ]" : "{ }", tone: "typed" } : null
  }
  if (inner.kind === "array") {
    // A String Set's elements in their quotes; a number's and bytes' as they are.
    const items = inner.items.map((item) => (tag === "SS" ? JSON.stringify(plain(item)) : plain(item)))
    return { type, text: `[${items.join(", ")}]`, tone: "typed" }
  }
  if (tag === "S") return { type, text: JSON.stringify(plain(inner)), tone: "typed" }
  if (tag === "NULL") return { type, text: "null", tone: "typed" }
  return { type, text: plain(inner), tone: "typed" }
}

export type TreeScalar = {
  /** What the value is: a JSON kind, or the BSON type a wrapper names. */
  type: string
  text: string
  /** How it is coloured: as a string, a number, a word, or a typed value. */
  tone: "string" | "number" | "word" | "typed"
}

const WRAPPERS: Record<string, string> = {
  $oid: "ObjectId",
  $date: "Date",
  $numberDecimal: "Decimal128",
  $numberLong: "Int64",
  $numberInt: "Int32",
  $numberDouble: "Double",
  $uuid: "UUID",
  $binary: "Binary",
  $regularExpression: "RegExp",
  $timestamp: "Timestamp",
  $minKey: "MinKey",
  $maxKey: "MaxKey",
  $symbol: "Symbol",
  $code: "Code",
}

function field(value: JsonValue, name: string): JsonValue | undefined {
  return value.kind === "object" ? value.entries.find((entry) => entry.name === name)?.value : undefined
}

function plain(value: JsonValue | undefined): string {
  if (value === undefined) return ""
  if (value.kind === "array") return `[${String(value.items.length)}]`
  if (value.kind === "object") {
    // A date past 9999 is `{"$date": {"$numberLong": "…"}}`: one wrapper in another.
    const inner = typedScalar(value)
    return inner === null ? "{…}" : inner.text
  }
  return value.value ?? "null"
}

/** The value a one-field `$` object stands for, or null for any other value. */
export function typedScalar(value: JsonValue): TreeScalar | null {
  if (value.kind !== "object" || value.entries.length !== 1) return null
  const [{ name, value: inner }] = value.entries as [{ name: string; value: JsonValue }]
  const type = WRAPPERS[name]
  if (type === undefined) return null
  if (name === "$binary") {
    const subtype = plain(field(inner, "subType"))
    return { type: `${type}(${subtype})`, text: plain(field(inner, "base64")), tone: "typed" }
  }
  if (name === "$regularExpression") {
    return { type, text: `/${plain(field(inner, "pattern"))}/${plain(field(inner, "options"))}`, tone: "typed" }
  }
  if (name === "$timestamp") {
    return { type, text: `${plain(field(inner, "t"))}, ${plain(field(inner, "i"))}`, tone: "typed" }
  }
  if (name === "$minKey" || name === "$maxKey") return { type, text: type, tone: "typed" }
  return { type, text: plain(inner), tone: "typed" }
}

/** A scalar of JSON itself, or a typed one; null for an object or an array to open. */
export function scalarOf(value: JsonValue, typed = false): TreeScalar | null {
  if (typed) {
    const found = dynamodbValue(value)
    if (found !== null) return dynamodbScalar(found.tag, found.inner)
  }
  switch (value.kind) {
    case "null":
      return { type: "null", text: "null", tone: "word" }
    case "boolean":
      return { type: "boolean", text: value.value ?? "", tone: "word" }
    case "number":
      return { type: "number", text: value.value ?? "", tone: "number" }
    case "string":
      return { type: "string", text: JSON.stringify(value.value ?? ""), tone: "string" }
    case "array":
      // Nothing to open: drawn as what it is.
      return value.items.length === 0 ? { type: "array", text: "[ ]", tone: "word" } : null
    case "object":
      if (value.entries.length === 0) return { type: "object", text: "{ }", tone: "word" }
      return typedScalar(value)
  }
}

/** The children of an object or an array, named by key or by position. */
export function childrenOf(value: JsonValue, typed = false): { name: string; value: JsonValue }[] {
  const found = typed ? dynamodbValue(value) : null
  if (found !== null) return childrenOf(found.inner)
  if (value.kind === "array") return value.items.map((item, index) => ({ name: String(index), value: item }))
  if (value.kind === "object") return value.entries
  return []
}

/** What a closed object or array says about itself: how much is inside. */
export function closedSummary(value: JsonValue, typed = false): string {
  const found = typed ? dynamodbValue(value) : null
  if (found !== null) return `${DYNAMODB_TYPES[found.tag] ?? found.tag} ${closedSummary(found.inner)}`
  if (value.kind === "array") return `[ ${String(value.items.length)} ]`
  if (value.kind === "object") return `{ ${String(value.entries.length)} }`
  return ""
}

/** The `_id` a document is known by, as one line. */
export function documentId(value: JsonValue | null | undefined): string {
  if (value == null) return ""
  const id = field(value, "_id")
  if (id === undefined) return ""
  const scalar = scalarOf(id)
  return scalar === null ? closedSummary(id) : scalar.text
}

/** A tree written back as JSON text, indented as the server writes a document. */
export function jsonText(value: JsonValue, indent = ""): string {
  const inner = `${indent}  `
  if (value.kind === "array") {
    if (value.items.length === 0) return "[]"
    return `[\n${value.items.map((item) => inner + jsonText(item, inner)).join(",\n")}\n${indent}]`
  }
  if (value.kind === "object") {
    if (value.entries.length === 0) return "{}"
    const lines = value.entries.map(
      (entry) => `${inner}${JSON.stringify(entry.name)}: ${jsonText(entry.value, inner)}`
    )
    return `{\n${lines.join(",\n")}\n${indent}}`
  }
  if (value.kind === "string") return JSON.stringify(value.value ?? "")
  // A number keeps its own digits: parsing it would round a 64-bit one.
  return value.value ?? "null"
}

/**
 * A document's text without its `_id`, for a clone the source names anew.
 *
 * Written from the tree rather than parsed from the text, because the tree
 * keeps every number as the digits the server wrote (D23). A DynamoDB item
 * keeps its key, which the person changes: a new item never replaces one.
 */
export function cloneText(value: JsonValue, notation: Notation = "extended_json"): string {
  if (value.kind !== "object" || notation === "dynamodb_json") return jsonText(value)
  return jsonText({ ...value, entries: value.entries.filter((entry) => entry.name !== "_id") })
}
