<script setup lang="ts">
import { computed } from "vue"

import { t } from "@/shared/i18n"
import { AppButton, bannerLook } from "@/shared/ui"
import type { Tone } from "@/shared/ui"

import { translationLanguageName } from "./languages"
import type { TranslationFailure, TranslationStatus } from "./session"

/**
 * What a translator window says when something needs the person (D556):
 * a download waiting on their press, a language that could not be told,
 * a pair this browser will not translate, and a failure. It stands in the
 * window footer's row beside Close, on one line clipped with an ellipsis:
 * a wrapped banner would grow the row and shrink the panels above, and
 * the full words are the row's title, read on hover. Transient states
 * are not drawn here at all: a "working" line that appears and vanishes
 * on every run resized the panels under the person's text, and whether a
 * text was just kept in the history is not the window's business to show.
 * A download's progress stands in Activity, where every other running
 * thing stands.
 */
const props = defineProps<{
  status: TranslationStatus
  detectorUnsupported: boolean
  detectedLanguage: string | null
  failure: TranslationFailure | null
  sourceLanguage: string | null
  targetLanguage: string
}>()

defineEmits<{ download: [] }>()

const lowConfidence = computed(() => {
  if (props.detectorUnsupported) return t("translate.status.detector_unsupported")
  return props.detectedLanguage !== null && props.detectedLanguage !== ""
    ? t("translate.status.low_confidence_named", {
        language: translationLanguageName(props.detectedLanguage),
      })
    : t("translate.status.low_confidence")
})

/** What happened, in the words of the stage that failed — never a bare retry. */
const unsupportedText = computed(() => {
  if (props.failure === "detection") return t("translate.status.detector_failed")
  if (props.failure === "pair" && props.sourceLanguage !== null && props.sourceLanguage !== "") {
    return t("translate.status.unsupported_pair", {
      source: translationLanguageName(props.sourceLanguage),
      target: translationLanguageName(props.targetLanguage),
    })
  }
  return t("translate.status.unsupported")
})

const failedText = computed(() => {
  if (props.failure === "detection") return t("translate.status.detector_failed")
  if (props.failure === "download") return t("translate.status.download_failed")
  if (props.failure === "translation") return t("translate.status.translation_failed")
  return t("translate.status.failed")
})

const TESTIDS: Partial<Record<TranslationStatus, string>> = {
  "needs-download": "translation-needs-download",
  "low-confidence": "translation-low-confidence",
  unsupported: "translation-unsupported",
  "same-language": "translation-same-language",
  error: "translation-error",
}

const tone = computed<Tone>(() =>
  props.status === "error" ? "error" : props.status === "same-language" ? "info" : "warning"
)
const look = computed(() => bannerLook(tone.value, false))
const text = computed(() => {
  switch (props.status) {
    case "needs-download":
      return t("translate.status.needs_download")
    case "low-confidence":
      return lowConfidence.value
    case "unsupported":
      return unsupportedText.value
    case "same-language":
      return t("translate.status.same_language")
    case "error":
      return failedText.value
    default:
      return ""
  }
})
const testid = computed(() => TESTIDS[props.status] ?? "translation-status")

/** Whether there is something to say; otherwise nothing is rendered. */
const visible = computed(() => props.status in TESTIDS)
</script>

<template>
  <div
    v-if="visible"
    class="translation-status"
    :class="look.classes"
    :role="tone === 'error' ? 'alert' : 'status'"
    :data-testid="testid"
  >
    <q-icon
      :name="look.icon"
      :class="['translation-status__icon', look.iconClasses]"
    />
    <span
      class="translation-status__text"
      :title="text"
    >{{ text }}</span>
    <AppButton
      v-if="status === 'needs-download'"
      variant="quiet"
      size="sm"
      :label="t('translate.status.download')"
      data-testid="translation-download"
      @click="$emit('download')"
    />
  </div>
</template>

<style scoped>
.translation-status {
  /* In the window footer's row, beside Close: it takes the row's free
     width and gives its height to the row, never to the panels above. */
  flex: 1;
  min-width: 0;
  display: flex;
  align-items: center;
  gap: var(--dp-space-2);
  padding: var(--dp-space-1) var(--dp-space-2);
  border-radius: var(--dp-radius-control);
}
.translation-status__icon {
  flex: none;
  font-size: var(--dp-icon-md);
}
/* One line, clipped with an ellipsis: a wrapped line would grow the
   footer row and shrink the panels. The full words are the title. */
.translation-status__text {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
</style>
