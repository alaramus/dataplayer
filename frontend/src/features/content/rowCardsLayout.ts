import { z } from "zod"

import type { NodeRepresentation } from "@/client"
import { serverStorageKey } from "@/shared/servers/context"

/**
 * Whether a node offering both is read as its table or as cards (D543), kept
 * per node: what the reader last switched it to. A node nobody switched opens
 * as its source put first.
 */
export const ROW_LAYOUTS = ["table", "row_cards"] as const
export type RowLayout = (typeof ROW_LAYOUTS)[number]

const KEY = "dataplayer:rows:layout"
// The newest last; past this many the oldest is forgotten and opens as its
// source put first again.
const KEPT = 200
const schema = z.array(z.tuple([z.string(), z.enum(ROW_LAYOUTS)]))

function key(connectorId: string, nodeId: string): string {
  return `${connectorId}\u0000${nodeId}`
}

function loadKept(): [string, RowLayout][] {
  const raw = localStorage.getItem(serverStorageKey(KEY))
  if (raw === null) return []
  try {
    const result = schema.safeParse(JSON.parse(raw))
    return result.success ? result.data : []
  } catch {
    return []
  }
}

export function loadRowLayout(connectorId: string, nodeId: string): RowLayout | null {
  const named = key(connectorId, nodeId)
  return loadKept().find(([one]) => one === named)?.[1] ?? null
}

export function saveRowLayout(connectorId: string, nodeId: string, layout: RowLayout): void {
  const named = key(connectorId, nodeId)
  const kept = loadKept().filter(([one]) => one !== named)
  kept.push([named, layout])
  localStorage.setItem(serverStorageKey(KEY), JSON.stringify(kept.slice(-KEPT)))
}

/**
 * The representations with the kept layout first, when the node offers both
 * and one of the two is what it would open as. Anything else is left as the
 * source ordered it: a node opened as its SQL stays its SQL.
 */
export function withRowLayout(
  connectorId: string,
  nodeId: string,
  representations: NodeRepresentation[]
): NodeRepresentation[] {
  const first = representations[0]?.kind
  if (first !== "table" && first !== "row_cards") return representations
  const kept = loadRowLayout(connectorId, nodeId)
  if (kept === null || kept === first) return representations
  const chosen = representations.find((one) => one.kind === kept)
  if (chosen === undefined) return representations
  return [chosen, ...representations.filter((one) => one !== chosen)]
}
