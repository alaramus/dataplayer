import type { ShareSnapshotTarget } from "@/client"
import type { ColumnLayoutState } from "@/features/grid/columnLayout"
import type { TabularColumn } from "@/features/grid/tabular"
import type { Filter, GridRow, PageSize, Sort } from "@/features/grid/types"

import { pageSizeOf, storedFromView } from "./sharedView"

/** What a snapshot page draws: the captured columns and rows under the sender's layout. */
export interface SnapshotGrid {
  columns: TabularColumn[]
  rows: GridRow[]
  layout: ColumnLayoutState
  pageSize: PageSize
  filters: Filter[]
  sort: Sort[]
}

/**
 * A captured page as the shared tabular presentation takes it (D552).
 *
 * The columns are exactly the ones stored — the sender's visible ones, in
 * drawn order — and each is read-only here: no sorting or filtering is
 * offered over a copy, because the copy is a page, not a relation.
 */
export function snapshotGrid(resolved: ShareSnapshotTarget): SnapshotGrid {
  const stored = resolved.snapshot
  const layout = storedFromView(resolved.view)
  return {
    columns: stored.columns.map((column) => ({
      id: column.name,
      label: column.name,
      type: column.type,
      sortable: false,
      filter_operators: [],
      editable: false,
    })),
    rows: (stored.rows ?? []).map((values, index) => ({ id: String(index), values })),
    layout: {
      columnOrder: layout.columnOrder,
      columnVisibility: layout.columnVisibility,
      columnSizing: layout.columnSizing,
      pinnedLeft: layout.pinnedLeft,
      pinnedRows: layout.pinnedRows,
    },
    pageSize: pageSizeOf(resolved.view),
    filters: [...(resolved.view.filters ?? [])],
    sort: [...(resolved.view.sort ?? [])],
  }
}
