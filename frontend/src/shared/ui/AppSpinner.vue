<script setup lang="ts">
import { computed } from "vue"

import { useDelayedFlag } from "./pressing"

// Waiting looks the same everywhere: centred, with room around it — or, inline,
// the size of an icon beside the words that say what is awaited.
const props = withDefaults(
  defineProps<{
    inline?: boolean
    /** False where what holds it has already waited out the threshold itself. */
    delayed?: boolean
  }>(),
  { inline: false, delayed: true }
)
const SIZE = "28px"
/**
 * Drawn only once the wait has outlasted the threshold (D537), so an answer
 * from a local server does not flash a spinner. Its room is taken from the
 * start: what follows does not jump when it appears.
 */
const waited = useDelayedFlag(() => true)
const shown = computed(() => !props.delayed || waited.value)
</script>

<template>
  <q-spinner
    v-if="inline"
    size="var(--dp-icon-sm)"
    :class="{ 'app-spinner--waiting': !shown }"
    data-testid="app-spinner"
  />
  <div
    v-else
    class="row justify-center q-pa-md"
    data-testid="app-spinner"
  >
    <q-spinner
      :size="SIZE"
      :class="{ 'app-spinner--waiting': !shown }"
    />
  </div>
</template>

<style scoped>
.app-spinner--waiting {
  visibility: hidden;
}
</style>
