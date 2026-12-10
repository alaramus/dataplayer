<script setup lang="ts">
import { computed } from "vue"

import { useConnectors } from "@/features/connectors/api"
import ConnectorsColumn from "@/features/workspace/panels/ConnectorsColumn.vue"
import { useReloadable } from "@/features/workspace/reloadable"
import { useWorkspaceActions } from "@/features/workspace/state"
import { t } from "@/shared/i18n"

const workspace = useWorkspaceActions()
const connectors = useConnectors()

// The only panel whose whole content is one query, so re-reading it is asking
// vue-query again and nothing more.
useReloadable("connectors", async () => {
  await connectors.refetch()
})

const rows = computed(() => connectors.data.value?.data ?? [])
</script>

<template>
  <div
    class="connectors-panel"
    data-testid="connectors-panel"
  >
    <!-- Making a connection and re-reading the list stand in the head of the
         column, in place of its tab (ConnectorsHead). The column itself is
         the one Pipelines stands on (ConnectorsColumn); here opening a
         connection opens its catalog. Services used to stand above this
         list; they are a person's rather than a connection's, so they
         moved into the panel at the foot of the screen (D143). -->
    <ConnectorsColumn
      :rows="rows"
      :loading="connectors.isLoading.value"
      :no-matching-text="t('workspace.connectors.no_matching')"
      @open="workspace.openCatalog"
    />
  </div>
</template>

<style scoped>
.connectors-panel {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-height: 0;
}
</style>
