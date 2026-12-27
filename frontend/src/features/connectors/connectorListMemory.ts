import { z } from "zod"

import { serverStorageKey } from "@/shared/servers/context"

import type { ConnectorListSettings } from "./connectorListSettings"

/**
 * The list of connections' own settings, kept for the next visit.
 *
 * The browser's, keyed by server, the way the catalog keeps its groupings
 * (groupsMemory.ts): which connections one person is looking at on one
 * machine is not a fact about a connection or about the account, so it
 * does not travel or get saved anywhere else. The strip itself is not
 * kept open — only what was chosen in it.
 */
const VERSION = 1

// Not strict: settings saved by an older version carry places for choices
// that have since moved elsewhere (the animated background is the theme
// store's now), and those must still parse — with the moved choice dropped.
const storedSchema = z.object({
  version: z.literal(VERSION),
  onlyActive: z.boolean(),
  groupByType: z.boolean(),
})

function storageKey(): string {
  return serverStorageKey("dataplayer:connector-list-settings")
}

/** What was chosen last time, or nothing when nobody has said. */
export function rememberedConnectorListSettings(): ConnectorListSettings | undefined {
  let raw: string | null
  try {
    raw = localStorage.getItem(storageKey())
  } catch {
    // Unavailable or blocked storage is the same as never having been told.
    return undefined
  }
  if (raw === null) return undefined
  try {
    const parsed = storedSchema.safeParse(JSON.parse(raw) as unknown)
    return parsed.success
      ? {
          onlyActive: parsed.data.onlyActive,
          groupByType: parsed.data.groupByType,
        }
      : undefined
  } catch {
    return undefined
  }
}

/** Remember a choice, so a reload opens the list as it was left. */
export function rememberConnectorListSettings(settings: ConnectorListSettings): void {
  try {
    localStorage.setItem(
      storageKey(),
      JSON.stringify({
        version: VERSION,
        onlyActive: settings.onlyActive,
        groupByType: settings.groupByType,
      })
    )
  } catch {
    // Keep this session usable when browser storage is full or blocked.
  }
}
