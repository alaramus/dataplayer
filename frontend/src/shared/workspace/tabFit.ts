import type { PanelLook } from "./context"
import type { PanelId } from "./model"

/**
 * The tabs that give up their names when a strip runs out of room, in the
 * order they give them up: a tab never brought forward since the section began
 * keeping the order, left to right, then the kept order from its oldest. The
 * active tab keeps its name and is not in the list.
 */
export function namesGiveWay(
  shown: readonly PanelId[],
  recent: readonly PanelId[],
  active: PanelId | null
): PanelId[] {
  return [
    ...shown.filter((id) => !recent.includes(id)),
    ...recent.filter((id) => shown.includes(id)),
  ].filter((id) => id !== active)
}

/**
 * The tabs that get their names back once the strip wraps, in the order they
 * get them back: the reverse of the order they gave them up, so the tab that
 * was spared longest is restored first.
 */
export function namesComingBack(
  shown: readonly PanelId[],
  recent: readonly PanelId[],
  active: PanelId | null
): PanelId[] {
  return namesGiveWay(shown, recent, active).reverse()
}

/**
 * The hover text of a tab drawn as its icon alone: the name it no longer shows,
 * and whose it is when the look says so, since two `users` tables from two
 * databases are otherwise the same icon.
 */
export function iconOnlyHover(look: PanelLook): string {
  const whose = look.subtitle ?? (look.iconTooltip === look.title ? undefined : look.iconTooltip)
  return whose === undefined || whose === "" ? look.title : `${look.title} · ${whose}`
}
