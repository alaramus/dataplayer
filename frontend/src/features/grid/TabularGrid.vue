<script setup lang="ts">
import { appIcons } from "@/shared/ui"
import {
  cellSelectionFeature,
  columnOrderingFeature,
  columnPinningFeature,
  columnResizingFeature,
  columnSizingFeature,
  columnVisibilityFeature,
  functionalUpdate,
  tableFeatures,
  useTable,
} from "@tanstack/vue-table"
import type {
  Cell,
  CellSelectionDirection,
  Column,
  ColumnDef,
  ColumnPinningState,
  Updater,
} from "@tanstack/vue-table"
import { computed, nextTick, onBeforeUnmount, reactive, ref, useTemplateRef, watch } from "vue"
import type { CSSProperties } from "vue"

import type { ColumnType, Sort } from "@/client"
import { copyText } from "@/shared/clipboard"
import { t } from "@/shared/i18n"
import { onMac } from "@/shared/keys/shortcuts"
import {
  AppBanner,
  AppButton,
  AppEmptyState,
  AppIconButton,
  AppSelect,
  AppTooltip,
  useToast,
} from "@/shared/ui"

import CellValueDialog from "./CellValueDialog.vue"
import { toTsv } from "./clipboard"
import { autoFitWidth } from "./columnLayout"
import type { ColumnLayoutState } from "./columnLayout"
import {
  columnMoveIndex,
  draggedRowBlock,
  rowMoveInsertion,
  spanBeforeId,
} from "./dragMove"
import type { DragSpan } from "./dragMove"
import GridHeader from "./GridHeader.vue"
import { cellPresentation, dateTimeKindOnPage, shouldOpenViewer, type DateTimeColumnKind } from "./model"
import RenderScope from "./RenderScope.vue"
import { selectedWholeRowIndexes, selectionMatrix } from "./selection"
import type { VisibleGridColumn } from "./selection"
import { toggleMultiSort, toggleSingleSort } from "./sortModel"
import type {
  DrawnColumns,
  TabularColumn,
  TabularEditRequest,
  TabularMoveColumnRequest,
  TabularMoveRowsRequest,
  TabularPasteRequest,
  TabularVisibleColumn,
} from "./tabular"
import type { CellPresentation } from "./model"
import { PAGE_SIZES } from "./types"
import type { Filter, GridRow, PageSize } from "./types"
import { columnWindow, revealOffset, rowWindow } from "./virtualWindow"
import type { VirtualWindow } from "./virtualWindow"

const props = withDefaults(
  defineProps<{
    columns: TabularColumn[]
    rows: GridRow[]
    page: number
    pageSize: PageSize
    filters: Filter[]
    sort: Sort[]
    layout: ColumnLayoutState
    hasMore?: boolean
    loading?: boolean
    refreshing?: boolean
    error?: string
    emptyText?: string
    updateReason?: string
    editableRowIds?: string[]
    showReset?: boolean
    /**
     * Whether a row or a column can be dragged to a new place (D555), from
     * the controller's answer for this page. Absent is no: a captured
     * result moves nothing.
     */
    moveRows?: boolean
    moveColumns?: boolean
    /**
     * Whether a row can be pinned under the heading, from the controller's
     * answer for this page. Absent is no, and no pin button is drawn at
     * all: a page the source re-reads as it changes (live_refresh) takes
     * no pins, and neither does one whose source withdrew pinning
     * (pin_rows_supported), because a row here is named by its position
     * and the next answer puts another row there — a button for a pin the
     * next re-read clears only takes room among the row's commands.
     */
    pinRows?: boolean
  }>(),
  {
    hasMore: false,
    loading: false,
    refreshing: false,
    error: "",
    emptyText: () => t("grid.no_rows"),
    updateReason: "",
    editableRowIds: () => [],
    showReset: true,
    moveRows: false,
    moveColumns: false,
    pinRows: false,
  }
)
const emit = defineEmits<{
  "update:pageSize": [value: PageSize]
  "update:filters": [value: Filter[]]
  "update:sort": [value: Sort[]]
  "update:layout": [value: ColumnLayoutState]
  "turn-page": [delta: -1 | 1]
  retry: []
  reset: []
  paste: [request: TabularPasteRequest]
  edit: [request: TabularEditRequest]
  "move-column": [request: TabularMoveColumnRequest]
  "move-rows": [request: TabularMoveRowsRequest]
  "visible-columns": [columns: TabularVisibleColumn[]]
  /**
   * Which whole rows are ticked, whenever that changes.
   *
   * The slot already hands this to the commands, but a controller needs it
   * in its own script too: a grid that re-reads itself must not do so while
   * somebody is holding a selection (D67).
   */
  selection: [indexes: number[]]
}>()
/**
 * The command row is filled a group at a time, not all at once.
 *
 * One slot per group of the toolbar, because which group a command belongs in
 * is a fact about the command, and the grid that owns the command is the only
 * thing that knows it. The header owns the names, the order and the lines
 * between them; the payload is the same for every group.
 */
type CommandSlot = (props: {
  canCopy: boolean
  selectedRowIndexes: number[]
  visibleColumns: TabularVisibleColumn[]
  requestPaste: () => void
}) => unknown

defineSlots<{
  "commands-view": CommandSlot
  "commands-open": CommandSlot
  "commands-out": CommandSlot
  "commands-write": CommandSlot
  "commands-tab": CommandSlot
  "before-grid"(): unknown
  /** The way on from a failed read, when the source has one: a key to open. */
  "error-actions"(): unknown
  /** The far end of the row the pager is on, where something about the whole
      page belongs: which sheet of a workbook is being read (D51). */
  "pager-start"(): unknown
  /** The near end of the pager's row, where it is seen: a word about how this
      page was read, such as what it cost. */
  "pager-note"(): unknown
  "row-actions"(props: { row: GridRow }): unknown
  "cell-overlay"(props: {
    row: GridRow
    column: TabularColumn
    value: string | null
    visibleColumns: VisibleGridColumn[]
  }): unknown
  "after-rows"(props: {
    visibleColumns: TabularVisibleColumn[]
    nextRowNumber: number
    /** The columns drawn now and the room standing in for the rest: a row
        added under the page draws the same cells the rows above it do. */
    columnWindow: DrawnColumns
  }): unknown
  "after-grid"(): unknown
}>()

const toast = useToast()
const gridFocus = useTemplateRef<HTMLElement>("gridFocus")
const viewer = ref<{
  columnName: string
  columnType: ColumnType
  value: string
  detectedDateTimeKind: DateTimeColumnKind | null
} | null>(null)
const editableRows = computed(() => new Set(props.editableRowIds))
const features = tableFeatures({
  columnSizingFeature,
  columnResizingFeature,
  columnOrderingFeature,
  columnVisibilityFeature,
  columnPinningFeature,
  cellSelectionFeature,
})
type GridFeatures = typeof features

let textContext: CanvasRenderingContext2D | null | undefined
let textFont = "13px sans-serif"
let monospaceFont = "13px monospace"
const tableColumns = computed<ColumnDef<GridFeatures, GridRow>[]>(() =>
  props.columns.map((column, index) => ({
    id: column.id,
    header: column.label,
    accessorFn: (row) => row.values[index],
    minSize: 72,
    // No maxSize of its own: 480 caps only the auto-fit above
    // (fittedColumnWidth), never a width dragged or restored wider, or the
    // user could not widen a column past the fit to see what it clips.
    size: fittedColumnWidth(column, index),
  }))
)
const tableState = computed(() => ({
  columnOrder: props.layout.columnOrder,
  columnVisibility: props.layout.columnVisibility,
  columnSizing: props.layout.columnSizing,
  columnPinning: { start: props.layout.pinnedLeft, end: [] },
}))

const table = useTable<GridFeatures, GridRow>({
  features,
  columns: tableColumns,
  data: computed(() => props.rows),
  getRowId: (row) => row.id,
  state: tableState,
  columnResizeMode: "onChange",
  onColumnOrderChange: (updater) =>
    changeLayout({
      ...props.layout,
      columnOrder: functionalUpdate(updater, props.layout.columnOrder),
    }),
  onColumnVisibilityChange: (updater) =>
    changeLayout({
      ...props.layout,
      columnVisibility: functionalUpdate(updater, props.layout.columnVisibility),
    }),
  onColumnSizingChange: (updater) =>
    changeLayout({
      ...props.layout,
      columnSizing: functionalUpdate(updater, props.layout.columnSizing),
    }),
  onColumnPinningChange: (updater: Updater<ColumnPinningState>) => {
    const next = functionalUpdate(updater, {
      start: props.layout.pinnedLeft,
      end: [],
    })
    changeLayout({ ...props.layout, pinnedLeft: next.start })
  },
})

