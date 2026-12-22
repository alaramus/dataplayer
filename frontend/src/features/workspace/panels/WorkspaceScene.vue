<script setup lang="ts">
import { computed, ref, watch } from "vue"
import { useWorkspaceActions } from "@/features/workspace/state"
import { shortcutList } from "@/shared/keys/shortcuts"
import { attachNetwork } from "./network/renderer"

/**
 * The empty view of the column of data, and the only column that has one.
 *
 * The list contains only registered shortcuts (D205).
 */
const canvas = ref<HTMLCanvasElement>()
const shortcuts = shortcutList
const workspace = useWorkspaceActions()
const showNetwork = computed(() => workspace.connectorListSettings.value.showDataNetwork)

watch(canvas, (element, _previous, onCleanup) => {
  if (element) onCleanup(attachNetwork(element))
}, { flush: "post" })
</script>

<template>
  <div
    class="scene"
    :class="{ 'scene--network': showNetwork }"
    data-testid="workspace-scene"
  >
    <canvas
      v-if="showNetwork"
      ref="canvas"
      class="scene__network"
      aria-hidden="true"
    />
    <dl
      v-if="shortcuts.length > 0"
      class="scene__keys"
      data-testid="scene-keys"
    >
      <template
        v-for="shortcut in shortcuts"
        :key="shortcut.keys"
      >
        <dd>{{ shortcut.action }}</dd>
        <dt>{{ shortcut.keys }}</dt>
      </template>
    </dl>
  </div>
</template>

<style scoped>
.scene {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: center;
  width: 100%;
  height: 100%;
  overflow: hidden;
  padding: var(--dp-space-5);
}

.scene--network {
  background: radial-gradient(
    ellipse at 50% 38%,
    color-mix(in srgb, var(--dp-chart-1) 9%, transparent),
    transparent 68%
  );
}

.scene__network {
  position: absolute;
  inset: 0;
  display: block;
  width: 100%;
  height: 100%;
  color: var(--dp-chart-1);
  font-family: var(--dp-font-mono);
  pointer-events: none;
  opacity: var(--dp-opacity-dim);
  mask-image: radial-gradient(ellipse at center, transparent 18%, currentColor 55%);
}
/* The action first and its keys after it, the keys' column as wide as the
   widest keys so they line up. */
.scene__keys {
  position: relative;
  display: grid;
  grid-template-columns: 1fr auto;
  gap: var(--dp-space-3);
  margin: 0;
  font-size: var(--dp-font-size-lg);
  line-height: var(--dp-line-height);
  color: var(--dp-text-muted);
}
/* The keys a step brighter than the action they belong to. */
.scene__keys dt {
  color: var(--dp-text);
}
/* The browser indents a <dd> by 40px, which stood the action that far from
   its keys. */
.scene__keys dd {
  margin: 0;
}
</style>
