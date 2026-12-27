<script setup lang="ts">
import { computed } from "vue"

import { useMyStorage } from "@/features/preferences/api"
import { useLanguageChoice } from "@/features/preferences/languageChoice"
import { storageWording } from "@/features/preferences/storage"
import VoiceSelect from "@/features/speech/VoiceSelect.vue"
import { speechSupported } from "@/features/speech/voices"
import { t } from "@/shared/i18n"
import { AppForm, AppProgress, AppSelect, AppSettingRow, AppToggle } from "@/shared/ui"
import { THEME_CHOICES, useThemeStore } from "@/stores/theme"
import type { ThemeMode } from "@/stores/theme"

// What this account chose for itself, and what this browser holds for it.
// The language and the theme are the account's, so they follow the person to
// any browser (D224); AccountPreferences keeps the theme on the account.
// The voice reading aloud is this browser's: voices are the browser's own.
// Nowhere to choose it where there is nothing to synthesise. The animated
// background under the theme is this browser's too, kept with the theme.
const theme = useThemeStore()
const speechOk = speechSupported()


const language = useLanguageChoice()

const storage = useMyStorage()
const storageShown = computed(() => storage.data.value ? storageWording(storage.data.value) : null)
</script>

<template>
  <div class="preferences-section">
    <AppSettingRow
      :title="t('language.label')"
      :summary="t('preferences.language_summary')"
    >
      <AppForm>
        <AppSelect
          :model-value="language.chosen.value"
          :options="language.options.value"
          :loading="language.saving.value"
          :aria-label="t('language.label')"
          data-testid="preference-language"
          @update:model-value="language.choose"
        />
      </AppForm>
    </AppSettingRow>
    <AppSettingRow
      :title="t('preferences.appearance')"
      :summary="t('preferences.appearance_summary')"
      :divided="false"
    >
      <AppForm>
        <AppSelect
          :model-value="theme.mode"
          :options="THEME_CHOICES"
          :aria-label="t('theme.label')"
          data-testid="preference-theme"
          @update:model-value="theme.set($event as ThemeMode)"
        />
      </AppForm>
    </AppSettingRow>
    <!-- A row of its own under Appearance, but with no line over it: both
         are how the page is drawn, and the line under this row closes
         the pair. -->
    <AppSettingRow
      :title="t('workspace.connectors.show_animated_background')"
      :summary="t('preferences.animated_background_summary')"
    >
      <AppToggle
        :model-value="theme.animatedBackground"
        :aria-label="t('workspace.connectors.show_animated_background')"
        data-testid="preference-animated-background"
        @update:model-value="theme.setAnimatedBackground"
      />
    </AppSettingRow>
    <AppSettingRow
      v-if="speechOk"
      :title="t('preferences.voice')"
      :summary="t('preferences.voice_summary')"
    >
      <AppForm>
        <VoiceSelect />
      </AppForm>
    </AppSettingRow>
    <AppSettingRow
      v-if="storageShown"
      :title="t('preferences.storage')"
      :summary="t('preferences.storage_summary')"
    >
      <div
        class="preferences-section__storage"
        data-testid="preference-storage"
      >
        <span>{{ storageShown.text }}</span>
        <AppProgress
          v-if="storageShown.fraction !== null"
          :value="storageShown.fraction"
          :label="t('preferences.storage')"
        />
      </div>
    </AppSettingRow>
  </div>
</template>

<style scoped>
.preferences-section {
  display: flex;
  flex-direction: column;
  gap: var(--dp-space-1);
}
.preferences-section__storage {
  display: flex;
  flex-direction: column;
  gap: var(--dp-space-1);
}
</style>