/** A column's place in `columns` and in each row's values, by id: a wide page
    asks for it per cell, and a search through hundreds of columns per cell
    was most of the cost of drawing one. */
const columnIndexes = computed(
  () => new Map(props.columns.map((column, index) => [column.id, index]))
)
function sourceOf(columnId: string): TabularColumn | undefined {
  const index = columnIndexes.value.get(columnId)
  return index === undefined ? undefined : props.columns[index]
}

const columnWidthVariables = computed<Record<string, string>>(() =>
  Object.fromEntries(
    table.getAllLeafColumns().map((column) => [columnVariable(column.id), `${column.getSize()}px`])
  )
)
const tableWidth = computed(
  () => 72 + table.getVisibleLeafColumns().reduce((width, column) => width + column.getSize(), 0)
)
const canCopy = computed(() => table.getSelectedCellCount() > 0)
const visibleColumns = computed<VisibleGridColumn[]>(() => {
  const ordered = [
    ...table.getStartVisibleLeafColumns(),
    ...table.getCenterVisibleLeafColumns(),
  ]
  return ordered.flatMap((column) => {
    const valueIndex = columnIndexes.value.get(column.id)
    return valueIndex === undefined ? [] : [{ id: column.id, valueIndex }]
  })
})
const visibleColumnsForSlot = computed<TabularVisibleColumn[]>(() =>
  visibleColumns.value.flatMap((visible) => {
    const source = sourceOf(visible.id)
    const tableColumn = table.getColumn(visible.id)
    return source === undefined || tableColumn === undefined
      ? []
      : [
          {
            ...visible,
            column: source,
            pinned: tableColumn.getIsPinned() === "start",
            style: columnStyle(tableColumn),
          },
        ]
  })
)
const selectedRowIndexes = computed(() =>
  selectedWholeRowIndexes(table.getCellSelectionBounds(), visibleColumns.value.length)
)
/**
 * Only the rows and unpinned columns in view are drawn, with a few beyond
 * them; a gap of the right size stands in for the rest, so the scroll box
 * keeps the size and the scrollbars of the whole page. Selection, copying and
 * pasting read the page's data, never what is drawn, so they still cover
 * every row and column.
 *
 * Until the box is measured — and wherever it cannot be, as under jsdom — the
 * view is assumed to be a large monitor: a page that fits on one is drawn
 * whole, and a wide one still never draws all of itself.
 */
const SELECTOR_WIDTH = 72
const view = reactive({ top: 0, left: 0, width: 2560, height: 1440 })
const rowHeight = ref(25)
const headHeight = ref(0)
const pinnedCount = computed(() => table.getStartVisibleLeafColumns().length)
const pinnedWidth = computed(() =>
  table.getStartVisibleLeafColumns().reduce((width, column) => width + column.getSize(), 0)
)
const centerColumns = computed(() => table.getCenterVisibleLeafColumns())
/**
 * Rows pinned under the heading, and the rows left to scroll under them.
 *
 * A pinned row is drawn in the heading (below its columns) and taken out of
 * the body, so the window below runs over what remains: the heading's own
 * height cancels the same way it does for the column heading, and the
 * spacers keep the scroll box the size of the whole page. A pin names a row
 * by its page position id, so the rows are kept in the page's order.
 */
const pinnedRowIds = computed(() => new Set(props.pinRows ? props.layout.pinnedRows : []))
const pinnedRows = computed(() =>
  table.getRowModel().rows.filter((row) => pinnedRowIds.value.has(row.id))
)
const remainingRows = computed(() =>
  table
    .getRowModel()
    .rows.filter((row) => !pinnedRowIds.value.has(row.id))
    .map((row) => ({ row, index: row.index }))
)
// The previous window is kept when the next one is the same, so scrolling
// within a row or a column does not redraw the page.
const rowRange = computed<VirtualWindow>((previous) =>
  sameWindow(previous, rowWindow(remainingRows.value.length, rowHeight.value, view.top, view.height))
)
const columnRange = computed<VirtualWindow>((previous) =>
  sameWindow(
    previous,
    columnWindow(
      centerColumns.value.map((column) => column.getSize()),
      view.left,
      view.width - SELECTOR_WIDTH - pinnedWidth.value
    )
  )
)
const drawnColumns = computed<DrawnColumns>(() => {
  const { start, end, before, after } = columnRange.value
  return {
    ids: new Set([
      ...table.getStartVisibleLeafColumns().map((column) => column.id),
      ...centerColumns.value.slice(start, end).map((column) => column.id),
    ]),
    before,
    after,
  }
})
/** Every cell a drawn line is made of: the selector, the drawn columns and the gaps. */
const drawnCellCount = computed(
  () =>
    1 +
    drawnColumns.value.ids.size +
    (drawnColumns.value.before > 0 ? 1 : 0) +
    (drawnColumns.value.after > 0 ? 1 : 0)
)
const drawnRows = computed(() => {
  const { start, end } = rowRange.value
  return remainingRows.value.slice(start, end)
})

function sameWindow(previous: VirtualWindow | undefined, next: VirtualWindow): VirtualWindow {
  return previous !== undefined &&
    previous.start === next.start &&
    previous.end === next.end &&
    previous.before === next.before &&
    previous.after === next.after
    ? previous
    : next
}

type LineItem<T> = { key: string; item: T } | { key: string; gap: number }

/**
 * A heading or a row as it is drawn: pinned columns, the gap for unpinned
 * columns scrolled past, the unpinned columns in view, the gap for the rest.
 * Gaps are cells, because a fixed table takes its columns from its first row.
 *
 * `items` are a heading's or a row's visible cells, which the engine keeps in
 * the order pinned, then the rest: sliced by position rather than asked one by
 * one, because asking every cell of a wide row was a cost per drawn row.
 */
function drawnLine<T extends { column: { id: string } }>(items: readonly T[]): LineItem<T>[] {
  const { start, end, before, after } = columnRange.value
  const pinned = pinnedCount.value
  const line: LineItem<T>[] = items
    .slice(0, pinned)
    .map((item) => ({ key: item.column.id, item }))
  if (before > 0) line.push({ key: "gap-before", gap: before })
  for (const item of items.slice(pinned + start, pinned + end)) {
    line.push({ key: item.column.id, item })
  }
  if (after > 0) line.push({ key: "gap-after", gap: after })
  return line
}

function readView() {
  const scroll = gridFocus.value
  if (scroll === null) return
  view.top = scroll.scrollTop
  view.left = scroll.scrollLeft
  // A box that is not laid out — a hidden tab — measures zero and keeps the
  // last size it had.
  if (scroll.clientWidth > 0) view.width = scroll.clientWidth
  if (scroll.clientHeight > 0) view.height = scroll.clientHeight
}

/** One row's height and the heading's, read from what was drawn. */
function measureLines() {
  const scroll = gridFocus.value
  if (scroll === null) return
  const row = scroll.querySelector<HTMLElement>("tbody > tr.data-grid__row")
  const head = scroll.querySelector<HTMLElement>("thead")
  if (row !== null && row.offsetHeight > 0) rowHeight.value = row.offsetHeight
  if (head !== null && head.offsetHeight > 0) headHeight.value = head.offsetHeight
}

let resizes: ResizeObserver | null = null
watch(
  gridFocus,
  (scroll) => {
    resizes?.disconnect()
    resizes = null
    if (scroll === null || typeof ResizeObserver === "undefined") return
    resizes = new ResizeObserver(() => {
      readView()
      measureLines()
    })
    resizes.observe(scroll)
  },
  { flush: "post" }
)
onBeforeUnmount(() => resizes?.disconnect())
watch(
  () => [props.rows, props.loading] as const,
  () => {
    readView()
    measureLines()
  },
  { flush: "post" }
)

/**
 * Scroll the cell the keyboard moved to into view. Before the grid drew only
 * what was in view, an arrow could already walk off the screen; now the cell
 * it walks to may not be drawn at all.
 */
