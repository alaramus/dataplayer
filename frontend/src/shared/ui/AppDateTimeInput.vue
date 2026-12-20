<script setup lang="ts">
import { computed } from "vue"
import { t } from "@/shared/i18n"

import AppDateTimePicker from "./AppDateTimePicker.vue"
import AppInput from "./AppInput.vue"
import type { DateTimeInputMode } from "./dateTime"

/**
 * A moment written as text, typed or picked from a calendar and a clock.
 *
 * The text stays the value: a calendar is a faster way to write it, not a
 * second state to keep in step, and anything the picker cannot express can
 * still be typed. What the picker writes depends on `mode` (see
 * `dateTime.ts`): `instant` and `clock` are the UTC spellings schema forms
 * use, while `date`, `time` and `timestamp` edit a value in the spelling
 * it arrived in, so a picked day never turns a naive timestamp into a
 * UTC one.
 *
 * `clock` is a time of day alone in UTC, `03:00`, from the clock only. A
 * time in UTC is hard to read as one's own, so the hint says it by the
 * browser's clock as well.
 */
const props = withDefaults(
  defineProps<{
    modelValue: string
    label?: string
    hint?: string
    placeholder?: string
    error?: string
    disable?: boolean
    mode?: DateTimeInputMode
  }>(),
  { label: undefined, hint: undefined, placeholder: undefined, error: "", disable: false, mode: "instant" }
)

const emit = defineEmits<{ "update:modelValue": [value: string] }>()

/** The time typed, as the browser's clock shows it today; none for anything else. */
const local = computed(() => {
  const found = props.mode === "clock" ? /^([01]\d|2[0-3]):([0-5]\d)$/.exec(props.modelValue) : null
  if (found === null) return null
  const now = new Date()
  const instant = new Date(
    Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate(), Number(found[1]), Number(found[2]))
  )
  const time = `${String(instant.getHours()).padStart(2, "0")}:${String(instant.getMinutes()).padStart(2, "0")}`
  return t("kit.date_time.local", { time })
})
const shownHint = computed(() => [props.hint, local.value].filter((part) => part).join(" · ") || undefined)
</script>

<template>
  <AppInput
    :model-value="modelValue"
    :label="label"
    :hint="shownHint"
    :placeholder="placeholder"
    :error="error"
    :disable="disable"
    @update:model-value="emit('update:modelValue', $event)"
  >
    <template #after>
      <AppDateTimePicker
        :model-value="modelValue"
        :mode="mode"
        :disable="disable"
        data-testid="date-time-picker"
        @update:model-value="emit('update:modelValue', $event)"
      />
    </template>
  </AppInput>
</template>
