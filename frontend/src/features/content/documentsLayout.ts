import { z } from "zod"

import { serverStorageKey } from "@/shared/servers/context"

/**
 * Whether a collection's documents are read as cards or as trees (D525),
 * kept per collection: one collection reads well as cards and the next does
 * not, which a single choice for all would force on both. Cards unless the
 * collection was set to trees.
 */
export const DOCUMENT_LAYOUTS = ["tree", "cards"] as const
export type DocumentLayout = (typeof DOCUMENT_LAYOUTS)[number]

const KEY = "dataplayer:documents:trees"
// Only the collections set to trees are kept, the newest last; past this many
// the oldest is forgotten and reads as cards again.
const KEPT = 200
const schema = z.array(z.string())

function key(connectorId: string, nodeId: string): string {
  return `${connectorId}\u0000${nodeId}`
}

function loadKept(): string[] {
  const raw = localStorage.getItem(serverStorageKey(KEY))
  if (raw === null) return []
  try {
    const result = schema.safeParse(JSON.parse(raw))
    return result.success ? result.data : []
  } catch {
    return []
  }
}

export function loadDocumentLayout(connectorId: string, nodeId: string): DocumentLayout {
  return loadKept().includes(key(connectorId, nodeId)) ? "tree" : "cards"
}

export function saveDocumentLayout(connectorId: string, nodeId: string, layout: DocumentLayout): void {
  const named = key(connectorId, nodeId)
  const kept = loadKept().filter((one) => one !== named)
  if (layout === "tree") kept.push(named)
  localStorage.setItem(serverStorageKey(KEY), JSON.stringify(kept.slice(-KEPT)))
}
