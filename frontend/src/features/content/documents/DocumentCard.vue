<script setup lang="ts">
import type { DocumentView } from "@/client"
import ViewDocument from "@/features/content/view/ViewDocument.vue"

/** A document drawn as its card (D525); the title is its entry's. */
defineProps<{ view: DocumentView }>()
const emit = defineEmits<{ open: [nodeId: string, label: string] }>()
</script>

<template>
  <div
    class="document-card"
    data-testid="document-card"
  >
    <ViewDocument
      :view="view"
      untitled
      @open="(nodeId, label) => emit('open', nodeId, label)"
    />
  </div>
</template>

<style scoped>
.document-card {
  display: flex;
  flex-direction: column;
  gap: var(--dp-space-2);
  min-width: 0;
}
/* A card's secret field is a pair (D421), a grid of its own whose names are
   wider for an environment's long ones; on a card it sits among fields and
   lines up with them. */
.document-card :deep(.view-pairs__list) {
  grid-template-columns: minmax(auto, var(--dp-width-name)) 1fr;
}
</style>
