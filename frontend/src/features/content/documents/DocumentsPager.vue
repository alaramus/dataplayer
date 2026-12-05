<script setup lang="ts">
import { computed } from "vue"

import { DOCUMENT_PAGE_SIZES } from "@/features/content/documentsPageSize"
import type { DocumentPageSize } from "@/features/content/documentsPageSize"
import { t } from "@/shared/i18n"
import { AppIconButton, AppSelect, AppTooltip, appIcons } from "@/shared/ui"

/**
 * The pager at the foot of a list of documents, the way the grid's is, so a
 * node read as rows and as documents turns its pages in one place.
 */
const props = withDefaults(
  defineProps<{
    pageSize: DocumentPageSize
    offset: number
    count: number
    hasMore: boolean
    /** A line about the page as a whole, said on hover (D519). */
    notice?: string | null
    /** What the page holds: rows read as cards say rows (D543). */
    holds?: "documents" | "rows"
  }>(),
  { notice: null, holds: "documents" }
)
const emit = defineEmits<{ pageSize: [value: unknown]; turn: [step: number] }>()

const options = DOCUMENT_PAGE_SIZES.map((size) => ({ label: String(size), value: size }))
const range = computed(() =>
  props.count === 0
    ? ""
    : t(props.holds === "rows" ? "content.row_cards.range" : "content.documents.range", {
      from: props.offset + 1,
      to: props.offset + props.count,
    })
)
</script>

<template>
  <div
    class="documents-pager"
    data-testid="documents-pager"
  >
    <!-- A mark with the words on hover: a line over the documents was read
         on every page turn. -->
    <q-icon
      v-if="notice"
      :name="appIcons.info"
      class="documents-pager__notice"
      tabindex="0"
      :aria-label="notice"
      data-testid="documents-notice"
    >
      <AppTooltip>{{ notice }}</AppTooltip>
    </q-icon>
    <span class="documents-pager__start" />
    <AppSelect
      :model-value="pageSize"
      :options="options"
      :label="t('content.documents.per_page')"
      compact
      class="documents-pager__size"
      data-testid="documents-page-size"
      @update:model-value="(value: unknown) => emit('pageSize', value)"
    />
    <span data-testid="documents-range">{{ range }}</span>
    <AppIconButton
      :icon="appIcons.chevronLeft"
      :tooltip="t('content.documents.previous')"
      :disable="offset === 0"
      data-testid="documents-previous"
      @click="emit('turn', -1)"
    />
    <AppIconButton
      :icon="appIcons.chevronRight"
      :tooltip="t('content.documents.next')"
      :disable="!hasMore"
      data-testid="documents-next"
      @click="emit('turn', 1)"
    />
  </div>
</template>

<style scoped>
.documents-pager {
  display: flex;
  flex: none;
  min-height: var(--dp-toolbar-height);
  align-items: center;
  gap: var(--dp-space-1);
  /* At the foot while a page loads or fails too, not under the head. */
  margin-top: auto;
  border-top: 1px solid var(--dp-border-faint);
  color: var(--dp-text-muted);
}
.documents-pager__notice {
  font-size: var(--dp-icon-sm);
  color: var(--dp-text-muted);
  cursor: help;
}
.documents-pager__start {
  flex: 1;
}
.documents-pager__size {
  width: max-content;
  min-width: 140px;
  flex: none;
}
</style>
