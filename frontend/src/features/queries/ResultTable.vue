<script setup lang="ts">
import { appIcons } from "@/shared/ui"
import { computed, ref, watch } from "vue"

import type { FetchColumn, ResultColumn, Sort } from "@/client"
import ChartView from "@/features/charts/ChartView.vue"
import JsonTreeNode from "@/features/content/JsonTreeNode.vue"
import DownloadDialog from "@/features/grid/DownloadDialog.vue"
import TabularGrid from "@/features/grid/TabularGrid.vue"
import { defaultColumnLayout } from "@/features/grid/columnLayout"
import type { ColumnLayoutState } from "@/features/grid/columnLayout"
import {
  FORMAT_EXTENSIONS,
  saveBrowserDownload,
  filenameFromDisposition,
} from "@/features/grid/download"
import type {
  DownloadDestination,
  DownloadFormat,
  DownloadScope,
} from "@/features/grid/download"
import type { TabularColumn, TabularVisibleColumn } from "@/features/grid/tabular"
import { GRID_COMMANDS, NOT_IN_A_RESULT, tipOf } from "@/features/grid/toolbar"
import type { Filter, GridRow, PageSize } from "@/features/grid/types"
import { useDownloadResult, useKeepResult, useResultPage } from "@/features/queries/runs"
import { messageOf } from "@/shared/api/errors"
import { t } from "@/shared/i18n"
import { AppIconButton, useToast } from "@/shared/ui"

/**
 * One captured result, read as a table (D64).
 *
 * The controlled tabular surface of D24 with a different controller behind it:
 * a query result has no update, insert, delete, reference, structure or import
 * command, because an arbitrary projection has no row identity to act on. What
 * it does have is paging, filtering and ordering — over the snapshot, which
 * the empty state and the download both say.
 *
 * The commands it lacks are drawn greyed with their reason rather than left
 * out, so the row has the grid's shape and no group of it stands empty.
 */

const props = withDefaults(
  defineProps<{
    resultId: string
    title?: string
    /** Whether this result came from the run before the one now going. */
    stale?: boolean
  }>(),
  { title: "result", stale: false }
)

const toast = useToast()
const charting = ref(false)
const page = ref(0)
const pageSize = ref<PageSize>(100)
const filters = ref<Filter[]>([])
const sort = ref<Sort[]>([])
const layout = ref<ColumnLayoutState | null>(null)

const request = computed(() => ({
  view: { filters: filters.value, sort: sort.value },
  offset: page.value * pageSize.value,
  limit: pageSize.value,
}))
const snapshot = useResultPage(() => props.resultId, request)
const download = useDownloadResult()
const keep = useKeepResult()
const writingOut = computed(() => download.isPending.value || keep.isPending.value)
const downloadOpen = ref(false)
const downloadColumns = ref<TabularVisibleColumn[]>([])

defineExpose({ reload: async () => void (await snapshot.refetch()) })

const columns = computed<TabularColumn[]>(() =>
  (snapshot.data.value?.columns ?? []).map(tabularColumnOf)
)
const rows = computed<GridRow[]>(() =>
  (snapshot.data.value?.rows ?? []).map((values, index) => ({
    id: String(page.value * pageSize.value + index),
    values,
  }))
)
const total = computed(() => snapshot.data.value?.total_rows ?? 0)
// A MongoDB command or plan answers with one document, drawn as a tree with
// the viewer the catalog uses (D295, D296): it has no rows to page or filter.
const answer = computed(() => snapshot.data.value?.document ?? null)
const hasMore = computed(() => (page.value + 1) * pageSize.value < total.value)
const error = computed(() =>
  snapshot.isError.value
    ? messageOf(snapshot.error.value, t("queries.result.unavailable"))
    : ""
)

/**
 * Every operator, because filtering happens over rows already read.
 *
 * A relation's column offers what its source can do with it; a snapshot's
 * offers what this application can do with text it is holding.
 */
function tabularColumnOf(column: ResultColumn): TabularColumn {
  return {
    id: column.id,
    label: column.name,
    type: column.type,
    sortable: true,
    filter_operators: [
      "eq",
      "ne",
      "gt",
      "gte",
      "lt",
      "lte",
      "contains",
      "starts_with",
      "in",
      "is_null",
      "is_not_null",
    ],
  }
}

// A layout belongs to the shape of the result: reconciled by its positional
// ids, so a second run of the same query keeps the columns where they were.
// Declared before the watcher, which runs immediately and would otherwise
// read it before it exists.
let layoutSignature = ""
watch(
  columns,
  (found) => {
    const signature = found.map((column) => column.id).join(" ")
    if (layout.value === null || layoutSignature !== signature) {
      layoutSignature = signature
      layout.value = defaultColumnLayout(found)
    }
  },
  { immediate: true }
)

