<script setup lang="ts">
import { ref, watch } from "vue"

import { useCopiesWindow } from "@/features/copies/copies"
import { t } from "@/shared/i18n"
import { AppButton, AppTooltip, appIcons } from "@/shared/ui"

/** The rail button that opens and closes the copy history (D460). */
withDefaults(defineProps<{ iconOnly?: boolean }>(), { iconOnly: false })

const window = useCopiesWindow()

// A copy the server kept flashes the button once. The class comes off and goes
// back on a frame later, because re-adding a class that is already there does
// not restart its animation, and two quick copies would flash once.
const flashing = ref(false)
watch(window.recorded, () => {
  flashing.value = false
  requestAnimationFrame(() => {
    flashing.value = true
  })
})
</script>

<template>
  <!-- The tooltip hangs off this rather than off the button, as the other
       commands on the rails do. -->
  <span
    class="copies-command"
    :class="{ 'copies-command--flash': flashing }"
    @animationend="flashing = false"
  >
    <AppButton
      :variant="window.open.value ? 'chosen' : 'quiet'"
      size="sm"
      :icon="appIcons.contentPaste"
      :label="t('copies.command.label')"
      :icon-only="iconOnly"
      :aria-pressed="window.open.value"
      data-testid="command-copies"
      @click="window.toggle()"
    />
    <AppTooltip>{{ t('copies.command.tooltip') }}</AppTooltip>
  </span>
</template>

<style scoped>
.copies-command {
  display: flex;
  align-items: center;
  border-radius: var(--dp-radius-control);
}
.copies-command--flash {
  animation: copies-command-flash 0.6s ease-out;
}
@keyframes copies-command-flash {
  0%, 25% { background: var(--dp-selected); box-shadow: inset 0 0 0 1px var(--dp-selected-edge); }
  100% { background: transparent; box-shadow: inset 0 0 0 1px transparent; }
}
@media (prefers-reduced-motion: reduce) {
  .copies-command--flash { animation: none; }
}
</style>
