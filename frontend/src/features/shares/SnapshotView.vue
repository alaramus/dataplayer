<script setup lang="ts">
import { ref } from "vue"
import { useRouter } from "vue-router"

import type { ShareSnapshotTarget } from "@/client"
import TabularGrid from "@/features/grid/TabularGrid.vue"
import type { ColumnLayoutState } from "@/features/grid/columnLayout"
import { t } from "@/shared/i18n"
import { formatDateTime } from "@/shared/i18n/format"
import { AppButton } from "@/shared/ui"

import { snapshotGrid } from "./snapshot"

/**
 * A snapshot link's page: the rows the sender captured, and nothing else (D552).
 *
 * It never asks the source anything — there is no connector or node id in
 * the answer to ask with — so the tabular presentation is fed from the
 * capture itself and its layout may be adjusted locally, on the copy only.
 */
const props = defineProps<{
  resolved: ShareSnapshotTarget
}>()
const router = useRouter()
const grid = snapshotGrid(props.resolved)
const layout = ref<ColumnLayoutState>(grid.layout)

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
        <p class="snapshot-page__meta">
          {{ t("shares.snapshot.from", { person: resolved.shared_by }) }}
          ·
          <time
            :datetime="resolved.snapshot.captured_at"
            data-testid="snapshot-captured-at"
          >
            {{ t("shares.snapshot.captured", { when: formatDateTime(resolved.snapshot.captured_at) }) }}
          </time>
        </p>
      </div>
      <AppButton
        variant="quiet"
        :label="t('shares.landing.to_workspace')"
        data-testid="snapshot-to-workspace"
        @click="toWorkspace"
      />
    </header>

    <p class="snapshot-page__note">
      {{ t("shares.snapshot.note") }}
    </p>

    <div class="snapshot-page__grid">
      <TabularGrid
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
      />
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
.snapshot-page__meta {
  margin: var(--dp-space-1) 0 0;
  color: var(--dp-text-muted);
  font-size: var(--dp-font-size-sm);
}
.snapshot-page__note {
  margin: 0;
  color: var(--dp-text-muted);
  font-size: var(--dp-font-size-sm);
}
.snapshot-page__grid {
  flex: 1;
  min-height: 0;
  overflow: hidden;
  border-radius: var(--dp-radius-panel);
  background: var(--dp-surface);
}
</style>
