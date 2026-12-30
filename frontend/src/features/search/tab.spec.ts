import { describe, expect, it } from "vitest"

import { EMPTY_ANSWER, reduceAnswer } from "./answer"
import type { AnswerState } from "./answer"
import type { SearchLine } from "./stream"
import { tabGroups } from "./tab"
import { CONNECTIONS, GUIDE, hit, IN_PG, outcome, plannedCell, TYPES } from "./testing"

const PG_ROW = hit("connection:c1", {
  target: { kind: "connection", connector_id: "c1" },
  title: "local pg",
  facts: { kind: "postgres", changed_at: null, owner: null, switched_off: false },
  open: "catalog",
})

const PLAN: SearchLine = {
  type: "plan",
  mode: "search",
  cells: [
    plannedCell("connections/names", CONNECTIONS),
    plannedCell("connection:c1/names", IN_PG, { cost: "cheap" }),
    plannedCell("objects:guide/names", GUIDE),
    plannedCell("objects:source_types/names", TYPES),
  ],
}

function play(lines: SearchLine[]): AnswerState {
  return lines.reduce(reduceAnswer, EMPTY_ANSWER)
}

describe("the results window's groups", () => {
  it("keeps a place still being asked in its place, and drops one that looked and found nothing", () => {
    const state = play([
      PLAN,
      { type: "cell", key: "connections/names", outcome: outcome(), hits: [PG_ROW] },
      { type: "cell", key: "objects:guide/names", outcome: outcome(), hits: [hit("Guide A")] },
      { type: "cell", key: "objects:source_types/names", outcome: outcome(), hits: [] },
    ])
    const groups = tabGroups(state)
    expect(groups.map((group) => group.title)).toEqual(["Connections", "local pg", "Guide"])
    expect(groups[1]?.pending).toBe(true)
  })

  it("draws a group that found nothing when it has something to say about itself", () => {
    const state = play([
      PLAN,
      { type: "cell", key: "connection:c1/names", outcome: outcome({ status: "late", deadline_seconds: 2 }), hits: [] },
    ])
    const late = tabGroups(state).find((group) => group.key === "connection:c1")
    expect(late?.hits).toEqual([])
    expect(late?.said.map((one) => one.said.sentence)).toEqual(["Didn't answer in 2 s"])
  })

  it("speaks with one voice for a connection: the freshest outcome, one Try again", () => {
    const names = plannedCell("connection:c1/names", IN_PG)
    const columns = plannedCell("connection:c1/columns", IN_PG, {
      cell: { place: names.cell.place, field: "columns" },
    })
    const state = play([
      { type: "plan", mode: "search", cells: [names, columns] },
      { type: "cell", key: names.key, outcome: outcome({ status: "late", deadline_seconds: 2 }), hits: [] },
      {
        type: "cell",
        key: columns.key,
        outcome: outcome({ status: "skipped", reason: "unreachable", since: "2026-10-03T10:00:00Z" }),
        hits: [],
      },
    ])
    const groups = tabGroups(state)
    expect(groups).toHaveLength(1)
    expect(groups[0]?.said.map((one) => one.said.sentence)).toEqual(["Didn't answer in 2 s"])
    expect(groups[0]?.said[0]?.said.gesture).toEqual({ kind: "retry", label: "Try again" })

    const down = play([
      { type: "plan", mode: "search", cells: [names, columns] },
      {
        type: "cell",
        key: names.key,
        outcome: outcome({ status: "skipped", reason: "unreachable", since: "2026-10-03T10:00:00Z" }),
        hits: [],
      },
      {
        type: "cell",
        key: columns.key,
        outcome: outcome({ status: "skipped", reason: "unreachable", since: "2026-10-03T10:00:00Z" }),
        hits: [],
      },
    ])
    const downGroups = tabGroups(down)
    expect(downGroups).toHaveLength(1)
    expect(downGroups[0]?.said).toHaveLength(1)
    expect(downGroups[0]?.said[0]?.said.sentence).toMatch(/^Can't be reached since /)
    expect(downGroups[0]?.said[0]?.said.gesture).toEqual({ kind: "retry", label: "Try again" })
  })
})