function turnPage(delta: -1 | 1) {
  page.value = Math.max(0, page.value + delta)
}

function changePageSize(size: PageSize) {
  pageSize.value = size
  page.value = 0
}

function changeFilters(next: Filter[]) {
  filters.value = next
  page.value = 0
}

function changeSort(next: Sort[]) {
  sort.value = next
  page.value = 0
}

/**
 * The page as a chart, over exactly the rows on screen (D35, D65).
 *
 * The same bounded chart the grid has: a chart of a snapshot page is the page,
 * not a second question asked of the source. A whole-result aggregate is a
 * later operation of its own.
 */
const chartColumns = computed<FetchColumn[]>(() =>
  (snapshot.data.value?.columns ?? []).map((column) => ({
    name: column.name,
    type: column.type,
  }))
)
const chartRows = computed(() => snapshot.data.value?.rows ?? [])

/** What the grid of a node offers here and a result cannot, by group. */
type Missing = keyof typeof NOT_IN_A_RESULT
const MISSING_OPEN: Missing[] = ["structure", "query", "document", "documents"]
const MISSING_OUT: Missing[] = ["share", "keep"]
const MISSING_WRITE: Missing[] = ["paste", "import", "insert", "remove"]

const pageRange = computed(() =>
  rows.value.length === 0
    ? t("queries.result.rows_none")
    : t("queries.result.rows_range", {
        from: page.value * pageSize.value + 1,
        to: page.value * pageSize.value + rows.value.length,
      })
)
const allDescription = computed(() =>
  filters.value.length === 0
    ? t("queries.result.all_rows", { n: total.value }, total.value)
    : t(
        "queries.result.filtered",
        { n: filters.value.length, total: total.value },
        filters.value.length
      )
)

function openDownload(columns: TabularVisibleColumn[]) {
  downloadColumns.value = [...columns]
  downloadOpen.value = true
}

/**
 * The table's choice, over the snapshot: a page or every captured row, to the
 * browser or into the caller's own files (D28). Written from what was
 * captured, so nothing is sent to the source again (D64).
 */
async function save(
  scope: DownloadScope,
  destination: DownloadDestination,
  format: DownloadFormat
) {
  const body = {
    scope,
    title: props.title,
    view: { filters: filters.value, sort: sort.value },
    offset: page.value * pageSize.value,
    limit: pageSize.value,
    columns: downloadColumns.value.map((column) => column.id),
    format,
  }
  try {
    if (destination === "files") {
      const kept = await keep.mutateAsync({ resultId: props.resultId, body })
      downloadOpen.value = false
      toast.success(
        t(
          "queries.result.saved_to_files",
          { n: kept.row_count, filename: kept.filename },
          kept.row_count
        )
      )
      return
    }
    const saved = await download.mutateAsync({ resultId: props.resultId, body })
    saveBrowserDownload(
      saved.blob,
      filenameFromDisposition(saved.disposition ?? "", `${props.title}${FORMAT_EXTENSIONS[format]}`)
    )
    downloadOpen.value = false
    toast.success(
      scope === "all" ? t("queries.result.downloaded_all") : t("queries.result.downloaded_page")
    )
  } catch (cause) {
    toast.error(messageOf(cause, t("queries.result.save_failed")))
  }
}
</script>

