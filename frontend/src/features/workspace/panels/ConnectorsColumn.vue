<script setup lang="ts">
import { computed } from "vue"

import type { ConnectorPublic } from "@/client"
import ConnectorList from "@/features/connectors/ConnectorList.vue"
import { describeState } from "@/features/connectors/connectorState"
import { shownConnectors } from "@/features/connectors/connectorListSettings"
import { useAdapterTypes } from "@/features/connectors/api"
import ConnectorsSettings from "@/features/workspace/panels/ConnectorsSettings.vue"
import { useWorkspaceActions } from "@/features/workspace/state"
import { useConnectorChecksStore } from "@/stores/connectorChecks"

/**
 * The column of connections, drawn once for both spaces that show it.
 *
 * Data's first column and the Pipelines rail are the same card — its head
 * above (ConnectorsHead), the list's own settings laid over the first rows,
 * and the list under the name filter and those settings — so switching
 * spaces changes nothing on it. The one thing a space decides is what
 * opening a connection means here: its catalog in Data, a place on the
 * canvas in Pipelines, handed in as `open`.
 */
const props = defineProps<{
  rows: ConnectorPublic[]
  loading: boolean
  /** Said when the name filter or the settings leave the list empty. */
  noMatchingText: string
  /** What a row is carried as when dragged (Pipelines); Data's rows are not. */
  dragType?: string
}>()

const emit = defineEmits<{
  open: [connector: ConnectorPublic]
}>()

const workspace = useWorkspaceActions()
const adapterTypes = useAdapterTypes()
const checks = useConnectorChecksStore()

const namedRows = computed(() => {
  const query = workspace.connectorNameFilter.value.trim().toLocaleLowerCase()
  return query
    ? props.rows.filter((connector) => connector.name.toLocaleLowerCase().includes(query))
    : props.rows
})

// The panel's own settings over the name filter: inactive connections off
// the list, and a type's title over its connections when grouped. Active is
// the state the dot is drawn from, so the two cannot disagree: only a
// connection the last check answered stands — switched off, failed, or not
// checked yet is inactive, and an unchecked one joins the list when its
// first check answers.
function isActive(connector: ConnectorPublic): boolean {
  return describeState(connector.enabled, checks.reportOf(connector.id)).state === "ok"
}

const shownRows = computed(() =>
  shownConnectors(namedRows.value, workspace.connectorListSettings.value, isActive)
)
const typeTitles = computed(
  () => new Map((adapterTypes.data.value ?? []).map((type) => [type.name, type.title]))
)
</script>

<template>
  <div class="connectors-column">
    <!-- The list's own settings, laid over the first rows under the head. -->
    <ConnectorsSettings />
    <div class="connectors-column__body">
      <ConnectorList
        :rows="shownRows"
        :empty-text="shownRows.length === 0 && props.rows.length > 0 ? noMatchingText : undefined"
        :loading="loading"
        :selected-id="workspace.activeConnectorId.value"
        :open-ids="workspace.openConnectorIds.value"
        :group-by-type="workspace.connectorListSettings.value.groupByType"
        :type-titles="typeTitles"
        :drag-type="dragType"
        @open="emit('open', $event)"
        @edit="workspace.editConnector($event.id)"
      />
    </div>
  </div>
</template>

<style scoped>
.connectors-column {
  /* Anchors the settings strip, laid over the first rows. */
  position: relative;
  display: flex;
  flex-direction: column;
  flex: 1;
  min-height: 0;
}
/* The same four pixels under the head the rail of a collapsed column leaves,
   so the first icon does not move when the column is pushed aside. */
.connectors-column__body {
  flex: 1;
  min-height: 0;
  overflow: auto;
  padding-top: var(--dp-space-1);
}
</style>
