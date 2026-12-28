<script setup lang="ts">
import { computed } from "vue"

import type { PageSection } from "./sections"

/**
 * A page made of sections: the list of them beside what the current one
 * shows. The list is the page's own navigation — the address names the
 * section — so choosing one is the caller's to route.
 *
 * The list carries titles only. What a section (or a part of it) is for is
 * said once, at the head of the body it opens, where the eye is already
 * going: its title, and its summary under it when it has one.
 */
const props = defineProps<{
  sections: readonly PageSection[]
  current: string
  /** The part of the current section shown, when it has parts. */
  currentPart?: string
  /** Names the layout, its list and each entry: `preferences-section-general`. */
  testid: string
}>()

/** A section, or one of its parts; the section alone opens its first part. */
const emit = defineEmits<{ select: [id: string, part?: string] }>()

const shown = computed(() => props.sections.find((section) => section.id === props.current))
const shownPart = computed(() =>
  shown.value?.children?.find((part) => part.id === props.currentPart)
)
const heading = computed(() => shownPart.value?.title ?? shown.value?.title ?? "")
const subtitle = computed(() =>
  shownPart.value ? shownPart.value.summary : shown.value?.summary
)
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
          <span class="app-sections__title">{{ section.title }}</span>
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
      <div class="app-sections__head">
        <h2 class="dp-page-title app-sections__heading">
          {{ heading }}
        </h2>
        <p
          v-if="subtitle"
          class="dp-helper"
        >
          {{ subtitle }}
        </p>
      </div>
      <!-- One column in the middle of the body, however wide the window is:
           a page of settings read down rows stretched across it is a long
           way from a title to its control. -->
      <div class="app-sections__content">
        <slot />
      </div>
    </section>
  </div>
</template>

<style scoped>
.app-sections {
  display: grid;
  grid-template-columns: var(--dp-side-column-width) 1fr;
  /* Stretched, so the line on the body runs the row's whole height. */
  min-height: 0;
}
.app-sections__list {
  display: flex;
  flex-direction: column;
  gap: var(--dp-space-1);
  min-width: 0;
  padding-inline-end: var(--dp-space-5);
}
.app-sections__entry {
  display: flex;
  align-items: center;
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
.app-sections__title {
  font-weight: 500;
}
/* The list and what it opens are divided by a line, as the page's head is
   from both by its own. */
.app-sections__body {
  min-width: 0;
  border-inline-start: 1px solid var(--dp-border);
  padding-inline-start: var(--dp-space-5);
}
/* Centred over the body, and drawn larger than any setting in it, so it
   reads as the body's name rather than as one more row of the body. */
.app-sections__head {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: var(--dp-space-half);
  margin-bottom: var(--dp-space-5);
  text-align: center;
}
.app-sections__heading {
  font-size: var(--dp-font-size-display);
  font-weight: 600;
}
.app-sections__content {
  max-width: var(--dp-page-max-width);
  margin-inline: auto;
  min-width: 0;
}
/* A narrow window puts the list above what it opens rather than beside it,
   and the line between them turns with it. */
@media (max-width: 900px) {
  .app-sections {
    grid-template-columns: 1fr;
  }
  .app-sections__list {
    padding-inline-end: 0;
  }
  .app-sections__body {
    border-inline-start: 0;
    border-top: 1px solid var(--dp-border);
    padding-inline-start: 0;
    padding-top: var(--dp-space-5);
  }
}
</style>