function revealSelectionEnd() {
  const scroll = gridFocus.value
  const range = table.store.state.cellSelection?.at(-1)
  if (scroll === null || range === undefined) return
  // A pinned row is already in view under the heading; the rows that scroll
  // are placed by their place among what remains, under a heading whose
  // measured height now includes the pinned rows.
  if (!pinnedRowIds.value.has(range.focusRowId)) {
    const remainingIndex = remainingRows.value.findIndex(({ row }) => row.id === range.focusRowId)
    if (remainingIndex >= 0) {
      scroll.scrollTop = revealOffset(
        scroll.scrollTop,
        scroll.clientHeight,
        headHeight.value,
        headHeight.value + remainingIndex * rowHeight.value,
        rowHeight.value
      )
    }
  }
  const columnIndex = centerColumns.value.findIndex((column) => column.id === range.focusColumnId)
  if (columnIndex >= 0) {
    const reserved = SELECTOR_WIDTH + pinnedWidth.value
    const start = centerColumns.value
      .slice(0, columnIndex)
      .reduce((width, column) => width + column.getSize(), reserved)
    scroll.scrollLeft = revealOffset(
      scroll.scrollLeft,
      scroll.clientWidth,
      reserved,
      start,
      centerColumns.value[columnIndex]?.getSize() ?? 0
    )
  }
  readView()
}

const offset = computed(() => props.page * props.pageSize)
const pageSizeOptions = PAGE_SIZES.map((size) => ({ label: String(size), value: size }))

function selectPageSize(value: unknown) {
  if (typeof value === "number" && PAGE_SIZES.some((size) => size === value)) {
    emit("update:pageSize", value as PageSize)
  }
}
const range = computed(() => {
  if (props.loading && props.rows.length === 0) return t("catalog.list.reading")
  if (props.rows.length === 0) return t("grid.pager.none")
  return t("grid.pager.range", { from: offset.value + 1, to: offset.value + props.rows.length })
})

function changeLayout(layout: ColumnLayoutState) {
  table.resetCellSelection(true)
  emit("update:layout", layout)
}

function sortColumn(columnId: string, event: MouseEvent) {
  if (sourceOf(columnId)?.sortable !== true) return
  emit(
    "update:sort",
    event.shiftKey
      ? toggleMultiSort(props.sort, columnId)
      : toggleSingleSort(props.sort, columnId)
  )
}

function sortIndex(columnId: string): number {
  return props.sort.findIndex((item) => item.column === columnId)
}

function sortIcon(columnId: string): string {
  const index = sortIndex(columnId)
  if (index < 0) return "unfold_more"
  return props.sort[index]?.descending === true ? "arrow_downward" : "arrow_upward"
}

function sortDirection(columnId: string): "none" | "asc" | "desc" {
  const index = sortIndex(columnId)
  if (index < 0) return "none"
  return props.sort[index]?.descending === true ? "desc" : "asc"
}

function columnIsSortable(columnId: string): boolean {
  return sourceOf(columnId)?.sortable === true
}

function pinTooltip(column: Column<GridFeatures, GridRow, unknown>): string {
  const label = sourceOf(column.id)?.label ?? column.id
  return column.getIsPinned() === "start"
    ? t("grid.columns.unpin", { column: label })
    : t("grid.columns.pin_short", { column: label })
}

function columnVariable(columnId: string): string {
  return `--grid-column-${columnIndexes.value.get(columnId) ?? 0}`
}

function columnStyle(column: Column<GridFeatures, GridRow, unknown>): CSSProperties {
  return {
    width: `var(${columnVariable(column.id)})`,
    insetInlineStart:
      column.getIsPinned() === "start"
        ? `calc(72px + ${column.getStart("start")}px)`
        : undefined,
  }
}

function togglePin(column: Column<GridFeatures, GridRow, unknown>) {
  column.pin(column.getIsPinned() === "start" ? false : "start")
}

function toggleRowPin(rowId: string) {
  if (!props.pinRows) return
  const pinned = pinnedRowIds.value.has(rowId)
    ? props.layout.pinnedRows.filter((id) => id !== rowId)
    : [...props.layout.pinnedRows, rowId]
  changeLayout({ ...props.layout, pinnedRows: pinned })
}

function rowPinTooltip(rowId: string): string {
  return pinnedRowIds.value.has(rowId)
    ? t("grid.select.unpin_row")
    : t("grid.select.pin_row")
}

/** Where a pinned row sticks: under the column heading, then under each pin above it. */
function pinnedRowTop(index: number): string {
  return `calc(var(--dp-toolbar-height) + ${index * rowHeight.value}px)`
}

function hideColumn(column: Column<GridFeatures, GridRow, unknown>) {
  column.toggleVisibility(false)
}

function measureFullText(text: string, monospace = false, bold = false): number {
  if (textContext === undefined) {
    textContext =
      typeof CanvasRenderingContext2D === "undefined"
        ? null
        : document.createElement("canvas").getContext("2d")
    if (textContext !== null) {
      const style = getComputedStyle(document.body)
      const mono = style.getPropertyValue("--dp-font-size-mono").trim()
      textFont = `${style.fontSize || "13px"} ${style.fontFamily || "sans-serif"}`
      monospaceFont = `${mono || style.fontSize || "12px"} ${style.getPropertyValue("--dp-font-mono") || "monospace"}`
    }
  }
  if (textContext !== null) {
    textContext.font = `${bold ? "600 " : ""}${monospace ? monospaceFont : textFont}`
  }
  return (textContext?.measureText(text).width ?? text.length * 8) + 14
}

function fittedColumnWidth(source: TabularColumn, index: number): number {
  const values = props.rows.map((row) => row.values[index] ?? null)
  const monospace = cellPresentation("", source.type).monospace === true
  const contentWidth = autoFitWidth(
    source.label,
    values,
    (text) => measureFullText(text, monospace),
    { min: 72, max: 480 }
  )
  const headerWidth = measureFullText(source.label, false, true) + (source.sortable ? 80 : 56)
  return Math.min(480, Math.ceil(Math.max(contentWidth, headerWidth)))
}

function autoFit(columnId: string) {
  const index = props.columns.findIndex((column) => column.id === columnId)
  const source = props.columns[index]
  if (index < 0 || source === undefined) return
  const width = fittedColumnWidth(source, index)
  changeLayout({
    ...props.layout,
    columnSizing: { ...props.layout.columnSizing, [columnId]: width },
  })
}

function startSelection(cell: Cell<GridFeatures, GridRow, unknown>, event: MouseEvent) {
  gridFocus.value?.focus()
  cell.getSelectionStartHandler()(event)
}

/**
 * The row a Shift+click grows from.
 *
 * Plain clicks and Ctrl+clicks move it; the cell selection itself does not
 * say where a row range starts, only what it covers. A page or structural
 * column change clears the selection and the anchor with it.
 */
let rowAnchor: string | null = null
// A selection replaced by other means — a cell pressed, the keyboard — no
// longer grows from the row picked before it.
watch(selectedRowIndexes, (indexes) => {
  if (rowAnchor === null) return
  const index = props.rows.findIndex((row) => row.id === rowAnchor)
  if (!indexes.includes(index)) rowAnchor = null
})

/**
 * The row under the pointer, the only one whose hints are mounted: a tooltip
 * a cell is a component a cell, thousands on a full page.
 */
const pointedRow = ref<string | null>(null)
/** The row the keyboard is in: its commands are drawn too, so Tab reaches them. */
const focusedRow = ref<string | null>(null)
// Mouse clicks also focus buttons. Only keyboard focus keeps commands open
// after the pointer leaves the row.
let keyboardFocus = true
function usePointerFocus() {
  keyboardFocus = false
  focusedRow.value = null
}
function focusRow(id: string) {
  if (keyboardFocus) focusedRow.value = id
}
function leaveRows(event: FocusEvent) {
  const body = event.currentTarget as Element | null
  if (!(event.relatedTarget instanceof Node) || body?.contains(event.relatedTarget) !== true) {
    focusedRow.value = null
  }
}
/**
 * The cell whose overlay is under the pointer. A mark there carries its own
 * tooltip, and the cell's hint about editing was drawn beside it.
 */
const pointedOverlay = ref<string | null>(null)
function pointCell(cellId: string, event: MouseEvent): void {
  const target = event.target as Element | null
  pointedOverlay.value = target?.closest(".data-grid__overlay") ? cellId : null
}
/** What adds a row on this platform: Ctrl+click opens the menu on a Mac. */
const addKey = onMac() ? "⌘" : "Ctrl"

function fullRowRange(rowId: string) {
  const first = visibleColumns.value[0]
  const last = visibleColumns.value.at(-1)
  if (first === undefined || last === undefined) return null
  return {
    anchorRowId: rowId,
    focusRowId: rowId,
    anchorColumnId: first.id,
    focusColumnId: last.id,
  }
}

