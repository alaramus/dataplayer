import type { CellSelectionBounds } from "@tanstack/vue-table"
import type { CSSProperties } from "vue"

import type { FetchColumn } from "@/client"

import type { VisibleGridColumn } from "./selection"
import type { GridRow } from "./types"

/**
 * One column understood by the shared tabular presentation.
 *
 * `id` is identity and may be positional; `label` is only what the user sees.
 * Relations currently use their source column name for both. Query results can
 * therefore admit duplicate or empty labels without giving TanStack duplicate
 * column ids.
 */
export interface TabularColumn {
  id: string
  label: string
  type: FetchColumn["type"]
  sortable: boolean
  filter_operators: FetchColumn["filter_operators"]
  editable?: boolean
}

export interface TabularPasteRequest {
  bounds: CellSelectionBounds
  columns: VisibleGridColumn[]
  /** What a keyboard paste carried; absent, the clipboard is read for it. */
  text?: string
}

export interface TabularVisibleColumn extends VisibleGridColumn {
  column: TabularColumn
  pinned: boolean
  style: CSSProperties
}

/**
 * The columns a grid draws at the moment, by id, and the room standing in for
 * the unpinned ones it does not: those scrolled past on the left and those
 * still to come on the right. Pinned columns are always drawn.
 */
export interface DrawnColumns {
  ids: ReadonlySet<string>
  before: number
  after: number
}

export interface TabularEditRequest {
  row: GridRow
  rowIndex: number
  column: TabularColumn
  value: string | null
}

/**
 * A column dragged to a new place: the source's own position for it, counted
 * among its columns as it states them, never among the ones on screen.
 */
export interface TabularMoveColumnRequest {
  columnId: string
  toIndex: number
}

/**
 * Rows dragged to a new place: the page indexes that travel as one block,
 * and the place in the relation as read (the page's offset counted in)
 * where the block is dropped.
 */
export interface TabularMoveRowsRequest {
  rowIndexes: number[]
  toIndex: number
}

export function tabularColumns(columns: readonly FetchColumn[]): TabularColumn[] {
  return columns.map((column) => ({
    id: column.name,
    label: column.name,
    type: column.type,
    sortable: column.sortable === true,
    filter_operators: column.filter_operators ?? [],
    editable: column.editable,
  }))
}

export function columnOf(
  columns: readonly TabularColumn[],
  id: string
): TabularColumn | undefined {
  return columns.find((column) => column.id === id)
}
