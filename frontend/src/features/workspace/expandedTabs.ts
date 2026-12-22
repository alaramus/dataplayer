import { serverStorageKey } from "@/shared/servers/context"

/**
 * Whether the workspace's tab strips show every name, remembered per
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

export function rememberExpandedTabs(expanded: boolean): void {
  try {
    localStorage.setItem(serverStorageKey(KEY), expanded ? "expanded" : "collapsed")
  } catch {
    // A browser that refuses storage still toggles; it just forgets.
  }
}
