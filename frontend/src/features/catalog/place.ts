/**
 * Where a catalog stands, as its tab keeps it so a reload opens it there: the
 * level of a list, or the open branches of a tree.
 */
export interface CatalogPlace {
  /** The level a list stands on; absent for the top of the connection. */
  startAt?: string
  /** The branches a tree has open, parents before the branches under them. */
  open?: string[]
}

/**
 * How many open branches a tab keeps. The layout is written on every change
 * of it, so the list is bounded; the branches opened last are the ones kept.
 */
export const MAX_OPEN_BRANCHES = 200

export function listPlace(currentId: string | null): CatalogPlace {
  return currentId === null || currentId === "" ? {} : { startAt: currentId }
}

export function treePlace(open: readonly string[]): CatalogPlace {
  const distinct = [...new Set(open)]
  return distinct.length === 0 ? {} : { open: distinct.slice(-MAX_OPEN_BRANCHES) }
}

export function samePlace(a: CatalogPlace, b: CatalogPlace): boolean {
  return a.startAt === b.startAt && (a.open ?? []).join("\n") === (b.open ?? []).join("\n")
}
