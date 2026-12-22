<script setup lang="ts">
import { computed } from "vue"

import { t } from "@/shared/i18n"
import { AppButton, AppTooltip, appIcons } from "@/shared/ui"
import { useWindowManager } from "@/shared/windows"

import NotesPreview from "./NotesPreview.vue"

const windows = useWindowManager()
const id = "personal-notes"
const open = computed(() => windows.isOpen(id))

function showNotes() {
  windows.open({
    id,
    look: { title: t("notes.label"), icon: appIcons.notes },
    size: { width: 900, height: 620 },
    minSize: { width: 600, height: 360 },
    sizing: "stable",
    component: NotesPreview,
  })
}
</script>

<template>
  <span class="notes-command">
    <AppButton
      :variant="open ? 'chosen' : 'quiet'"
      size="sm"
      :icon="appIcons.notes"
      :label="t('notes.label')"
      icon-only
      :aria-pressed="open"
      data-testid="command-notes"
      @click="showNotes"
    />
    <AppTooltip>{{ t("notes.label") }}</AppTooltip>
  </span>
</template>

<style scoped>
.notes-command {
  display: flex;
  align-items: center;
}
</style>
