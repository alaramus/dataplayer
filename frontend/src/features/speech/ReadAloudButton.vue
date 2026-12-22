<script setup lang="ts">
import { computed, onBeforeUnmount } from "vue"

import { t } from "@/shared/i18n"
import { AppIconButton, appIcons } from "@/shared/ui"

import { useReadAloud } from "./readAloud"
import { speechSupported } from "./voices"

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
    listenLabel?: string
    disable?: boolean
    testid?: string
  }>(),
  { stripMarkdown: false, listenLabel: "", disable: false, testid: "read-aloud" }
)
// Not a prop default: that would be fixed in the language of the first render.
const listen = computed(() => props.listenLabel || t("onboarding.speech.listen"))

const voice = useReadAloud()
const supported = speechSupported()
/** This button, as the reader: its text may change while it is read. */
const reader = Symbol("read-aloud")
const speaking = computed(() => voice.speaking.value === reader)

// Not handed the promise: the button would wait on it as on the server, and
// a Stop pressed while the language is found would be swallowed.
function toggle() {
  void voice.listen(reader, props.text, { stripMarkdown: props.stripMarkdown })
}

// Text that goes away stops being read.
onBeforeUnmount(() => {
  if (speaking.value) voice.stop()
})
</script>

<template>
  <AppIconButton
    v-if="supported"
    :live="speaking"
    :disable="disable && !speaking"
    :icon="speaking ? appIcons.stopCircle : appIcons.volumeUp"
    :tooltip="speaking ? t('onboarding.speech.stop') : `${listen}. ${t('onboarding.speech.voice_hint')}`"
    :aria-label="speaking ? t('onboarding.speech.stop') : listen"
    :data-testid="testid"
    @click="toggle"
  />
</template>

