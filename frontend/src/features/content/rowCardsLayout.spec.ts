import { beforeEach, describe, expect, it } from "vitest"

import type { NodeRepresentation } from "@/client"

import { loadRowLayout, saveRowLayout, withRowLayout } from "./rowCardsLayout"

const cardsFirst: NodeRepresentation[] = [
  { kind: "row_cards", title: "View as cards" },
  { kind: "table", title: "View as table" },
  { kind: "sql", title: "View the statement" },
]

const kinds = (representations: NodeRepresentation[]) => representations.map((one) => one.kind)

beforeEach(() => {
  localStorage.clear()
})

describe("a page read as its table or its cards (D543)", () => {
  it("opens as its source put first until the reader switches", () => {
    expect(loadRowLayout("c", "n")).toBeNull()
    expect(kinds(withRowLayout("c", "n", cardsFirst))).toEqual(["row_cards", "table", "sql"])
  })

  it("opens as the reader last left it, per node", () => {
    saveRowLayout("c", "n", "table")

    expect(kinds(withRowLayout("c", "n", cardsFirst))).toEqual(["table", "row_cards", "sql"])
    expect(kinds(withRowLayout("c", "other", cardsFirst))).toEqual(["row_cards", "table", "sql"])
  })

  it("leaves a node opened as something else as it was asked", () => {
    saveRowLayout("c", "n", "table")
    const sqlFirst = [cardsFirst[2]!, cardsFirst[0]!, cardsFirst[1]!]

    expect(kinds(withRowLayout("c", "n", sqlFirst))).toEqual(["sql", "row_cards", "table"])
  })

  it("leaves a node that offers only one of the two as it is", () => {
    saveRowLayout("c", "n", "row_cards")
    const tableOnly = [cardsFirst[1]!, cardsFirst[2]!]

    expect(kinds(withRowLayout("c", "n", tableOnly))).toEqual(["table", "sql"])
  })

  it("keeps the newest choices and forgets the oldest", () => {
    for (let index = 0; index < 201; index += 1) saveRowLayout("c", `n${index}`, "table")

    expect(loadRowLayout("c", "n0")).toBeNull()
    expect(loadRowLayout("c", "n200")).toBe("table")
  })
})
