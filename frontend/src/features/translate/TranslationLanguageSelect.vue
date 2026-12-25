<script setup lang="ts">
import { computed } from "vue"

import { t } from "@/shared/i18n"
import { AppSelect } from "@/shared/ui"
import type { SelectOption } from "@/shared/ui"

import {
  AUTO_SOURCE,
  TRANSLATION_LANGUAGES,
  translationLanguageName,
} from "./languages"

/**
 * A source or target language choice in a translator window (D556): the
 * detect-it source where the window is choosing where to translate from —
 * named by what was detected where the browser has said — then every
 * language this feature offers, each by its own name. The field carries no
 * drawn label: its name is for a reader only.
 */
const props = withDefaults(
  defineProps<{
    modelValue: string
    kind: "source" | "target"
    /** The language the detector settled on, where it has. */
    detected?: string | null
    disable?: boolean
    testid?: string
  }>(),
  { detected: null, disable: false, testid: "translation-language" }
)

const emit = defineEmits<{ "update:modelValue": [value: string] }>()

const options = computed<SelectOption[]>(() => [
  ...(props.kind === "source"
    ? [{
        value: AUTO_SOURCE,
        label:
          props.detected !== null && props.detected !== ""
            ? t("translate.languages.detected_named", {
                language: translationLanguageName(props.detected),
              })
            : t("translate.languages.automatic"),
      }]
    : []),
  ...TRANSLATION_LANGUAGES.map((code) => ({
    value: code,
    label: translationLanguageName(code),
  })),
])

/**
 * A concrete language the list does not offer — the browser's own, chosen
 * in Preferences, or one a detector found: the field shows its name
 * rather than a blank, and choosing again returns to the list.
 */
const shownOptions = computed<SelectOption[]>(() => {
  const value = props.modelValue
  if (value === AUTO_SOURCE) return options.value
  if (options.value.some((option) => option.value === value)) return options.value
  return [{ value, label: translationLanguageName(value) }, ...options.value]
})

function choose(value: unknown) {
  emit("update:modelValue", String(value))
}
</script>

<template>
  <AppSelect
    compact
    framed
    :model-value="modelValue"
    :options="shownOptions"
    :disable="disable"
    label-hidden
    :label="kind === 'source' ? t('translate.languages.source') : t('translate.languages.target')"
    :aria-label="kind === 'source' ? t('translate.languages.source') : t('translate.languages.target')"
    :data-testid="testid"
    @update:model-value="choose"
  />
</template>
