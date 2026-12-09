<script setup lang="ts">
import { computed } from "vue"
import { t } from "@/shared/i18n"

import AppIconButton from "./AppIconButton.vue"
import AppInput from "./AppInput.vue"
import { pickedValue, pickerValue, type DateTimeInputMode } from "./dateTime"
import { appIcons } from "./icons"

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

/** Quasar's masks: literal text in brackets, so the `Z` is written, not parsed. */
const MASKS: Record<DateTimeInputMode, string> = {
  instant: "YYYY-MM-DDTHH:mm:ss[Z]",
  clock: "HH:mm",
  date: "YYYY-MM-DD",
  time: "HH:mm:ss",
  timestamp: "YYYY-MM-DDTHH:mm:ss",
}
const mask = computed(() => MASKS[props.mode])
const shown = computed(() => pickerValue(props.mode, props.modelValue))
const showDay = computed(() => props.mode === "instant" || props.mode === "date" || props.mode === "timestamp")
const showClock = computed(() => props.mode !== "date")

const tooltip = computed(() => {
  switch (props.mode) {
    case "clock":
      return t("kit.date_time.pick_time")
    case "date":
      return t("kit.date_time.pick_day")
    case "time":
      return t("kit.date_time.pick_time_of_day")
    case "timestamp":
      return t("kit.date_time.pick_day_and_time")
    case "instant":
      return t("kit.date_time.pick")
    default:
      return t("kit.date_time.pick")
  }
})
const icon = computed(() =>
  props.mode === "clock" || props.mode === "time" ? appIcons.schedule : appIcons.calendar
)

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

function pick(value: unknown) {
  if (typeof value !== "string") return
  const next = pickedValue(props.mode, props.modelValue, value)
  if (next !== props.modelValue) emit("update:modelValue", next)
}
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
      <AppIconButton
        :icon="icon"
        :tooltip="tooltip"
        :disable="disable"
        data-testid="date-time-picker"
      >
        <q-popup-proxy
          cover
          transition-show="scale"
          transition-hide="scale"
        >
          <div class="app-date-time__picker">
            <!-- The application's primary action colour, not Quasar's blue (D131). -->
            <q-date
              v-if="showDay"
              :model-value="shown"
              :mask="mask"
              color="dp-action-primary"
              text-color="dp-on-action-primary"
              flat
              minimal
              @update:model-value="pick"
            />
            <q-time
              v-if="showClock"
              :model-value="shown"
              :mask="mask"
              color="dp-action-primary"
              text-color="dp-on-action-primary"
              flat
              format24h
              @update:model-value="pick"
            />
          </div>
        </q-popup-proxy>
      </AppIconButton>
    </template>
  </AppInput>
</template>

<style scoped>
.app-date-time__picker {
  display: flex;
  flex-wrap: wrap;
  gap: var(--dp-space-2);
  padding: var(--dp-space-2);
  background: var(--dp-surface-raised);
}
</style>
