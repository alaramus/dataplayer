<script setup lang="ts">
import { GRID_COMMANDS } from "@/features/grid/toolbar"
import { loadPageSize } from "@/features/grid/persist"
import TabularGrid from "@/features/grid/TabularGrid.vue"
import { t } from "@/shared/i18n"
import { AppIconButton, appIcons } from "@/shared/ui"

/**
 * What a followed reference's tab shows until the source has said which rows
 * the key leads to: the table it will be, its rows still to come and every
 * command greyed. The rows tab then opens in its place looking the same, so
 * the wait reads as one (D537).
 *
 * The commands are the rows tab's own, in its order: its row never hides one
 * (D69), so it can be drawn before anything is known about the source. Kept
 * in step with DataGrid's slots and RowsPanel's tab commands by hand — a
 * command added there and not here shows as a button appearing on arrival.
 */
const OPEN = ["structure", "query", "document", "documents", "chart"] as const
const OUT = ["download", "share", "keep"] as const
const WRITE = ["paste", "import", "insert", "clone", "remove"] as const
const TAB = [appIcons.autorenew, appIcons.refresh, appIcons.myLocation, appIcons.window] as const

const opening = t("grid.references.opening")
const NO_LAYOUT = { columnOrder: [], columnVisibility: {}, columnSizing: {}, pinnedLeft: [], pinnedRows: [] }
</script>

<template>
  <div
    class="following-panel"
    data-testid="following-panel"
  >
    <TabularGrid
      :columns="[]"
      :rows="[]"
      :page="0"
      :page-size="loadPageSize()"
      :filters="[]"
      :sort="[]"
      :layout="NO_LAYOUT"
      loading
      :show-reset="false"
    >
      <template #commands-open>
        <AppIconButton
          v-for="command in OPEN"
          :key="command"
          :icon="GRID_COMMANDS[command].icon"
          :tooltip="opening"
          disable
        />
      </template>
      <template #commands-out>
        <AppIconButton
          v-for="command in OUT"
          :key="command"
          :icon="GRID_COMMANDS[command].icon"
          :tooltip="opening"
          disable
        />
      </template>
      <template #commands-write>
        <AppIconButton
          v-for="command in WRITE"
          :key="command"
          :icon="GRID_COMMANDS[command].icon"
          :tooltip="opening"
          disable
        />
      </template>
      <template #commands-tab>
        <AppIconButton
          v-for="icon in TAB"
          :key="icon"
          :icon="icon"
          :tooltip="opening"
          disable
        />
      </template>
    </TabularGrid>
  </div>
</template>

<style scoped>
/* RowsPanel's box, so nothing moves when the rows tab takes this one's place. */
.following-panel {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-height: 0;
  padding: var(--dp-space-1);
}
.following-panel :deep(.data-grid__scroll) {
  margin-inline-end: calc(-1 * var(--dp-space-1));
}
</style>
