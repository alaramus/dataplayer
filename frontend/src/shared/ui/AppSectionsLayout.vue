<script setup lang="ts">
import type { PageSection } from "./sections"

/**
 * A page made of sections: the list of them beside what the current one
 * shows. The list is the page's own navigation — the address names the
 * section — so choosing one is the caller's to route.
 */
defineProps<{
  sections: readonly PageSection[]
  current: string
  /** The part of the current section shown, when it has parts. */
  currentPart?: string
  /** Names the layout, its list and each entry: `preferences-section-general`. */
  testid: string
}>()

/** A section, or one of its parts; the section alone opens its first part. */
const emit = defineEmits<{ select: [id: string, part?: string] }>()
</script>

<template>
  <div
    class="app-sections"
    :data-testid="testid"
  >
    <nav
      class="app-sections__list"
      :data-testid="`${testid}-sections`"
    >
      <template
        v-for="section in sections"
        :key="section.id"
      >
        <button
          type="button"
          class="app-sections__entry"
          :class="{ 'app-sections__entry--current': section.id === current }"
          :aria-current="section.id === current ? 'page' : undefined"
          :data-testid="`${testid}-section-${section.id}`"
          @click="emit('select', section.id)"
        >
          <q-icon
            :name="section.icon"
            size="var(--dp-icon-sm)"
          />
          <span class="app-sections__text">
            <span class="app-sections__title">{{ section.title }}</span>
            <span class="dp-helper">{{ section.summary }}</span>
          </span>
        </button>
        <!-- The parts of the open section, under it: a long section split
             into screens without a second list somewhere else. -->
        <div
          v-if="section.id === current && section.children?.length"
          class="app-sections__parts"
        >
          <button
            v-for="part in section.children"
            :key="part.id"
            type="button"
            class="app-sections__part"
            :class="{ 'app-sections__part--current': part.id === currentPart }"
            :aria-current="part.id === currentPart ? 'page' : undefined"
            :data-testid="`${testid}-part-${section.id}-${part.id}`"
            @click="emit('select', section.id, part.id)"
          >
            {{ part.title }}
          </button>
        </div>
      </template>
    </nav>

    <section class="app-sections__body">
      <slot />
    </section>
  </div>
</template>

<style scoped>
.app-sections {
  display: grid;
  grid-template-columns: var(--dp-side-column-width) 1fr;
  gap: var(--dp-space-5);
  align-items: start;
  min-height: 0;
}
.app-sections__list {
  display: flex;
  flex-direction: column;
  gap: var(--dp-space-1);
  min-width: 0;
}
.app-sections__entry {
  display: flex;
  align-items: flex-start;
  gap: var(--dp-space-2);
  padding: var(--dp-space-2) var(--dp-space-3);
  border: 0;
  border-radius: var(--dp-radius-control);
  background: transparent;
  color: var(--dp-text);
  font: inherit;
  text-align: start;
  cursor: pointer;
}
.app-sections__entry:not(.app-sections__entry--current):hover {
  background: var(--dp-hover);
}
/* The section shown is the current page of a list, marked as a tab is (D186). */
.app-sections__entry--current {
  background: var(--dp-tab-current);
}
.app-sections__parts {
  display: flex;
  flex-direction: column;
  gap: var(--dp-space-half);
  /* Under the section's title, past its icon. */
  padding-inline-start: calc(var(--dp-space-3) + var(--dp-icon-sm) + var(--dp-space-2));
}
.app-sections__part {
  padding: var(--dp-space-1) var(--dp-space-3);
  border: 0;
  border-radius: var(--dp-radius-control);
  background: transparent;
  color: var(--dp-text);
  font: inherit;
  text-align: start;
  cursor: pointer;
}
.app-sections__part:not(.app-sections__part--current):hover {
  background: var(--dp-hover);
}
.app-sections__part--current {
  background: var(--dp-tab-current);
  font-weight: 500;
}
.app-sections__text {
  display: flex;
  flex-direction: column;
  gap: var(--dp-space-half);
  min-width: 0;
}
.app-sections__title {
  font-weight: 500;
}
.app-sections__body {
  min-width: 0;
}
/* A narrow window puts the list above what it opens rather than beside it. */
@media (max-width: 900px) {
  .app-sections {
    grid-template-columns: 1fr;
  }
}
</style>
