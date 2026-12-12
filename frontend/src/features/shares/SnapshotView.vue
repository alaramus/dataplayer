<script setup lang="ts">
import { computed, ref } from "vue"
import { useRouter } from "vue-router"

import type { FetchColumn, ShareSnapshotTarget } from "@/client"
import ChartView from "@/features/charts/ChartView.vue"
import { numericMeasureNames } from "@/features/charts/model"
import TabularGrid from "@/features/grid/TabularGrid.vue"
import type { ColumnLayoutState } from "@/features/grid/columnLayout"
import { GRID_COMMANDS, NOT_YET, tipOf } from "@/features/grid/toolbar"
import type { Unavailable } from "@/features/grid/toolbar"
import { t } from "@/shared/i18n"
import { AppButton, AppIconButton, appIcons } from "@/shared/ui"

import { snapshotGrid } from "./snapshot"

/**
 * A snapshot link's page: the rows the sender captured, and nothing else (D552).
 *
 * It never asks the source anything — there is no connector or node id in
 * the answer to ask with — so the tabular presentation is fed from the
 * capture itself and its layout may be adjusted locally, on the copy only.
 *
 * The command row is the rows tab's own, every command greyed with the one
 * reason a snapshot can give (D69): a row that hid its buttons would read
 * as broken rather than as a copy that only looks. Kept in step with
 * DataGrid's slots by hand, as FollowingPanel keeps its placeholder row.
 * The chart is the exception: it is drawn from the capture itself by the
 * same controlled view a query result uses, so it stays live here.
 */
const OPEN = ["structure", "query", "document", "documents"] as const
const OUT = ["download", "share", "keep"] as const
const WRITE = ["paste", "import", "insert", "clone", "remove"] as const
const TAB = [appIcons.autorenew, appIcons.refresh, appIcons.myLocation, appIcons.window] as const

const snapshotReason = t("shares.snapshot.unavailable")

const props = defineProps<{
  resolved: ShareSnapshotTarget
}>()
const router = useRouter()
const grid = snapshotGrid(props.resolved)
const layout = ref<ColumnLayoutState>(grid.layout)

const showChart = ref(false)
const fetchColumns = computed<FetchColumn[]>(() =>
  props.resolved.snapshot.columns.map((column) => ({ name: column.name, type: column.type })),
)
/** The columns drawn now, as the chart command of a live grid reads them. */
const chartColumns = computed<FetchColumn[]>(() =>
  fetchColumns.value.filter((column) => layout.value.columnVisibility[column.name] !== false),
)
const chartRows = computed<Array<Array<string | null>>>(() => {
  const all = props.resolved.snapshot.rows ?? []
  const indexes = chartColumns.value.map((column) =>
    fetchColumns.value.findIndex((candidate) => candidate.name === column.name),
  )
  return all.map((row) => indexes.map((index) => row[index] ?? null))
})
const chartReason = computed<Unavailable>(() => {
  if (chartColumns.value.length === 0) return NOT_YET.noColumns
  return numericMeasureNames(chartColumns.value, chartRows.value).size === 0
    ? t("charts.no_measure")
    : null
})
const chartViewKey = `snapshot:${props.resolved.share_id}`

function toWorkspace() {
  void router.push({ name: "workspace" })
}
</script>

<template>
  <div class="snapshot-page">
    <header class="snapshot-page__head">
      <div class="snapshot-page__titles">
        <h1
          class="snapshot-page__title"
          data-testid="snapshot-title"
        >
          {{ resolved.node_label }}
          <span class="snapshot-page__connector">{{ resolved.connector_label }}</span>
        </h1>
      </div>
      <AppButton
        variant="quiet"
        :label="t('shares.landing.to_workspace')"
        data-testid="snapshot-to-workspace"
        @click="toWorkspace"
      />
    </header>

    <div class="snapshot-page__grid">
      <div
        v-if="showChart"
        class="snapshot-page__chart"
      >
        <div class="snapshot-page__chart-bar">
          <AppButton
            variant="quiet"
            size="sm"
            :label="t('shares.snapshot.back_to_table')"
            data-testid="snapshot-back-to-table"
            @click="showChart = false"
          />
        </div>
        <ChartView
          :view-key="chartViewKey"
          :columns="chartColumns"
          :rows="chartRows"
          :offset="0"
        />
      </div>
      <TabularGrid
        v-else
        :columns="grid.columns"
        :rows="grid.rows"
        :page="0"
        :page-size="grid.pageSize"
        :filters="grid.filters"
        :sort="grid.sort"
        :layout="layout"
        :has-more="false"
        :show-reset="false"
        @update:layout="layout = $event"
      >
        <template #commands-open>
          <AppIconButton
            v-for="command in OPEN"
            :key="command"
            :icon="GRID_COMMANDS[command].icon"
            :tooltip="tipOf(GRID_COMMANDS[command].label, snapshotReason)"
            disable
          />
          <AppIconButton
            :icon="GRID_COMMANDS.chart.icon"
            :tooltip="tipOf(GRID_COMMANDS.chart.label, chartReason)"
            :disable="chartReason !== null"
            data-testid="snapshot-chart"
            @click="showChart = true"
          />
        </template>
        <template #commands-out>
          <AppIconButton
            v-for="command in OUT"
            :key="command"
            :icon="GRID_COMMANDS[command].icon"
            :tooltip="tipOf(GRID_COMMANDS[command].label, snapshotReason)"
            disable
          />
        </template>
        <template #commands-write>
          <AppIconButton
            v-for="command in WRITE"
            :key="command"
            :icon="GRID_COMMANDS[command].icon"
            :tooltip="tipOf(GRID_COMMANDS[command].label, snapshotReason)"
            disable
          />
        </template>
        <template #commands-tab>
          <AppIconButton
            v-for="icon in TAB"
            :key="icon"
            :icon="icon"
            :tooltip="snapshotReason"
            disable
          />
        </template>
      </TabularGrid>
    </div>
  </div>
</template>

<style scoped>
.snapshot-page {
  display: flex;
  flex-direction: column;
  gap: var(--dp-space-3);
  min-height: 100dvh;
  padding: var(--dp-space-4);
  background: var(--dp-chrome-raised);
  box-sizing: border-box;
}
.snapshot-page__head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--dp-space-4);
}
.snapshot-page__titles {
  min-width: 0;
}
.snapshot-page__title {
  margin: 0;
  font-size: var(--dp-font-size-page);
  line-height: var(--dp-line-height-page);
  overflow-wrap: anywhere;
}
.snapshot-page__connector {
  color: var(--dp-text-muted);
  font-size: var(--dp-font-size);
}
.snapshot-page__grid {
  flex: 1;
  min-height: 0;
  overflow: hidden;
  border-radius: var(--dp-radius-panel);
  background: var(--dp-surface);
}
.snapshot-page__chart {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-height: 0;
}
.snapshot-page__chart-bar {
  display: flex;
  flex: none;
  align-items: center;
  padding: var(--dp-space-1) var(--dp-space-2);
  border-bottom: 1px solid var(--dp-border);
}
</style>