function selectRow(rowId: string, event: MouseEvent) {
  if (takeSuppressedClick()) return
  const range = fullRowRange(rowId)
  if (range === null) return
  // A contiguous block from the anchor, replacing whatever was there: the
  // same meaning Shift has over the cells themselves.
  if (event.shiftKey && rowAnchor !== null) {
    table.selectCellRange({ ...range, anchorRowId: rowAnchor })
    return
  }
  // One more row, or one less when it is already wholly selected: several
  // rows are what Delete and the row commands act on.
  if (event.ctrlKey || event.metaKey) {
    const index = props.rows.findIndex((row) => row.id === rowId)
    const adding = index < 0 || !selectedRowIndexes.value.includes(index)
    table.selectCellRange(range, { mode: adding ? "include" : "exclude" })
    rowAnchor = rowId
    return
  }
  table.selectCellRange(range)
  rowAnchor = rowId
}

function selectColumn(columnId: string) {
  if (takeSuppressedClick()) return
  const first = props.rows[0]
  const last = props.rows.at(-1)
  if (first === undefined || last === undefined) return
  table.selectCellRange({
    anchorRowId: first.id,
    focusRowId: last.id,
    anchorColumnId: columnId,
    focusColumnId: columnId,
  })
}

function selectPage() {
  const firstRow = props.rows[0]
  const lastRow = props.rows.at(-1)
  const firstColumn = visibleColumns.value[0]
  const lastColumn = visibleColumns.value.at(-1)
  if (
    firstRow === undefined ||
    lastRow === undefined ||
    firstColumn === undefined ||
    lastColumn === undefined
  ) {
    return
  }
  table.selectCellRange({
    anchorRowId: firstRow.id,
    focusRowId: lastRow.id,
    anchorColumnId: firstColumn.id,
    focusColumnId: lastColumn.id,
  })
}

/**
 * Dragging a column header or a row selector to a new place (D555).
 *
 * A press that travels less than the threshold is the click it always was -
 * selecting a column or a row - so the two gestures share one press. What
 * the drag decides is handed to the controller, which owns writing it; this
 * grid only says where things were dropped, in the source's coordinates.
 */
const columnsMovable = computed(() => props.moveColumns === true)
const rowsMovable = computed(
  () => props.moveRows === true && props.filters.length === 0 && props.sort.length === 0
)

interface ColumnDrag {
  id: string
  startX: number
  startY: number
  active: boolean
  /** The column dropped before, null at the end: the source's coordinates. */
  beforeId: string | null
}
interface RowDrag {
  index: number
  startX: number
  startY: number
  active: boolean
  insertion: number | null
}
const columnDrag = ref<ColumnDrag | null>(null)
const rowDrag = ref<RowDrag | null>(null)
/** The press that ended a drag must not also land as the click it began as. */
const suppressNextClick = ref(false)
const DRAG_THRESHOLD = 4

const dragging = computed(
  () => columnDrag.value?.active === true || rowDrag.value?.active === true
)
const draggedRowIndexes = computed(() => {
  const drag = rowDrag.value
  return drag?.active === true
    ? draggedRowBlock(selectedRowIndexes.value, drag.index, props.rows.length)
    : []
})

function swallowNextClick() {
  suppressNextClick.value = true
  setTimeout(() => {
    suppressNextClick.value = false
  }, 0)
}

function takeSuppressedClick(): boolean {
  if (!suppressNextClick.value) return false
  suppressNextClick.value = false
  return true
}

function beginColumnDrag(event: PointerEvent, columnId: string) {
  if (!columnsMovable.value || event.button !== 0) return
  const target = event.target as Element | null
  // The sort, pin and hide buttons and the resize handle keep their own
  // press; everything else in the heading starts tracking a drag.
  if (target?.closest("button:not(.data-grid__column-name), .data-grid__resize")) return
  columnDrag.value = {
    id: columnId,
    startX: event.clientX,
    startY: event.clientY,
    active: false,
    beforeId: columnId,
  }
  listenForDrag()
}

function beginRowDrag(event: PointerEvent, index: number) {
  if (
    !rowsMovable.value ||
    event.button !== 0 ||
    event.ctrlKey ||
    event.metaKey ||
    event.shiftKey
  ) {
    return
  }
  rowDrag.value = {
    index,
    startX: event.clientX,
    startY: event.clientY,
    active: false,
    insertion: null,
  }
  listenForDrag()
}

function listenForDrag() {
  window.addEventListener("pointermove", onDragMove, { passive: false })
  window.addEventListener("pointerup", onDragEnd)
  window.addEventListener("pointercancel", cancelDrag)
}

function removeDragListeners() {
  window.removeEventListener("pointermove", onDragMove)
  window.removeEventListener("pointerup", onDragEnd)
  window.removeEventListener("pointercancel", cancelDrag)
}

onBeforeUnmount(removeDragListeners)

function cancelDrag() {
  columnDrag.value = null
  rowDrag.value = null
  removeDragListeners()
}

/** The spans the pointer can aim at: the drawn headings and rows only. */
function drawnSpans(selector: string, prefix: string): DragSpan[] {
  const root = gridFocus.value
  if (root === null) return []
  return [...root.querySelectorAll<HTMLElement>(selector)].flatMap((element) => {
    const testid = element.dataset.testid ?? ""
    const rect = element.getBoundingClientRect()
    return rect.width > 0 && rect.height > 0 && testid.startsWith(prefix)
      ? [{ id: testid.slice(prefix.length), start: rect.left, end: rect.right }]
      : []
  })
}

function onDragMove(event: PointerEvent) {
  const column = columnDrag.value
  const row = rowDrag.value
  if (
    column !== null &&
    !column.active &&
    Math.hypot(event.clientX - column.startX, event.clientY - column.startY) >=
      DRAG_THRESHOLD
  ) {
    column.active = true
  }
  if (
    row !== null &&
    !row.active &&
    Math.hypot(event.clientX - row.startX, event.clientY - row.startY) >= DRAG_THRESHOLD
  ) {
    row.active = true
  }
  if (column?.active === true) {
    event.preventDefault()
    const spans = drawnSpans('th[data-testid^="grid-column-"]', "grid-column-")
    if (spans.length > 0) column.beforeId = spanBeforeId(spans, event.clientX)
  } else if (row?.active === true) {
    event.preventDefault()
    row.insertion = rowInsertionAt(event.clientY, row)
  }
}

function rowInsertionAt(pointer: number, drag: RowDrag): number {
  const root = gridFocus.value
  if (root === null) return drag.insertion ?? drag.index
  const rows = [...root.querySelectorAll<HTMLElement>('tr[data-testid^="grid-row-"]')].flatMap(
    (element) => {
      const rect = element.getBoundingClientRect()
      const id = (element.dataset.testid ?? "").slice("grid-row-".length)
      const index = props.rows.findIndex((row) => row.id === id)
      return rect.height > 0 && index >= 0
        ? [{ index, start: rect.top, end: rect.bottom }]
        : []
    }
  )
  const before = spanBeforeId(
    rows.map((row) => ({ id: String(row.index), start: row.start, end: row.end })),
    pointer
  )
  if (before === null) {
    return rows.length === 0 ? (drag.insertion ?? drag.index) : props.rows.length
  }
  return Number(before)
}

function onDragEnd() {
  const column = columnDrag.value
  const row = rowDrag.value
  columnDrag.value = null
  rowDrag.value = null
  removeDragListeners()
  if (column?.active === true) {
    swallowNextClick()
    const toIndex = columnMoveIndex(
      props.columns.map((entry) => entry.id),
      column.id,
      column.beforeId
    )
    if (toIndex !== null) emit("move-column", { columnId: column.id, toIndex })
  } else if (row?.active === true && row.insertion !== null) {
    swallowNextClick()
    const block = draggedRowBlock(
      selectedRowIndexes.value,
      row.index,
      props.rows.length
    )
    const insertion = rowMoveInsertion(props.rows.length, block, row.insertion)
    if (insertion !== null) {
      // The row under this id is about to be a different row (see the watch
      // on rows): let its commands go now rather than on the re-read.
      focusedRow.value = null
      emit("move-rows", { rowIndexes: block, toIndex: offset.value + insertion })
    }
  }
}

async function copySelection() {
  const matrix = selectionMatrix(
    props.rows,
    visibleColumns.value,
    table.getCellSelectionBounds()
  )
  if (matrix.length === 0) return
  try {
    await copyText(toTsv(matrix), { from: "grid" })
  } catch {
    toast.error(t("grid.copy_failed"))
  }
}

function requestPaste() {
  const bounds = table.getCellSelectionBounds()[0]
  if (bounds === undefined) return
  emit("paste", { bounds, columns: [...visibleColumns.value] })
}

