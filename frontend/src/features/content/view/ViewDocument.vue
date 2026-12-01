<script setup lang="ts">
import type { DocumentView } from "@/client"
import { AppStateTag } from "@/shared/ui"

import ViewBlock from "./ViewBlock.vue"
import ViewValue from "./ViewValue.vue"

/**
 * A view's header and blocks (D420): the body of a node's view panel and of a
 * document's card (D525). A card's title is in its own head beside the
 * document's commands, so it leaves the title out here.
 */
withDefaults(defineProps<{ view: DocumentView; untitled?: boolean }>(), { untitled: false })
const emit = defineEmits<{ open: [nodeId: string, label: string] }>()

function open(nodeId: string, label: string) {
  emit("open", nodeId, label)
}
</script>

<template>
  <header
    v-if="!untitled || view.header.state || view.header.subtitle"
    class="view-document__header"
  >
    <h2
      v-if="!untitled"
      class="view-document__title"
      data-testid="view-title"
    >
      {{ view.header.title }}
    </h2>
    <AppStateTag
      v-if="view.header.state"
      :label="view.header.state.word"
      :tone="view.header.state.tone"
      data-testid="view-state"
    />
    <ViewValue
      v-if="view.header.subtitle"
      class="view-document__subtitle"
      :value="view.header.subtitle"
      @open="open"
    />
  </header>
  <ViewBlock
    v-for="(block, index) in view.blocks"
    :key="index"
    :block="block"
    @open="open"
  />
</template>

<style scoped>
.view-document__header {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: var(--dp-space-1) var(--dp-space-3);
}
.view-document__title {
  font-size: var(--dp-font-size-lg);
  font-weight: 600;
  overflow-wrap: anywhere;
}
.view-document__subtitle {
  color: var(--dp-text-muted);
}
</style>
