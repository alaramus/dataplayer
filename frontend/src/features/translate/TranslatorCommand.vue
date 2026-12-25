<script setup lang="ts">
import { t } from "@/shared/i18n"
import { AppButton, AppTooltip, appIcons } from "@/shared/ui"

import { useTranslatorWindow } from "./windows"

/** The rail button that opens and closes the translator (D556). */
withDefaults(defineProps<{ iconOnly?: boolean }>(), { iconOnly: false })

const window = useTranslatorWindow()
</script>

<template>
  <!-- The tooltip hangs off this rather than off the button, as the other
       commands on the rails do. -->
  <span class="translator-command">
    <AppButton
      :variant="window.open.value ? 'chosen' : 'quiet'"
      size="sm"
      :icon="appIcons.translate"
      :label="t('translate.command.label')"
      :icon-only="iconOnly"
      :aria-pressed="window.open.value"
      data-testid="command-translator"
      @click="window.toggle()"
    />
    <AppTooltip>{{ t('translate.command.tooltip') }}</AppTooltip>
  </span>
</template>

<style scoped>
.translator-command {
  display: flex;
  align-items: center;
  border-radius: var(--dp-radius-control);
}
</style>