function handleGridKey(event: KeyboardEvent) {
  const directions: Partial<Record<string, CellSelectionDirection>> = {
    ArrowUp: "up",
    ArrowDown: "down",
    ArrowLeft: "left",
    ArrowRight: "right",
  }
  const direction = directions[event.key]
  if (direction !== undefined) {
    event.preventDefault()
    if (event.shiftKey) table.extendCellSelection(direction)
    else table.moveCellSelection(direction)
    void nextTick(revealSelectionEnd)
    return
  }
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "c") {
    event.preventDefault()
    void copySelection()
    return
  }
}

// Ctrl+V is left to the browser rather than read from the clipboard: its paste
// event carries the text without a permission prompt, and over plain HTTP,
// where the page cannot read the clipboard at all, it is the only way in.
function handleNativePaste(event: ClipboardEvent) {
  if (isTextField(event.target)) return
  const bounds = table.getCellSelectionBounds()[0]
  if (bounds === undefined) return
  event.preventDefault()
  emit("paste", {
    bounds,
    columns: [...visibleColumns.value],
    text: event.clipboardData?.getData("text/plain") ?? "",
  })
}

function isTextField(target: EventTarget | null): boolean {
  return (
    target instanceof HTMLInputElement ||
    target instanceof HTMLTextAreaElement ||
    (target instanceof HTMLElement && target.isContentEditable)
  )
}

function presentCell(cell: Cell<GridFeatures, GridRow, unknown>): CellPresentation {
  const column = sourceOf(cell.column.id)
  const value = cellValue(cell)
  return column === undefined
    ? { text: value ?? "null", align: "left", tone: "default" }
    : cellPresentation(value, column.type)
}

function cellValue(cell: Cell<GridFeatures, GridRow, unknown>): string | null {
  return cell.getValue() as string | null
}

function cellIsEditable(cell: Cell<GridFeatures, GridRow, unknown>): boolean {
  return (
    sourceOf(cell.column.id)?.editable === true &&
    editableRows.value.has(cell.row.id)
  )
}

/**
 * Whether this cell's one line cannot show its whole value at the column's
 * present width, measured the same way the fitted widths are. The same
 * measure backs the double-click and the hint above the cell, so a cell
 * saying "double-click to view" is one that opens.
 */
function cellIsClipped(
  cell: Cell<GridFeatures, GridRow, unknown>,
  column: TabularColumn,
  value: string | null
): boolean {
  if (value === null || value === "") return false
  const presentation = cellPresentation(value, column.type)
  return measureFullText(presentation.text, presentation.monospace === true) > cell.column.getSize()
}

function openCell(cell: Cell<GridFeatures, GridRow, unknown>) {
  const column = sourceOf(cell.column.id)
  if (column === undefined) return
  const value = cell.getValue() as string | null
  // One gesture, one answer: an editable cell opens its editor, complex or
  // not. The viewer is what a cell that cannot be edited has instead.
  if (cellIsEditable(cell)) {
    emit("edit", {
      row: cell.row.original,
      rowIndex: cell.row.index,
      column,
      value,
    })
    return
  }
  if (value === null || !shouldOpenViewer(value, column.type, cellIsClipped(cell, column, value))) {
    return
  }
  // A text column's page verdict, for the viewer's calendar as for the
  // editor's picker: the page in hand is the evidence (model.ts).
  const valueIndex = columnIndexes.value.get(cell.column.id)
  const detectedDateTimeKind =
    column.type.category === "string" && valueIndex !== undefined
      ? dateTimeKindOnPage(props.rows.map((row) => row.values[valueIndex] ?? null))
      : null
  viewer.value = { columnName: column.label, columnType: column.type, value, detectedDateTimeKind }
}

function cellTitle(cell: Cell<GridFeatures, GridRow, unknown>): string | undefined {
  const column = sourceOf(cell.column.id)
  if (column === undefined) return undefined
  if (cellIsEditable(cell)) return t("grid.cell.edit")
  const value = cell.getValue() as string | null
  if (
    value !== null &&
    shouldOpenViewer(value, column.type, cellIsClipped(cell, column, value))
  ) {
    return t("grid.cell.view")
  }
  return props.updateReason || undefined
}

function rowNumber(row: GridRow, index: number): number {
  const fromId = Number(row.id)
  return Number.isFinite(fromId) ? fromId + 1 : offset.value + index + 1
}

watch(
  visibleColumnsForSlot,
  (columns) => emit("visible-columns", columns.map((column) => ({ ...column }))),
  { immediate: true }
)
watch(selectedRowIndexes, (indexes) => emit("selection", [...indexes]), {
  immediate: true,
})
watch(
  () => [props.rows, props.columns] as const,
  ([rows], previous) => {
    rowAnchor = null
    // Row ids are positions (model.ts), so a re-read page puts a different
    // row under the id the focus was on: its commands would stay drawn on
    // a row nobody focused. The hovered row is the user's own, and stays.
    focusedRow.value = null
    table.resetCellSelection(true)
    // For the same reason a pinned row does not survive a re-read: its id is
    // a position, and the new page puts another row there. The first page
    // after an empty one is the exception — pins restored from storage are
    // applied to it, and only a replacement of a page already shown clears
    // them (a new page, filter, sort or a re-read of the same question).
    const shownRows = previous?.[0]
    if (
      shownRows !== undefined &&
      shownRows.length > 0 &&
      rows !== shownRows &&
      props.layout.pinnedRows.length > 0
    ) {
      changeLayout({ ...props.layout, pinnedRows: [] })
    }
  }
)

defineExpose({
  clearSelection: () => table.resetCellSelection(true),
  focus: (selector: string) =>
    gridFocus.value?.querySelector<HTMLElement>(selector)?.focus(),
})
</script>

