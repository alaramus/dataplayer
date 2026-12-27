<script setup lang="ts">
import { computed } from "vue"

import { AppSelect, forward } from "@/shared/ui"
import type { SelectOption } from "@/shared/ui"
import { t } from "@/shared/i18n"

import { EFFORTS, EFFORT_DEFAULT, effortOptions } from "./modelOptions"
import type { ReasoningEffort } from "./modelOptions"

/**
 * How hard the model works, beside the model it belongs to (D140).
 *
 * One component for the composer's narrow place beside the model and for
 * the settings: in a form whose labels stand beside the fields it stands
 * alone on its row — a second field inside the model's row collapses
 * there, its label taking the room the value needs — so beside the model,
 * and in a settings row, it is drawn compact without a label of its own.
 */
const props = withDefaults(
  defineProps<{
    modelValue: ReasoningEffort | null
    compact?: boolean
    disable?: boolean
    /** Declared, so the field holds the choice while the caller keeps it (D537). */
    "onUpdate:modelValue"?: ((value: ReasoningEffort | null) => unknown) | ((value: ReasoningEffort | null) => unknown)[]
  }>(),
  {
    compact: false,
    disable: false,
    "onUpdate:modelValue": undefined,
  }
)

const options = computed<SelectOption[]>(() => effortOptions())
const shown = computed(() => props.modelValue ?? EFFORT_DEFAULT)

async function choose(value: unknown) {
  if (typeof value !== "string") return
  const effort = value === EFFORT_DEFAULT
    ? null
    : (EFFORTS as readonly string[]).includes(value)
      ? value as ReasoningEffort
      : undefined
  if (effort === undefined) return
  await forward(props["onUpdate:modelValue"], effort)
}
</script>

<template>
  <AppSelect
    :model-value="shown"
    :options="options"
    :compact="compact"
    :disable="disable"
    :label="t('ai.effort.label')"
    :label-hidden="compact"
    :framed="compact"
    data-testid="ai-effort"
    @update:model-value="choose"
  />
</template>
