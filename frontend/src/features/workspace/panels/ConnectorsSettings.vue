<script setup lang="ts">
import { inject, onBeforeUnmount, onMounted } from "vue"

import { useWorkspaceActions } from "@/features/workspace/state"
import { t } from "@/shared/i18n"
import { AppToggle } from "@/shared/ui"
import { tabNamesKey } from "@/shared/workspace"

/**
 * The list of connections' own settings, in a strip the gear in its head
 * lays over the top of the list.
 *
 * Only this list's view: nothing here is saved on a connection or on the
 * account, and leaving the strip changes no connection. What it holds
 * stands beside the name filter in the workspace actions, because the
 * head that opens it and the lists that obey it — Data's column and the
 * one Pipelines stands on — are different components sharing this state.
 */
const workspace = useWorkspaceActions()
const tabNames = inject(tabNamesKey)

function setExpandedTabs(expanded: boolean) {
  if (tabNames && tabNames.expanded.value !== expanded) {
    tabNames.toggleExpanded()
  }
}

/*
 * Pressing anywhere outside the strip closes it, as the activity sheet
 * closes on a press away (D113): the press itself is not swallowed, so a
 * row pressed while the strip is out opens as it would with the strip shut.
 * The gear's own press never reaches this listener (its pointerdown is
 * stopped in the head), or closing here would be undone by its click.
 *
 * Trap: after both spaces have been shown, both columns stay mounted
 * (KeepAlive), each with this listener. Checking only this copy's own strip
 * made a press inside the other space's strip look like a press outside —
 * the menu closed before the press could reach its checkbox.
 */
function onPointerDown(event: PointerEvent) {
  if (!workspace.connectorSettingsOpen.value) return
  if (
    event.target instanceof Element &&
    event.target.closest("[data-connectors-settings]") !== null
  )
    return
  workspace.connectorSettingsOpen.value = false
}

function onKey(event: KeyboardEvent) {
  if (event.key === "Escape") workspace.connectorSettingsOpen.value = false
}

onMounted(() => {
  window.addEventListener("pointerdown", onPointerDown)
  window.addEventListener("keydown", onKey)
})
onBeforeUnmount(() => {
  window.removeEventListener("pointerdown", onPointerDown)
  window.removeEventListener("keydown", onKey)
})
</script>

<template>
  <Transition name="connectors-settings">
    <div
      v-if="workspace.connectorSettingsOpen.value"
      data-connectors-settings
      class="connectors-settings"
      role="group"
      :aria-label="t('workspace.connectors.settings')"
      data-testid="connectors-settings"
    >
      <AppToggle
        :model-value="workspace.connectorListSettings.value.onlyActive"
        :label="t('workspace.connectors.only_active')"
        data-testid="connectors-only-active"
        @update:model-value="workspace.connectorListSettings.value.onlyActive = $event"
      />
      <AppToggle
        :model-value="workspace.connectorListSettings.value.groupByType"
        :label="t('workspace.connectors.group_by_type')"
        data-testid="connectors-group-by-type"
        @update:model-value="workspace.connectorListSettings.value.groupByType = $event"
      />
      <AppToggle
        :model-value="workspace.connectorListSettings.value.showDataNetwork"
        :label="t('workspace.connectors.show_animated_background')"
        data-testid="connectors-show-data-network"
        @update:model-value="workspace.connectorListSettings.value.showDataNetwork = $event"
      />
      <AppToggle
        v-if="tabNames"
        :model-value="tabNames.expanded.value"
        :label="t('workspace.page.show_full_tab_names')"
        data-testid="workspace-expand-tabs"
        @update:model-value="setExpandedTabs"
      />
    </div>
  </Transition>
</template>

<style scoped>
.connectors-settings {
  /* Over the first rows rather than in the layout with them: opening the
     strip moves no row, and closing it puts every row back where it was.
     The column anchors it (ConnectorsColumn), so it stands under the head
     in both spaces that show that column. */
  position: absolute;
  inset-inline: 0;
  top: 0;
  z-index: var(--dp-layer-popover);
  display: flex;
  flex-direction: column;
  gap: var(--dp-space-half);
  padding: var(--dp-space-1) var(--dp-space-2) var(--dp-space-2);
  background: var(--dp-surface-raised);
  border-bottom: 1px solid var(--dp-border);
  box-shadow: 0 2px 8px var(--dp-shadow-soft);
}
/* Slides out from under the head rather than appearing under the pointer:
   the strip grows downward over the list it governs. */
.connectors-settings-enter-active,
.connectors-settings-leave-active {
  transition:
    opacity 0.15s ease,
    transform 0.15s ease;
}
.connectors-settings-enter-from,
.connectors-settings-leave-to {
  opacity: 0;
  transform: translateY(-50%);
}
@media (prefers-reduced-motion: reduce) {
  .connectors-settings-enter-active,
  .connectors-settings-leave-active {
    transition: none;
  }
}
</style>