<template>
  <div
    class="data-grid"
    :class="{ 'data-grid--dragging': dragging }"
    data-testid="row-grid"
    :style="columnWidthVariables"
  >
    <GridHeader
      :columns="columns"
      :filters="filters"
      :sort="sort"
      :layout="layout"
      :can-copy="canCopy"
      @update:filters="emit('update:filters', $event)"
      @update:sort="emit('update:sort', $event)"
      @update:layout="changeLayout"
      @copy="copySelection"
    >
      <!-- One payload, five groups. Written out rather than looped:
           a slot name built at runtime is a name `vue-tsc` cannot check,
           and these are the names the whole row is assembled from. -->
      <template #commands-view>
        <slot
          name="commands-view"
          :can-copy="canCopy"
          :selected-row-indexes="selectedRowIndexes"
          :visible-columns="visibleColumnsForSlot"
          :request-paste="requestPaste"
        />
      </template>
      <template #commands-open>
        <slot
          name="commands-open"
          :can-copy="canCopy"
          :selected-row-indexes="selectedRowIndexes"
          :visible-columns="visibleColumnsForSlot"
          :request-paste="requestPaste"
        />
      </template>
      <template #commands-out>
        <slot
          name="commands-out"
          :can-copy="canCopy"
          :selected-row-indexes="selectedRowIndexes"
          :visible-columns="visibleColumnsForSlot"
          :request-paste="requestPaste"
        />
      </template>
      <template #commands-write>
        <slot
          name="commands-write"
          :can-copy="canCopy"
          :selected-row-indexes="selectedRowIndexes"
          :visible-columns="visibleColumnsForSlot"
          :request-paste="requestPaste"
        />
      </template>
      <template #commands-tab>
        <slot
          name="commands-tab"
          :can-copy="canCopy"
          :selected-row-indexes="selectedRowIndexes"
          :visible-columns="visibleColumnsForSlot"
          :request-paste="requestPaste"
        />
      </template>
    </GridHeader>

    <AppBanner
      v-if="error"
      tone="error"
      class="data-grid__state"
      data-testid="grid-error"
    >
      <div class="data-grid__error">
        <span>{{ error }}</span>
        <div class="data-grid__error-actions">
          <slot name="error-actions" />
          <AppButton
            v-if="showReset"
            variant="secondary"
            :label="t('grid.reset_query')"
            size="sm"
            data-testid="grid-reset-query"
            @click="emit('reset')"
          />
          <AppButton
            variant="secondary"
            :label="t('grid.retry')"
            size="sm"
            :loading="refreshing"
            data-testid="grid-retry"
            @click="emit('retry')"
          />
        </div>
      </div>
    </AppBanner>

    <slot name="before-grid" />

    <div
      v-if="!error"
      ref="gridFocus"
      class="data-grid__scroll"
      role="grid"
      tabindex="0"
      data-testid="grid-focus"
      @pointerdown.capture="usePointerFocus"
      @keydown.capture="keyboardFocus = true"
      @keydown="handleGridKey"
      @paste="handleNativePaste"
      @scroll.passive="readView"
    >
      <div
        v-if="loading"
        class="data-grid__skeleton"
        data-testid="grid-skeleton"
        :aria-label="t('grid.loading_rows')"
      >
        <div
          v-for="index in 8"
          :key="index"
          class="data-grid__skeleton-row"
        />
      </div>
      <!-- What is drawn follows the scroll; inside a scope of its own, so
           that following it redraws the rows and not the commands above. -->
      <RenderScope v-else>
        <table
          class="data-grid__table"
          :style="{ width: `${tableWidth}px` }"
        >
          <thead>
            <tr
              v-for="headerGroup in table.getHeaderGroups()"
              :key="headerGroup.id"
            >
              <th
                class="data-grid__selector"
                scope="col"
              >
                <AppIconButton
                  :icon="appIcons.selectAll"
                  :tooltip="t('grid.select.page')"
                  data-testid="grid-select-page"
                  @click="selectPage"
                />
              </th>
              <template
                v-for="entry in drawnLine(headerGroup.headers)"
                :key="entry.key"
              >
                <th
                  v-if="'gap' in entry"
                  class="data-grid__gap"
                  aria-hidden="true"
                  :style="{ width: `${entry.gap}px` }"
                />
                <th
                  v-else
                  scope="col"
                  :data-testid="`grid-column-${entry.item.column.id}`"
                  :class="{
                    'data-grid__sortable': columnIsSortable(entry.item.column.id),
                    'data-grid__sorted': sortIndex(entry.item.column.id) >= 0,
                    'data-grid__pinned': entry.item.column.getIsPinned() === 'start',
                    'data-grid__drag-source':
                      columnDrag?.active === true &&
                      columnDrag.id === entry.item.column.id,
                    'data-grid__drop-before':
                      columnDrag?.active === true &&
                      columnDrag.beforeId === entry.item.column.id,
                    'data-grid__drop-after':
                      columnDrag?.active === true &&
                      columnDrag.beforeId === null &&
                      entry.item.column.id === visibleColumns.at(-1)?.id,
                  }"
                  :style="columnStyle(entry.item.column)"
                  @pointerdown="beginColumnDrag($event, entry.item.column.id)"
                >
                  <button
                    type="button"
                    class="data-grid__column-name"
                    :aria-label="t('grid.select.column', { column: sourceOf(entry.item.column.id)?.label ?? entry.item.column.id })"
                    :data-testid="`grid-column-select-${entry.item.column.id}`"
                    @click="selectColumn(entry.item.column.id)"
                  >
                    {{ sourceOf(entry.item.column.id)?.label ?? entry.item.column.id }}
                  </button>
                  <span class="data-grid__column-actions">
                    <span
                      v-if="sortIndex(entry.item.column.id) >= 0"
                      :data-testid="`grid-sort-priority-${entry.item.column.id}`"
                      class="data-grid__sort-priority"
                    >{{ sortIndex(entry.item.column.id) + 1 }}</span>
                    <AppIconButton
                      v-if="columnIsSortable(entry.item.column.id)"
                      :icon="sortIcon(entry.item.column.id)"
                      :tooltip="t('grid.sort.by', { column: sourceOf(entry.item.column.id)?.label ?? entry.item.column.id })"
                      :data-direction="sortDirection(entry.item.column.id)"
                      :data-testid="`grid-sort-direction-${entry.item.column.id}`"
                      compact
                      @click.stop="sortColumn(entry.item.column.id, $event)"
                    />
                    <AppIconButton
                      :icon="appIcons.pushPin"
                      :class="{
                        'data-grid__pin--active': entry.item.column.getIsPinned() === 'start',
                      }"
                      :aria-pressed="entry.item.column.getIsPinned() === 'start'"
                      :tooltip="pinTooltip(entry.item.column)"
                      :data-testid="`grid-pin-${entry.item.column.id}`"
                      compact
                      @click.stop="togglePin(entry.item.column)"
                    />
                    <AppIconButton
                      :icon="appIcons.visibilityOff"
                      :tooltip="t('grid.columns.hide', { column: sourceOf(entry.item.column.id)?.label ?? entry.item.column.id })"
                      :data-testid="`grid-hide-${entry.item.column.id}`"
                      compact
                      @click.stop="hideColumn(entry.item.column)"
                    />
                  </span>
                  <span
                    class="data-grid__resize"
                    :data-testid="`grid-resize-${entry.item.column.id}`"
                    @mousedown.stop="entry.item.getResizeHandler()($event)"
                    @touchstart.stop="entry.item.getResizeHandler()($event)"
                    @dblclick.stop="autoFit(entry.item.column.id)"
                  />
                </th>
              </template>
            </tr>
            <!--
              A pinned row: drawn in the heading, under its columns, and
              taken out of the body below. Its cells are the row's own cells,
              so selection, editing and the full-value viewer work from here
              exactly as they do in the body.
            -->
            <tr
              v-for="(pinned, pinnedIndex) in pinnedRows"
              :key="`pinned-${pinned.id}`"
              class="data-grid__pinned-row"
              :data-testid="`grid-pinned-row-${pinned.id}`"
              @mouseenter="pointedRow = pinned.id"
              @focusin="focusRow(pinned.id)"
              @keydown.capture="focusRow(pinned.id)"
              @focusout="leaveRows"
              @mouseleave="pointedRow = null"
            >
              <th
                class="data-grid__selector data-grid__pinned-row-cell"
                scope="row"
                :style="{ top: pinnedRowTop(pinnedIndex) }"
                @click.self="selectRow(pinned.id, $event)"
              >
                <button
                  type="button"
                  class="data-grid__row-selector"
                  :data-testid="`grid-select-row-${pinned.id}`"
                  :aria-label="t('grid.select.row', { n: rowNumber(pinned.original, pinned.index) })"
                  @click="selectRow(pinned.id, $event)"
                >
                  <span
                    class="data-grid__row-number"
                    :data-testid="`grid-row-number-${pinned.id}`"
                  >{{ rowNumber(pinned.original, pinned.index) }}</span>
                  <AppTooltip v-if="pointedRow === pinned.id">
                    {{ t('grid.select.row_hint', { n: rowNumber(pinned.original, pinned.index), key: addKey }) }}
                  </AppTooltip>
                </button>
                <span
                  v-if="pointedRow === pinned.id || focusedRow === pinned.id"
                  class="data-grid__row-extra"
                  :data-testid="`grid-row-actions-${pinned.id}`"
                >
                  <slot
                    name="row-actions"
                    :row="pinned.original"
                  />
                </span>
                <span v-if="pinRows" class="data-grid__pinned-row-mark">
                  <AppIconButton
                    :icon="appIcons.pushPin"
                    class="data-grid__pin--active"
                    aria-pressed="true"
                    :tooltip="rowPinTooltip(pinned.id)"
                    compact
                    :data-testid="`grid-pin-row-${pinned.id}`"
                    @click="toggleRowPin(pinned.id)"
                  />
                </span>
              </th>
              <template
                v-for="entry in drawnLine(pinned.getVisibleCells())"
                :key="entry.key"
              >
                <th
                  v-if="'gap' in entry"
                  class="data-grid__gap data-grid__pinned-row-cell"
                  aria-hidden="true"
                  :style="{ width: `${entry.gap}px`, top: pinnedRowTop(pinnedIndex) }"
                />
                <th
                  v-else
                  scope="row"
                  class="data-grid__pinned-row-cell"
                  :data-testid="`grid-cell-${pinned.id}-${entry.item.column.id}`"
                  :class="{
                    'data-grid__pinned': entry.item.column.getIsPinned() === 'start',
                    'data-grid__selected': entry.item.getIsSelected(),
                    'data-grid__editable': cellIsEditable(entry.item),
                  }"
                  :style="{ ...columnStyle(entry.item.column), top: pinnedRowTop(pinnedIndex) }"
                  @mousedown="startSelection(entry.item, $event)"
                  @mouseenter="entry.item.getSelectionExtendHandler()($event)"
                  @dblclick="openCell(entry.item)"
                  @mouseover="pointCell(entry.item.id, $event)"
                >
                  <AppTooltip
                    v-if="
                      pointedRow === pinned.id &&
                        pointedOverlay !== entry.item.id &&
                        cellTitle(entry.item) !== undefined
                    "
                  >
                    {{ cellTitle(entry.item) }}
                  </AppTooltip>
                  <span
                    class="data-grid__value"
                    :class="{
                      'data-grid__null': presentCell(entry.item).tone === 'null',
                      'data-grid__monospace': presentCell(entry.item).monospace === true,
                    }"
                  >{{ presentCell(entry.item).text }}</span>
                  <span class="data-grid__overlay">
                    <slot
                      name="cell-overlay"
                      :row="pinned.original"
                      :column="sourceOf(entry.item.column.id)!"
                      :value="cellValue(entry.item)"
                      :visible-columns="visibleColumns"
                    />
                  </span>
                </th>
              </template>
            </tr>
          </thead>
          <tbody
            @mouseleave="pointedRow = null"
            @focusout="leaveRows"
          >
            <tr
              v-if="rowRange.before > 0"
              class="data-grid__spacer"
              aria-hidden="true"
            >
              <td
                :colspan="drawnCellCount"
                :style="{ height: `${rowRange.before}px` }"
              />
            </tr>
            <tr
              v-for="{ row, index: rowIndex } in drawnRows"
              :key="row.id"
              class="data-grid__row"
              :class="{
                'data-grid__drag-source': draggedRowIndexes.includes(rowIndex),
                'data-grid__row--drop-before':
                  rowDrag?.active === true && rowDrag.insertion === rowIndex,
                'data-grid__row--drop-after':
                  rowDrag?.active === true &&
                  rowDrag.insertion === rowIndex + 1 &&
                  rowDrag.insertion === rows.length,
              }"
              :data-testid="`grid-row-${row.id}`"
              @mouseenter="pointedRow = row.id"
              @focusin="focusRow(row.id)"
              @keydown.capture="focusRow(row.id)"
            >
              <td
                class="data-grid__selector"
                @click.self="selectRow(row.id, $event)"
                @pointerdown.self="beginRowDrag($event, rowIndex)"
              >
                <button
                  type="button"
                  class="data-grid__row-selector"
                  :data-testid="`grid-select-row-${row.id}`"
                  :aria-label="t('grid.select.row', { n: rowNumber(row.original, rowIndex) })"
                  @click="selectRow(row.id, $event)"
                  @pointerdown="beginRowDrag($event, rowIndex)"
                >
                  <span
                    class="data-grid__row-number"
                    :data-testid="`grid-row-number-${row.id}`"
                  >{{ rowNumber(row.original, rowIndex) }}</span>
                  <AppTooltip v-if="pointedRow === row.id">
                    {{ t('grid.select.row_hint', { n: rowNumber(row.original, rowIndex), key: addKey }) }}
                  </AppTooltip>
                </button>
                <!-- Mount commands only for the pointed or focused row. -->
                <span
                  v-if="pointedRow === row.id || focusedRow === row.id"
                  class="data-grid__row-extra"
                  :data-testid="`grid-row-actions-${row.id}`"
                >
                  <slot
                    name="row-actions"
                    :row="row.original"
                  />
                  <AppIconButton
                    v-if="pinRows"
                    :icon="appIcons.pushPin"
                    :class="{
                      'data-grid__pin--active': pinnedRowIds.has(row.id),
                    }"
                    :aria-pressed="pinnedRowIds.has(row.id)"
                    :tooltip="rowPinTooltip(row.id)"
                    compact
                    :data-testid="`grid-pin-row-${row.id}`"
                    @click="toggleRowPin(row.id)"
                  />
                </span>
              </td>
              <template
                v-for="entry in drawnLine(row.getVisibleCells())"
                :key="entry.key"
              >
                <td
                  v-if="'gap' in entry"
                  class="data-grid__gap"
                  aria-hidden="true"
                />
                <td
                  v-else
                  :data-testid="`grid-cell-${row.id}-${entry.item.column.id}`"
                  :class="{
                    'data-grid__pinned': entry.item.column.getIsPinned() === 'start',
                    'data-grid__selected': entry.item.getIsSelected(),
                    'data-grid__editable': cellIsEditable(entry.item),
                  }"
                  :style="columnStyle(entry.item.column)"
                  @mousedown="startSelection(entry.item, $event)"
                  @mouseenter="entry.item.getSelectionExtendHandler()($event)"
                  @dblclick="openCell(entry.item)"
                  @mouseover="pointCell(entry.item.id, $event)"
                >
                  <!-- The kit tooltip rather than the browser's own `title`, on
                       the row under the pointer only (pointedRow). -->
                  <AppTooltip
                    v-if="
                      pointedRow === row.id &&
                        pointedOverlay !== entry.item.id &&
                        cellTitle(entry.item) !== undefined
                    "
                  >
                    {{ cellTitle(entry.item) }}
                  </AppTooltip>
                  <span
                    class="data-grid__value"
                    :class="{
                      'data-grid__null': presentCell(entry.item).tone === 'null',
                      'data-grid__monospace': presentCell(entry.item).monospace === true,
                    }"
                  >{{ presentCell(entry.item).text }}</span>
                  <span class="data-grid__overlay">
                    <slot
                      name="cell-overlay"
                      :row="row.original"
                      :column="sourceOf(entry.item.column.id)!"
                      :value="cellValue(entry.item)"
                      :visible-columns="visibleColumns"
                    />
                  </span>
                </td>
              </template>
            </tr>
            <tr
              v-if="rowRange.after > 0"
              class="data-grid__spacer"
              aria-hidden="true"
            >
              <td
                :colspan="drawnCellCount"
                :style="{ height: `${rowRange.after}px` }"
              />
            </tr>
            <slot
              name="after-rows"
              :visible-columns="visibleColumnsForSlot"
              :next-row-number="offset + rows.length + 1"
              :column-window="drawnColumns"
            />
          </tbody>
        </table>
      </RenderScope>
      <AppEmptyState
        v-if="!loading && rows.length === 0 && emptyText"
        class="data-grid__state"
        :text="emptyText"
        data-testid="grid-empty"
      />
    </div>

    <div
      class="data-grid__pager"
      data-testid="grid-pager"
    >
      <slot name="pager-note" />
      <div class="data-grid__pager-start">
        <slot name="pager-start" />
      </div>
      <!-- Beside the range it changes and the arrows that walk it, rather than
           alone at the far end of the command row: how many rows a page holds
           is a fact about paging. -->
      <AppSelect
        :model-value="pageSize"
        :options="pageSizeOptions"
        :label="t('grid.pager.per_page')"
        compact
        class="data-grid__page-size"
        data-testid="grid-page-size"
        @update:model-value="selectPageSize"
      />
      <span data-testid="grid-page-range">{{ range }}</span>
      <AppIconButton
        :icon="appIcons.chevronLeft"
        :tooltip="t('grid.pager.previous')"
        :disable="page === 0"
        data-testid="grid-prev"
        @click="emit('turn-page', -1)"
      />
      <AppIconButton
        :icon="appIcons.chevronRight"
        :tooltip="t('grid.pager.next')"
        :disable="!hasMore"
        data-testid="grid-next"
        @click="emit('turn-page', 1)"
      />
    </div>

    <CellValueDialog
      v-if="viewer !== null"
      :model-value="true"
      :column-name="viewer.columnName"
      :column-type="viewer.columnType"
      :value="viewer.value"
      :detected-date-time-kind="viewer.detectedDateTimeKind"
      @update:model-value="viewer = null"
    />

    <slot name="after-grid" />
  </div>
