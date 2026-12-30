import type { Hit } from "@/client"

import { groupsOf } from "./answer"
import type { AnswerState, CellState } from "./answer"
import { RETRY, saidOf } from "./outcomes"
import type { Said } from "./outcomes"

/**
 * What the results window draws of an answer (D205). Pure, so what is on
 * screen at each line of a stream is tested without one.
 */
export interface SaidCell {
  cell: CellState
  said: Said
}

export interface TabGroup {
  key: string
  title: string
  connectorId: string | null
  hits: Hit[]
  /** Some cell of it is still being asked. */
  pending: boolean
  /** What its cells say about themselves: what was not searched, and why. */
  said: SaidCell[]
}

function saidOfCells(cells: readonly CellState[]): SaidCell[] {
  return cells.flatMap((cell) => {
    if (cell.outcome === null) return []
    const said = saidOf(cell.outcome, cell.planned)
    return said === null ? [] : [{ cell, said }]
  })
}

/**
 * How fresh an outcome is, for choosing the one line a connection speaks
 * with: what this answer itself saw (failed, then late) outranks what an
 * earlier probe or backoff recorded (unreachable).
 */
function priorityOf(one: SaidCell): number {
  const outcome = one.cell.outcome
  if (outcome === null) return -1
  switch (outcome.status) {
    case "failed":
      return 5
    case "late":
      return 4
    case "skipped":
      return outcome.reason === "unreachable" ? 3 : 1
    case "stopped":
      return 2
    case "complete":
      return 0
  }
}

/**
 * What a connection's cells say, as one line: a person reads a connection,
 * not its cells, and "didn't answer in time" beside "unreachable since…"
 * with two differently labelled buttons is the same fact twice. The line
 * kept is the freshest outcome (priorityOf); its button is always "Try
 * again", because retry and search-anyway ask the same place the same way
 * (only + insist). A locked key keeps its own line: its button opens the
 * key, it does not re-ask.
 */
function collapseSaid(said: SaidCell[], connectorId: string | null): SaidCell[] {
  if (connectorId === null) return said
  const locked = said.find((one) => one.said.gesture?.kind === "unlock") ?? null
  let main: SaidCell | null = null
  for (const one of said) {
    if (one.said.gesture?.kind === "unlock") continue
    if (main === null || priorityOf(one) > priorityOf(main)) main = one
  }
  const shown = main === null ? [] : [main]
  if (locked !== null) shown.push(locked)
  if (main !== null && (main.said.gesture?.kind === "retry" || main.said.gesture?.kind === "anyway")) {
    shown[0] = { cell: main.cell, said: { sentence: main.said.sentence, gesture: RETRY } }
  }
  return shown
}

/**
 * The groups the tab draws, in the plan's fixed order (D202).
 *
 * A group is drawn while it is being asked, when it found something, or
 * when it has something to say — a group that looked everywhere and found
 * nothing is not drawn.
 */
export function tabGroups(state: AnswerState): TabGroup[] {
  return groupsOf(state)
    .map((group) => ({
      key: group.key,
      title: group.title,
      connectorId: group.connectorId,
      hits: group.hits,
      pending: group.pending,
      said: collapseSaid(saidOfCells(group.cells), group.connectorId),
    }))
    .filter((group) => group.hits.length > 0 || group.pending || group.said.length > 0)
}
