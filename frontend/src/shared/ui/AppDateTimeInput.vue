<script setup lang="ts">
import { computed } from "vue"
import { t } from "@/shared/i18n"

import AppIconButton from "./AppIconButton.vue"
import AppInput from "./AppInput.vue"
import { appIcons } from "./icons"

/**
 * An instant written as the server reads it, `2026-01-15T00:00:00Z`, typed or
 * picked from a calendar and a clock.
 *
 * The text stays the value: a calendar is a faster way to write it, not a
 * second state to keep in step, and anything the picker cannot express —
 * another offset, seconds — can still be typed. The picker works in UTC,
 * which is what the trailing `Z` says, so a picked day is the same day on
 * every screen.
 *
 * `clock` asks for a time of day alone, `03:00`, from the clock only. A time
 * in UTC is hard to read as one's own, so the hint says it by the browser's
 * clock as well.
 */
const props = withDefaults(
  defineProps<{
    modelValue: string
    label?: string
    hint?: string
    placeholder?: string
    error?: string
    disable?: boolean
    clock?: boolean
  }>(),
  { label: undefined, hint: undefined, placeholder: undefined, error: "", disable: false, clock: false }
)

const emit = defineEmits<{ "update:modelValue": [value: string] }>()

/** Quasar's mask: literal text in brackets, so the `Z` is written, not parsed. */
const MASK = "YYYY-MM-DDTHH:mm:ss[Z]"
const CLOCK_MASK = "HH:mm"
const mask = computed(() => (props.clock ? CLOCK_MASK : MASK))

/** The time typed, as the browser's clock shows it today; none for anything else. */
const local = computed(() => {
  const found = props.clock ? /^([01]\d|2[0-3]):([0-5]\d)$/.exec(props.modelValue) : null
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
  if (typeof value === "string" && value !== props.modelValue) emit("update:modelValue", value)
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
        :icon="clock ? appIcons.schedule : appIcons.calendar"
        :tooltip="clock ? t('kit.date_time.pick_time') : t('kit.date_time.pick')"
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
              v-if="!clock"
              :model-value="modelValue"
              :mask="mask"
              color="dp-action-primary"
              text-color="dp-on-action-primary"
              flat
              minimal
              @update:model-value="pick"
            />
            <q-time
              :model-value="modelValue"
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