</template>

<style scoped>
.data-grid {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-height: 0;
  color: inherit;
  /* Keep cells on the same surface as sticky headings, including in windows. */
  background: var(--dp-surface);
}

.data-grid__scroll {
  position: relative;
  flex: 1;
  min-height: 0;
  overflow: auto;
  outline: none;
}

.data-grid__state {
  margin: var(--dp-space-3);
}

.data-grid__error {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--dp-space-3);
}

.data-grid__error-actions {
  display: flex;
  gap: var(--dp-space-2);
}

.data-grid__skeleton {
  display: grid;
  gap: 1px;
  padding: 1px;
}

.data-grid__skeleton-row {
  height: 25px;
  background: var(--dp-surface-raised);
  opacity: var(--dp-opacity-dim);
}

/**
 * The borders belong to the cells, and the cells are not spaced apart.
 *
 * The trap: with `border-collapse: collapse` they belong to the table
 * instead, so they stay where the table is while a stuck cell travels and the
 * cell's own opaque background covers the ones painted under it — a pinned
 * column had no edge at all, and the heading lost the line under it as soon as
 * the rows were scrolled. Painted back on as inset shadows, every one of those
 * lines was then drawn twice: a collapsed border sits astride the line between
 * two cells and an inset shadow sits inside one of them, half a pixel apart.
 * Separated, each cell draws its own edges once and carries them where it
 * goes; only the right and the bottom, so two neighbours still show one line.
 */
.data-grid__table {
  /* Intrinsic table sizing otherwise overrides a dragged width with its content. */
  table-layout: fixed;
  border-collapse: separate;
  border-spacing: 0;
  /* What a column stuck to the left is lifted over the rest by. */
  --grid-pinned-lift: 2px 0 3px var(--dp-shadow-soft);
}

