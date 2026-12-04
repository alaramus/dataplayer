<script setup lang="ts">
/**
 * One document in a list of them: its number, its title, its commands and its
 * body. Shared by a collection's documents (D295) and a JSON file's records
 * (D535), so a card reads the same wherever it came from.
 */
withDefaults(
  defineProps<{
    title: string
    number?: number
    /** Titled as a card is, rather than as an identifier. */
    card?: boolean
  }>(),
  { number: undefined, card: false }
)
</script>

<template>
  <section class="document-entry">
    <div class="document-entry__head">
      <span
        v-if="number !== undefined"
        class="document-entry__number"
      >{{ number }}</span>
      <span
        class="document-entry__title"
        :class="{ 'document-entry__title--card': card }"
        data-testid="document-title"
      >{{ title }}</span>
      <div class="document-entry__actions">
        <slot name="actions" />
      </div>
    </div>
    <slot />
  </section>
</template>

<style scoped>
.document-entry {
  /* A page holds up to a hundred documents, a card thousands of nodes; one
     out of sight is neither laid out, painted nor hit-tested, which stalled
     the wheel at the start of a scroll. `auto` keeps the height it last had,
     so the scrollbar does not jump. */
  content-visibility: auto;
  contain-intrinsic-size: auto 480px;
  /* Skipped, its content no longer holds it open in the list's column. */
  flex-shrink: 0;
  display: flex;
  flex-direction: column;
  gap: var(--dp-space-1);
  padding: var(--dp-space-2);
  border: 1px solid var(--dp-border-faint);
  border-radius: var(--dp-radius-panel);
}
.document-entry__head {
  display: flex;
  align-items: center;
  gap: var(--dp-space-2);
}
.document-entry__number {
  color: var(--dp-text-muted);
  font-size: var(--dp-font-size-xs);
}
.document-entry__title {
  flex: 1;
  overflow: hidden;
  font-family: var(--dp-font-mono);
  font-size: var(--dp-font-size-xs);
  text-overflow: ellipsis;
  white-space: nowrap;
}
.document-entry__title--card {
  font-family: inherit;
  font-size: var(--dp-font-size-lg);
  font-weight: 600;
}
.document-entry__actions {
  display: flex;
  align-items: center;
  gap: var(--dp-space-half);
}
</style>
