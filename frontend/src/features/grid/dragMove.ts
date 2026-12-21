/**
 * Where a dragged column or row block would land, in the source's own
 * coordinates.
 *
 * Plain arithmetic, kept out of the component so the no-op cases are tested
 * once: a drop that leaves everything where it stood must not reach the
 * server at all, because the file is rewritten whole to move (D555).
 */

/** One drawn column or row, as the pointer sees it: its span on one axis. */
export interface DragSpan {
  id: string
  start: number
  end: number
}

/**
 * The span the pointer is over the first half of, or null past the last one.
 *
 * Ids, not indexes: a drawn window holds only part of the columns and rows,
 * and the caller maps the id back to the place it names.
 */
export function spanBeforeId(spans: readonly DragSpan[], pointer: number): string | null {
  for (const span of spans) {
    if (pointer < (span.start + span.end) / 2) return span.id
  }
  return null
}

/**
 * The zero-based position a dragged column takes among the source's columns
 * when it is dropped before `beforeId` (null: at the end), or null when it
 * would stand exactly where it stands.
 */
export function columnMoveIndex(
  physicalIds: readonly string[],
  draggedId: string,
  beforeId: string | null
): number | null {
  const from = physicalIds.indexOf(draggedId)
  if (from < 0 || beforeId === draggedId) return null
  let to: number
  if (beforeId === null) {
    to = physicalIds.length - 1
  } else {
    const target = physicalIds.indexOf(beforeId)
    if (target < 0) return null
    // Lifting the column out shifts everything after it one place left, so
    // landing immediately before the target from the right is its index,
    // and from the left it is one before that.
    to = from < target ? target - 1 : target
  }
  return to === from ? null : to
}

/** `ids` with one column lifted to `toIndex`: the order the file will state. */
export function applyColumnMove(
  ids: readonly string[],
  draggedId: string,
  toIndex: number
): string[] {
  const moved = [...ids]
  const from = moved.indexOf(draggedId)
  if (from < 0 || toIndex < 0 || toIndex >= moved.length) return moved
  moved.splice(toIndex, 0, ...moved.splice(from, 1))
  return moved
}

/**
 * The rows a drag carries: every ticked row when the row under the pointer
 * is one of them, that row alone otherwise - the set Delete acts on, moved
 * as one block in the order it was read.
 */
export function draggedRowBlock(
  selectedIndexes: readonly number[],
  draggedIndex: number,
  rowCount: number
): number[] {
  const valid = (index: number) => index >= 0 && index < rowCount
  if (!valid(draggedIndex)) return []
  if (!selectedIndexes.includes(draggedIndex)) return [draggedIndex]
  return [...new Set(selectedIndexes.filter(valid))].sort((a, b) => a - b)
}

/**
 * Whether dropping `block` at `insertionIndex` (a place between the page's
 * rows, counted as read) changes the order, and that place itself.
 *
 * Simulated against the page's own indexes rather than guessed from the
 * block's edges: a block that is not contiguous can land differently from
 * either guess, and only the result says whether anything moved.
 */
export function rowMoveInsertion(
  rowCount: number,
  block: readonly number[],
  insertionIndex: number
): number | null {
  if (block.length === 0 || insertionIndex < 0 || insertionIndex > rowCount) return null
  const lifted = new Set(block)
  const rest = Array.from({ length: rowCount }, (_, index) => index).filter(
    (index) => !lifted.has(index)
  )
  // The insertion counts the page as read, lifted rows included: where they
  // stood before it decides where the block lands in what remains. This is
  // the server's arithmetic (D555), restated so a drop that changes nothing
  // is never sent.
  const before = block.filter((index) => index < insertionIndex).length
  const landing = insertionIndex - before
  const moved = [...rest.slice(0, landing), ...[...lifted].sort((a, b) => a - b), ...rest.slice(landing)]
  return moved.every((index, position) => index === position) ? null : insertionIndex
}