.data-grid__table th,
.data-grid__table td {
  position: relative;
  box-sizing: border-box;
  min-width: 0;
  max-width: none;
  padding: var(--dp-space-half) var(--dp-space-2);
  border-inline-end: 1px solid var(--dp-border-faint);
  border-bottom: 1px solid var(--dp-border-faint);
  text-align: start;
  white-space: nowrap;
  line-height: var(--dp-line-height);
}

/* The names stay while their own rows slide under them, the way the first
   column stays while the rest of a row slides past it. Sticky against
   `.data-grid__scroll`, which is the box that scrolls, and above a pinned
   column: both are stuck, and a row that went over the names would take the
   only thing saying what its values are. */
.data-grid__table thead th {
  position: sticky;
  inset-block-start: 0;
  z-index: var(--dp-layer-sticky-heading);
}

/* The commands of a column are compact and quiet until the pointer is over its
   head (D185). Three 32px buttons with 24px icons took 96px of every head, and
   a column of 145px showed "na…" for "name". */
.data-grid__table th {
  --grid-header-actions-width: 48px;
  height: var(--dp-toolbar-height);
  background: var(--dp-surface);
  color: var(--dp-text);
}

.data-grid__table th.data-grid__sortable {
  --grid-header-actions-width: 68px;
}
.data-grid__table th.data-grid__sortable.data-grid__sorted {
  --grid-header-actions-width: 80px;
}

.data-grid__pinned {
  position: sticky !important;
  z-index: var(--dp-layer-sticky);
  background: var(--dp-surface);
  box-shadow: var(--grid-pinned-lift);
}

/* A pinned row's cells are data cells drawn in the heading: one line at text
   weight, not a heading's height and weight. */
.data-grid__table thead th.data-grid__pinned-row-cell {
  height: auto;
  font-weight: 400;
}

/* What stands in for the rows and columns that are not drawn: room, with no
   edges of its own to draw. */
.data-grid__table .data-grid__gap,
.data-grid__table .data-grid__spacer > td {
  padding: 0;
  border: 0;
}

.data-grid__resize {
  position: absolute;
  inset-block: 0;
  inset-inline-end: 0;
  width: 6px;
  /* Not col-resize: see WorkspaceSeparator. */
  cursor: ew-resize;
  touch-action: none;
  user-select: none;
}

.data-grid__resize:hover {
  background: var(--dp-separator-active);
}

.data-grid__row-extra {
  position: absolute;
  inset-inline-start: var(--grid-row-action-center, 50%);
  inset-block-end: calc(100% - var(--dp-space-1));
  transform: translateX(-50%);
  display: inline-flex;
  align-items: center;
  gap: var(--dp-space-half);
  padding: var(--dp-space-half);
  border: 1px solid var(--dp-border-faint);
  border-radius: var(--dp-radius-panel);
  background: var(--dp-surface-raised);
  box-shadow: 0 2px 8px var(--dp-shadow-soft);
  white-space: nowrap;
}

.data-grid__row-extra:empty {
  display: none;
}

.data-grid__row-extra::after {
  content: "";
  position: absolute;
  inset-inline-start: 50%;
  inset-block-end: calc(-1 * var(--dp-space-1));
  width: var(--dp-space-2);
  height: var(--dp-space-2);
  background: var(--dp-surface-raised);
  border-inline-end: 1px solid var(--dp-border-faint);
  border-block-end: 1px solid var(--dp-border-faint);
  transform: translateX(-50%) rotate(45deg);
  pointer-events: none;
}

/* The plate overlaps its row so the pointer can reach it. */
.data-grid__table .data-grid__selector:has(.data-grid__row-extra) {
  z-index: var(--dp-layer-overlay);
}

.data-grid__pinned-row-mark {
  position: absolute;
  inset-inline-end: var(--dp-space-1);
  inset-block-start: 50%;
  transform: translateY(-50%);
  display: inline-flex;
}

.data-grid__selector {
  width: 72px;
  min-width: 72px !important;
  max-width: 72px !important;
  text-align: center !important;
  background: var(--dp-surface);
  position: sticky !important;
  inset-inline-start: 0;
  z-index: var(--dp-layer-sticky);
  /* The one cell with a line on its left: nothing is drawn to the left of it
     to own that edge. */
  border-inline-start: 1px solid var(--dp-border-faint);
}

/* The two corners: the selector and any pinned column's name are stuck in
   both directions at once, and belong over everything that is stuck in one. */
.data-grid__table thead .data-grid__selector,
.data-grid__table thead .data-grid__pinned {
  z-index: var(--dp-layer-sticky-corner);
}

.data-grid__column-name {
  display: block;
  max-width: max(0px, calc(100% - var(--grid-header-actions-width)));
  padding: 0;
  border: 0;
  overflow: hidden;
  background: transparent;
  color: inherit;
  font: inherit;
  font-weight: inherit;
  text-overflow: ellipsis;
  cursor: pointer;
}

.data-grid__column-actions {
  position: absolute;
  inset-block-start: 50%;
  transform: translateY(-50%);
  inset-inline-end: 6px;
  display: flex;
  align-items: center;
  max-width: calc(100% - 12px);
  overflow: hidden;
}

.data-grid__column-actions :deep(.q-btn) {
  color: var(--dp-text-faint);
}
/* An active pin is exempt: this rule outranks pin--active below (more
   classes), so a pin pressed under the pointer stayed muted until the
   pointer or focus left the heading. */
.data-grid__table th:is(:hover, :focus-within) .data-grid__column-actions :deep(.q-btn:not(.data-grid__pin--active)),
.data-grid__column-actions :deep(.q-btn[data-direction="asc"]),
.data-grid__column-actions :deep(.q-btn[data-direction="desc"]) {
  color: var(--dp-text-muted);
}

.data-grid__column-actions :deep(.q-btn.data-grid__pin--active),
.data-grid__pin--active {
  color: var(--dp-link);
}

.data-grid__sort-priority {
  min-width: 12px;
  color: var(--dp-text-muted);
  font-size: var(--dp-font-size-xs);
  text-align: center;
}

.data-grid__row-selector {
  display: block;
  box-sizing: border-box;
  width: 100%;
  padding: var(--dp-space-half) var(--dp-space-2);
  border: 0;
  background: transparent;
  color: var(--dp-text-muted);
  font: inherit;
  cursor: pointer;
}

.data-grid__table :is(td, th.data-grid__pinned-row-cell).data-grid__selector {
  padding: 0;
}

.data-grid__pinned-row-cell .data-grid__row-selector {
  padding-inline-start: 0;
  padding-inline-end: var(--dp-space-5);
}

.data-grid__pinned-row-cell {
  --grid-row-action-center: calc(50% - var(--dp-space-3));
}

.data-grid__selected {
  box-shadow: inset 0 0 0 2px var(--dp-focus-border);
}

/* Where a dragged column or row block would land, and what is being carried. */
.data-grid--dragging {
  user-select: none;
}
.data-grid__table th.data-grid__drop-before {
  box-shadow: inset 2px 0 0 var(--dp-link);
}
.data-grid__table th.data-grid__drop-after {
  box-shadow: inset -2px 0 0 var(--dp-link);
}
.data-grid__row--drop-before > td {
  box-shadow: inset 0 2px 0 0 var(--dp-link);
}
.data-grid__row--drop-after > td {
  box-shadow: inset 0 -2px 0 0 var(--dp-link);
}
.data-grid__drag-source {
  opacity: var(--dp-opacity-faint);
}

.data-grid__editable {
  cursor: cell;
}

/* A box of its own would move the overlay's positioning off the cell. */
.data-grid__overlay {
  display: contents;
}

.data-grid__value {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
}

.data-grid__null {
  color: var(--dp-text-muted);
  font-style: italic;
}

.data-grid__monospace {
  font-family: var(--dp-font-mono);
  font-size: var(--dp-font-size-mono);
}

.data-grid__pager {
  display: flex;
  flex: none;
  min-height: var(--dp-toolbar-height);
  align-items: center;
  justify-content: flex-end;
  gap: var(--dp-space-1);
  color: var(--dp-text-muted);
}
/* The far end of the same row: what is about the whole page reads from the
   left, and the pager keeps the right where it has always been. */
/* Its name stands beside the value now (D185), and needs room of its own:
   as wide as the name in the language shown, which 140px cut to "1…". */
.data-grid__page-size {
  width: max-content;
  min-width: 140px;
  flex: none;
}

.data-grid__pager-start {
  flex: 1;
  min-width: 0;
  margin-inline-end: auto;
}
</style>
