<script setup lang="ts">
import { computed } from "vue"
import { t } from "@/shared/i18n"

import AppIconButton from "./AppIconButton.vue"
import { pickedValue, pickerValue, type DateTimeInputMode } from "./dateTime"
import { appIcons } from "./icons"

/**
 * The calendar-and-clock button beside a moment, and the popup it opens.
 *
 * Split out of AppDateTimeInput so a surface that shows a moment without a
 * field of its own opens the same picker: the grid's read-only cell viewer
 * passes no `update:modelValue` listener, so a pick there goes nowhere and
 * the value on screen stays the source's — the calendar is for looking.
 * What a pick writes is still `pickedValue`'s spelling (dateTime.ts).
 *
 * Attributes fall through to the button, as AppIconButton's do to its own,
 * so a caller names it with its own `data-testid`.
 */
const props = withDefaults(
  defineProps<{
    modelValue: string
    disable?: boolean
    mode?: DateTimeInputMode
    /** Says what opening it does; the pick wordings are the default. */
    tooltip?: string
  }>(),
  { disable: false, mode: "instant", tooltip: undefined }
)

const emit = defineEmits<{ "update:modelValue": [value: string] }>()

defineOptions({ inheritAttrs: false })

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

const ownTooltip = computed(() => {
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
const tooltipText = computed(() => props.tooltip ?? ownTooltip.value)
const icon = computed(() =>
  props.mode === "clock" || props.mode === "time" ? appIcons.schedule : appIcons.calendar
)

function pick(value: unknown) {
  if (typeof value !== "string") return
  const next = pickedValue(props.mode, props.modelValue, value)
  if (next !== props.modelValue) emit("update:modelValue", next)
}
</script>

<template>
  <AppIconButton
    v-bind="$attrs"
    :icon="icon"
    :tooltip="tooltipText"
    :disable="disable"
  >
    <q-popup-proxy
      cover
      transition-show="scale"
      transition-hide="scale"
    >
      <div class="app-date-time-picker">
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

<style scoped>
.app-date-time-picker {
  display: flex;
  flex-wrap: wrap;
  gap: var(--dp-space-2);
  padding: var(--dp-space-2);
  background: var(--dp-surface-raised);
}
</style>
