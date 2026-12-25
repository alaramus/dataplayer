<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from "vue"

import { t } from "@/shared/i18n"
import { AppIconButton, appIcons } from "@/shared/ui"

import { useReadAloud, voiceForText } from "./readAloud"
import { plainSpeechText } from "./speechText"
import { useVoices } from "./voices"

/**
 * One listen button for every text a person reads: a chat message, a
 * Markdown document, a file. The voice is the one of the text's language,
 * chosen per language in the voice store; the tooltip says where.
 */
const props = withDefaults(
  defineProps<{
    text: string
    /** Markdown loses its marks before it is spoken; plain sources do not. */
    stripMarkdown?: boolean
    /** The text's language, where the caller knows it (a translation, D556). */
    language?: string
    listenLabel?: string
    disable?: boolean
    testid?: string
  }>(),
  { stripMarkdown: false, language: undefined, listenLabel: "", disable: false, testid: "read-aloud" }
)
// Not a prop default: that would be fixed in the language of the first render.
const listen = computed(() => props.listenLabel || t("onboarding.speech.listen"))

const voice = useReadAloud()
const { voices, supported } = useVoices()
const availability = ref<"checking" | "ready" | "unsupported" | "unknown">("checking")
watch(
  [() => props.text, () => props.language, () => props.stripMarkdown, voices],
  async ([text, language, stripMarkdown, available], _previous, onCleanup) => {
    let cancelled = false
    onCleanup(() => { cancelled = true })
    availability.value = "checking"
    if (!supported) {
      availability.value = "unsupported"
      return
    }
    if (!text.trim()) return
    const plain = stripMarkdown ? plainSpeechText(text) : text.trim()
    const result = await voiceForText(plain, available, language)
    if (!cancelled) availability.value = result.state
  },
  { immediate: true }
)
/** This button, as the reader: its text may change while it is read. */
const reader = Symbol("read-aloud")
const speaking = computed(() => voice.speaking.value === reader)
const reason = computed(() => {
  if (props.disable || !props.text.trim() || speaking.value) return null
  if (availability.value === "unsupported") return t("onboarding.speech.unsupported")
  if (availability.value === "unknown") return t("onboarding.speech.unknown")
  return null
})

// Not handed the promise: the button would wait on it as on the server, and
// a Stop pressed while the language is found would be swallowed.
function toggle() {
  void voice.listen(reader, props.text, { stripMarkdown: props.stripMarkdown, language: props.language })
}

// Text that goes away stops being read.
onBeforeUnmount(() => {
  if (speaking.value) voice.stop()
})
</script>

<template>
  <AppIconButton
    :live="speaking"
    :disable="(disable || !props.text.trim() || availability !== 'ready') && !speaking"
    :icon="speaking ? appIcons.stopCircle : appIcons.volumeUp"
    :tooltip="speaking ? t('onboarding.speech.stop') : reason ?? `${listen}. ${t('onboarding.speech.voice_hint')}`"
    :aria-label="speaking ? t('onboarding.speech.stop') : reason ?? listen"
    :data-testid="testid"
    @click="toggle"
  />
</template>