<template>
  <div
    v-if="answer !== null"
    class="result-table__chart"
    data-testid="result-tree"
  >
    <div class="result-table__chart-bar">
      <span class="result-table__note">{{ t("queries.result.document") }}</span>
      <span
        v-if="stale"
        class="result-table__stale"
        data-testid="result-previous"
      >{{ t("queries.result.previous") }}</span>
      <span class="result-table__chart-actions">
        <slot name="commands-end" />
      </span>
    </div>
    <div class="result-table__tree">
      <JsonTreeNode
        :value="answer"
        :open-levels="2"
        root
      />
    </div>
  </div>
  <div
    v-else-if="charting"
    class="result-table__chart"
  >
    <div class="result-table__chart-bar">
      <span class="result-table__note">
        {{
          t("queries.result.chart_note", {
            from: page * pageSize + 1,
            to: page * pageSize + chartRows.length,
            total,
          })
        }}
      </span>
      <span class="result-table__chart-actions">
        <AppIconButton
          :icon="appIcons.tableRows"
          :tooltip="t('queries.result.back_to_rows')"
          data-testid="result-chart-close"
          @click="charting = false"
        />
        <slot name="commands-end" />
      </span>
    </div>
    <ChartView
      :view-key="`result:${resultId}`"
      :columns="chartColumns"
      :rows="chartRows"
      :offset="page * pageSize"
      class="result-table__chart-body"
    />
  </div>
  <TabularGrid
    v-else-if="layout !== null"
    :columns="columns"
    :rows="rows"
    :page="page"
    :page-size="pageSize"
    :filters="filters"
    :sort="sort"
    :layout="layout"
    :has-more="hasMore"
    :loading="snapshot.isPending.value"
    :refreshing="snapshot.isFetching.value && !snapshot.isPending.value"
    :error="error"
    :show-reset="false"
    :empty-text="t('queries.result.empty')"
    pin-rows
    @update:page-size="changePageSize"
    @update:filters="changeFilters"
    @update:sort="changeSort"
    @update:layout="layout = $event"
    @turn-page="turnPage"
    @retry="snapshot.refetch()"
  >
    <template #commands-open>
      <AppIconButton
        v-for="command in MISSING_OPEN"
        :key="command"
        :icon="GRID_COMMANDS[command].icon"
        :tooltip="tipOf(GRID_COMMANDS[command].label, NOT_IN_A_RESULT[command])"
        disable
        :data-testid="`result-${command}`"
      />
      <AppIconButton
        :icon="GRID_COMMANDS.chart.icon"
        :tooltip="t('queries.result.chart')"
        data-testid="result-chart"
        @click="charting = true"
      />
    </template>

    <template #commands-out="{ visibleColumns }">
      <AppIconButton
        :icon="GRID_COMMANDS.download.icon"
        :tooltip="GRID_COMMANDS.download.label"
        :disable="writingOut || visibleColumns.length === 0"
        :loading="writingOut"
        data-testid="result-download"
        @click="openDownload(visibleColumns)"
      />
      <AppIconButton
        v-for="command in MISSING_OUT"
        :key="command"
        :icon="GRID_COMMANDS[command].icon"
        :tooltip="tipOf(GRID_COMMANDS[command].label, NOT_IN_A_RESULT[command])"
        disable
        :data-testid="`result-${command}`"
      />
    </template>

    <template #commands-write>
      <AppIconButton
        v-for="command in MISSING_WRITE"
        :key="command"
        :icon="GRID_COMMANDS[command].icon"
        :tooltip="tipOf(GRID_COMMANDS[command].label, NOT_IN_A_RESULT[command])"
        disable
        :data-testid="`result-${command}`"
      />
    </template>

    <template #commands-tab>
      <AppIconButton
        :icon="GRID_COMMANDS.refresh.icon"
        :tooltip="tipOf(GRID_COMMANDS.refresh.label, NOT_IN_A_RESULT.refresh)"
        disable
        data-testid="result-refresh"
      />
      <slot name="commands-end" />
    </template>

    <template #after-grid>
      <!-- The table's own window, so a result asks the same question a table
           does; only what "all" means is said in its own words. -->
      <DownloadDialog
        v-if="downloadOpen"
        :model-value="true"
        :page-range="pageRange"
        :column-count="downloadColumns.length"
        :filter-count="filters.length"
        :all-supported="true"
        :all-description="allDescription"
        :running="writingOut"
        @run="save"
        @update:model-value="downloadOpen = false"
      />
    </template>

    <!-- Beside the range rather than among the commands: neither of these is
         something to press, and both are about how much of the result is
         being looked at. -->
    <template #pager-start>
      <span
        v-if="stale"
        class="result-table__stale"
        data-testid="result-previous"
      >{{ t("queries.result.previous") }}</span>
      <span
        v-if="snapshot.data.value?.truncated"
        class="result-table__truncated"
        data-testid="result-truncated"
      >{{ t("queries.result.capped", { n: total }, total) }}</span>
    </template>
  </TabularGrid>
</template>

<style scoped>
.result-table__chart {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-height: 0;
}
.result-table__chart-bar {
  flex: none;
  display: flex;
  align-items: center;
  gap: var(--dp-space-2);
  padding: var(--dp-space-half) var(--dp-space-1);
  border-bottom: 1px solid var(--dp-border-faint);
}
/* The commands as one group at the right edge, as the grid's own row holds
   them: spread between the note and the edge, each button stood alone. */
.result-table__chart-actions {
  display: flex;
  align-items: center;
  gap: var(--dp-space-half);
  margin-inline-start: auto;
}
.result-table__chart-body {
  flex: 1;
  min-height: 0;
}
.result-table__tree {
  flex: 1;
  min-height: 0;
  overflow: auto;
  padding: var(--dp-space-2);
}
.result-table__note {
  padding-inline: var(--dp-space-2);
  color: var(--dp-text-muted);
  font-size: var(--dp-font-size-xs);
}
.result-table__stale,
.result-table__truncated {
  align-self: center;
  padding-inline: var(--dp-space-2);
  color: var(--dp-text-muted);
  font-size: var(--dp-font-size-xs);
  white-space: nowrap;
}
.result-table__stale {
  color: var(--dp-tone-warning-text);
}
</style>
