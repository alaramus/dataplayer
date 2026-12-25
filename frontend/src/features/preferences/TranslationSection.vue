<script setup lang="ts">
import { useTranslationPreferences } from "@/features/translate/preferences"
import { t } from "@/shared/i18n"
import { AppForm, AppSelect, AppSettingRow } from "@/shared/ui"

/**
 * The translator's starting languages (D556), in a section of their own:
 * what a translator window opens with, on the account like the interface
 * language (D224). A language chosen inside a window is not written here.
 */
const translation = useTranslationPreferences()
</script>

<template>
  <div class="preferences-section">
    <AppSettingRow
      :title="t('preferences.translation_source')"
      :summary="t('preferences.translation_source_summary')"
    >
      <AppForm>
        <AppSelect
          :model-value="translation.sourceChosen.value"
          :options="translation.sourceOptions.value"
          :loading="translation.saving.value"
          :aria-label="t('preferences.translation_source')"
          data-testid="preference-translation-source"
          @update:model-value="translation.chooseSource"
        />
      </AppForm>
    </AppSettingRow>
    <AppSettingRow
      :title="t('preferences.translation_target')"
      :summary="t('preferences.translation_target_summary')"
    >
      <AppForm>
        <AppSelect
          :model-value="translation.targetChosen.value"
          :options="translation.targetOptions.value"
          :loading="translation.saving.value"
          :aria-label="t('preferences.translation_target')"
          data-testid="preference-translation-target"
          @update:model-value="translation.chooseTarget"
        />
      </AppForm>
    </AppSettingRow>
  </div>
</template>

<style scoped>
.preferences-section {
  display: flex;
  flex-direction: column;
  gap: var(--dp-space-1);
}
</style>
