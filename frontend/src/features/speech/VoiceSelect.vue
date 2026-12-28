<script setup lang="ts">
import { computed, ref } from "vue"

import { currentLanguage, t } from "@/shared/i18n"
import { AppForm, AppSelect, AppSettingRow } from "@/shared/ui"
import { useVoiceStore } from "@/stores/voice"

import { voiceLanguage } from "./languages"
import { useVoices, voiceLabel, voiceLanguages } from "./voices"

/**
 * The voice reading each language, as Preferences draws it: one setting row
 * for the language, one for its voice.
 *
 * The choice is kept in this browser, on the one store every reader uses.
 * The list itself is the browser's, arriving after the page, so the control
 * only names what is there. It opens on the interface's language, the one a
 * person is likeliest to want read.
 */
const voice = useVoiceStore()
const { voices } = useVoices()

const named = computed(() => {
  const names = new Intl.DisplayNames([currentLanguage()], { type: "language" })
  return voiceLanguages(voices.value)
    .map((value) => {
      let label = value
      try {
        const name = names.of(value) ?? value
        // Russian and French name languages in lower case; a list item starts capitalised.
        label = name.charAt(0).toLocaleUpperCase(currentLanguage()) + name.slice(1)
      } catch {
        // A subtag Intl does not know is still a language; its code names it.
      }
      return { label, value }
    })
    .sort((a, b) => a.label.localeCompare(b.label, currentLanguage()))
})

const picked = ref<string | null>(null)
const language = computed(() => {
  const present = named.value.map((one) => one.value)
  if (picked.value !== null && present.includes(picked.value)) return picked.value
  return present.includes(currentLanguage()) ? currentLanguage() : (present[0] ?? "")
})

const voiceOptions = computed(() => [
  { label: t("onboarding.speech.automatic"), value: "" },
  ...voices.value
    .filter((one) => voiceLanguage(one.lang) === language.value)
    .map((one) => ({ label: voiceLabel(one), value: one.voiceURI })),
])
const chosen = computed(() => {
  const wanted = voice.voiceFor(language.value)
  // The earlier single voice shows only under a language it speaks.
  return voiceOptions.value.some((one) => one.value === wanted) ? wanted : ""
})
</script>

<template>
  <!-- Two rows of their own, like every other setting of Preferences: a
       select the page names only once explains neither of its two fields.
       The field's label stays hidden and only names it for a reader, the
       row's title being what stands on the page. No line under the first
       row: the pair is one setting, and the line under the second closes
       it, as Appearance and its background do. -->
  <AppSettingRow
    :title="t('onboarding.speech.language')"
    :summary="t('preferences.voice_language_summary')"
    :divided="false"
  >
    <AppForm>
      <AppSelect
        :model-value="language"
        :options="named"
        :label="t('onboarding.speech.language')"
        label-hidden
        data-testid="voice-language"
        @update:model-value="picked = $event as string"
      />
    </AppForm>
  </AppSettingRow>
  <AppSettingRow
    :title="t('preferences.voice')"
    :summary="t('preferences.voice_summary')"
  >
    <AppForm>
      <AppSelect
        :model-value="chosen"
        :options="voiceOptions"
        :label="t('preferences.voice')"
        label-hidden
        data-testid="voice-choice"
        @update:model-value="voice.setVoice(language, $event as string)"
      />
    </AppForm>
  </AppSettingRow>
</template>
