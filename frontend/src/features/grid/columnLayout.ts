import type { StoredGridState } from "./types"

/**
 * A layout orders, hides, sizes and pins columns by identity, never by label,
 * and pins rows by the position id they carry on the page (see types.ts).
 */
type ColumnIdentity = { id: string }

export type ColumnLayoutState = Pick<
  StoredGridState,
  "columnOrder" | "columnVisibility" | "columnSizing" | "pinnedLeft" | "pinnedRows"
>

export interface WidthLimits {
  min: number
  max: number
}

export function autoFitWidth(
  header: string,
  values: readonly (string | null)[],
  measure: (text: string) => number,
  limits: WidthLimits
): number {
  const measured = Math.max(measure(header), ...values.map((value) => measure(value ?? "null")))
  return Math.min(limits.max, Math.max(limits.min, measured))
}

export function defaultColumnLayout(columns: readonly ColumnIdentity[]): ColumnLayoutState {
  return {
    columnOrder: columns.map((column) => column.id),
    columnVisibility: {},
    columnSizing: {},
    pinnedLeft: [],
    pinnedRows: [],
  }
}

export function moveColumn(
  layout: ColumnLayoutState,
  columnName: string,
  delta: -1 | 1
): ColumnLayoutState {
  const index = layout.columnOrder.indexOf(columnName)
  const target = index + delta
  if (index < 0 || target < 0 || target >= layout.columnOrder.length) {
    return { ...layout, columnOrder: [...layout.columnOrder] }
  }

  const columnOrder = [...layout.columnOrder]
  const other = columnOrder[target]
  if (other === undefined) return { ...layout, columnOrder }
  columnOrder[target] = columnName
  columnOrder[index] = other
  return { ...layout, columnOrder }
}
