<script setup lang="ts">
import { useHeldChoice } from "./pressing"
import { toggleLook } from "./tokens"

const props = withDefaults(
  defineProps<{
    modelValue: boolean
    label?: string
    disable?: boolean
    /** Declared so a setting the server keeps turns at once and is held (D537). */
    "onUpdate:modelValue"?: ((value: boolean) => unknown) | ((value: boolean) => unknown)[]
  }>(),
  { label: undefined, disable: false, "onUpdate:modelValue": undefined }
)

const choice = useHeldChoice(() => props.modelValue, () => props["onUpdate:modelValue"])
</script>

<template>
  <!-- Dense (D187): the full toggle keeps 12px of hit area to the left of its
       track and stands 40px tall, so its track began a finger's width right
       of every label and field it sat under, in a row taller than a control.
       metrics.css sizes the dense inner as the track itself. -->
  <q-toggle
    v-bind="toggleLook()"
    dense
    :model-value="choice.value.value"
    :label="label"
    :disable="disable"
    :aria-busy="choice.busy.value ? 'true' : undefined"
    @update:model-value="choice.choose($event)"
  />
</template>
