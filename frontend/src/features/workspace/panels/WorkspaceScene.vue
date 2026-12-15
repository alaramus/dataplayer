<script setup lang="ts">
import { shortcutList } from "@/shared/keys/shortcuts"

/**
 * The empty view of the column of data, and the only column that has one.
 *
 * It lists the keys registered now and says nothing else: a key drawn here
 * is one somebody registered, so one that works is listed and one that does
 * not is not promised (D205).
 */
const shortcuts = shortcutList
</script>

<template>
  <div
    class="scene"
    data-testid="workspace-scene"
  >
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
  display: flex;
  align-items: center;
  justify-content: center;
  height: 100%;
  padding: var(--dp-space-5);
}
/* The action first and its keys after it, the keys' column as wide as the
   widest keys so they line up. */
.scene__keys {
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
