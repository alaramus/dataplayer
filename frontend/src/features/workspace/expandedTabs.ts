import { serverStorageKey } from "@/shared/servers/context"
import type { Space } from "@/stores/space"

/**
 * Whether the Data workspace's tab strips show every name, remembered per
 * browser and per server like the space it stands beside (`stores/space`).
 */
const KEY = "dataplayer-tab-names-expanded"

export function storedExpandedTabs(): boolean {
  try {
    return localStorage.getItem(serverStorageKey(KEY)) === "expanded"
  } catch {
    return false
  }
}

/**
 * Why the expand-all-tabs button cannot be pressed now, or nothing.
 *
 * The button stands in the header every space shows, so elsewhere it is
 * greyed with this rather than hidden — the shape the tab-group buttons
 * take (`groupsUnavailableIn`). In Data it is off while no strip draws an
 * icon-only tab and the names are not already expanded: there is nothing
 * to expand. While expanded it stays on, to hand the names back.
 */
export type ExpandTabsBlock = "data" | "none"

export function expandTabsBlock(
  space: Space,
  expanded: boolean,
  iconOnlyStrips: number,
): ExpandTabsBlock | null {
  if (space !== "data") return "data"
  return !expanded && iconOnlyStrips === 0 ? "none" : null
}

export function rememberExpandedTabs(expanded: boolean): void {
  try {
    localStorage.setItem(serverStorageKey(KEY), expanded ? "expanded" : "collapsed")
  } catch {
    // A browser that refuses storage still toggles; it just forgets.
  }
}
