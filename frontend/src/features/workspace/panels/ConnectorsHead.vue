<script setup lang="ts">
import { appIcons } from "@/shared/ui"
import { computed, nextTick, ref } from "vue"
import PanelCommands from "@/features/workspace/PanelCommands.vue"
import { useWorkspaceActions } from "@/features/workspace/state"
import { t } from "@/shared/i18n"
import { AppIconButton, AppInput } from "@/shared/ui"

/**
 * The head of the column of connections, where its tab used to be.
 *
 * The column holds nothing else and the panel can be neither closed nor
 * carried anywhere, so the tab only said "Connections". The name first and the
 * commands after it, as every other head of a list has them — Dashboards,
 * Pipelines — with re-reading the list at the end, where every panel keeps
 * what it offers about itself (D112). The rail of a collapsed column keeps
 * the commands without the name.
 *
 * Pipelines stands on the same list and draws this same head over it, filter
 * included, so switching between the two spaces changes nothing on that card.
 * The gear is the one command about the list itself rather than a connection:
 * it slides the list's own settings out above the rows.
 */
const workspace = useWorkspaceActions()
const head = ref<HTMLElement | null>(null)

async function openFilter() {
  workspace.connectorFilterOpen.value = true
  await nextTick()
  head.value?.querySelector("input")?.focus()
}

function closeFilter() {
  workspace.connectorNameFilter.value = ""
  workspace.connectorFilterOpen.value = false
}

// The gear shows a list that is not drawn the plain way even with its strip
// shut: a list shortened or grouped by a setting nobody can see reads as
// connections going missing.
const settingsApplied = computed(
  () =>
    workspace.connectorListSettings.value.onlyActive ||
    workspace.connectorListSettings.value.groupByType
)

function toggleSettings() {
  workspace.connectorSettingsOpen.value = !workspace.connectorSettingsOpen.value
}
</script>

<template>
  <div
    ref="head"
    class="connectors-head"
    role="toolbar"
    :aria-label="t('workspace.connectors.title')"
    data-testid="connectors-head"
    @keydown.esc.stop="closeFilter"
  >
    <template v-if="workspace.connectorFilterOpen.value">
      <AppInput
        :model-value="workspace.connectorNameFilter.value"
        class="connectors-head__filter"
        :placeholder="t('workspace.connectors.filter')"
        :aria-label="t('workspace.connectors.filter_by_name')"
        autocomplete="off"
        compact
        data-testid="connectors-name-filter"
        @update:model-value="workspace.connectorNameFilter.value = $event"
      />
      <AppIconButton
        :icon="appIcons.close"
        :tooltip="t('workspace.connectors.close_filter')"
        data-testid="connectors-filter-close"
        @click="closeFilter"
      />
    </template>
    <template v-else>
      <span
        class="connectors-head__title"
        :title="t('workspace.connectors.title')"
      >{{ t('workspace.connectors.title') }}</span>
      <AppIconButton
        :icon="appIcons.add"
        :tooltip="t('workspace.connectors.new')"
        data-testid="add-connector"
        @click="workspace.editConnector(null)"
      />
      <AppIconButton
        :icon="appIcons.search"
        :tooltip="t('workspace.connectors.filter_by_name')"
        data-testid="connectors-filter-open"
        @click="openFilter"
      />
      <!-- The list's own view, not a connection's: its strip stands above
           the list (ConnectorsSettings), and the gear stays lit while a
           setting in it is not the plain way. Its pointerdown is stopped
           here, so the strip's press-outside-to-close does not undo the
           toggle this press is about to make. -->
      <AppIconButton
        :icon="appIcons.settings"
        :tooltip="t('workspace.connectors.settings')"
        :active="settingsApplied"
        :aria-expanded="workspace.connectorSettingsOpen.value"
        data-testid="connectors-settings-open"
        @pointerdown.stop
        @click="toggleSettings"
      />
      <span class="connectors-head__commands">
        <PanelCommands panel-id="connectors" />
      </span>
    </template>
  </div>
</template>

<style scoped>
.connectors-head {
  display: flex;
  align-items: center;
}
.connectors-head__filter {
  flex: 1;
  min-width: 0;
  margin-inline-end: var(--dp-space-1);
  --dp-field-height: calc(var(--dp-tab-strip-height) - 1px);
}
/* Takes the room left and shortens with an ellipsis like every other head,
   so the name stays readable however narrow the column is. */
.connectors-head__title {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-weight: 500;
  margin-inline-end: var(--dp-space-half);
}
.connectors-head__commands {
  display: flex;
  align-items: center;
  gap: var(--dp-space-half);
}
</style>
