<script setup lang="ts">
import { computed, ref } from "vue"

import { currentLanguage, t } from "@/shared/i18n"
import { AppSelect } from "@/shared/ui"
import { useVoiceStore } from "@/stores/voice"

import { voiceLanguage } from "./languages"
import { useVoices, voiceLabel, voiceLanguages } from "./voices"

/**
 * The voice reading each language, wherever it is chosen: a language, then
 * a voice of it.
 *
 * One control in Preferences and one in AI settings, both on the same store:
 * a choice in one place is the choice everywhere, in this browser. The list
 * itself is the browser's, arriving after the page, so the control only names
 * what is there. It opens on the interface's language, the one a person is
 * likeliest to want read.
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
  <AppSelect
    :model-value="language"
    :options="named"
    :label="t('onboarding.speech.language')"
    data-testid="voice-language"
    @update:model-value="picked = $event as string"
  />
  <AppSelect
    :model-value="chosen"
    :options="voiceOptions"
    :label="t('onboarding.speech.voice')"
    data-testid="voice-choice"
    @update:model-value="voice.setVoice(language, $event as string)"
  />
</template>
