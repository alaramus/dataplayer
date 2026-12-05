<script setup lang="ts">
import { computed, ref } from "vue"

import type { CardsContent, ContentRequest } from "@/client"
import { useContent } from "@/features/content/api"
import DocumentCard from "@/features/content/documents/DocumentCard.vue"
import DocumentEntry from "@/features/content/documents/DocumentEntry.vue"
import DocumentsPager from "@/features/content/documents/DocumentsPager.vue"
import {
  isDocumentPageSize,
  loadDocumentPageSize,
  saveDocumentPageSize,
} from "@/features/content/documentsPageSize"
import { useOpenLinkedNode } from "@/features/content/view/openNode"
import SourceErrorBanner from "@/features/sshKeys/SourceErrorBanner.vue"
import PanelCommands from "@/features/workspace/PanelCommands.vue"
import { useReloadable } from "@/features/workspace/reloadable"
import { errorKindOf, messageOf } from "@/shared/api/errors"
import { t } from "@/shared/i18n"
import { AppBanner, AppSpinner } from "@/shared/ui"

/**
 * A JSON file's records as cards, a page at a time, read only (D535).
 *
 * Which records, and whether there are any, is the server's answer: this
 * panel draws the cards it is sent or says why there are none. The file is
 * changed in its editor, which is the tab this one was opened from.
 *
 * A card carries no number beside its title, unlike a collection's document:
 * an untitled record is already titled by its place (*Record 3*, *Line 12*),
 * and the two side by side said the same thing twice.
 */
const props = defineProps<{
  panelId: string
  connectorId: string
  nodeId: string
  title: string
}>()

const connectorId = computed(() => props.connectorId)
const offset = ref(0)
const pageSize = ref(loadDocumentPageSize())
const request = computed<ContentRequest>(() => ({
  node_id: props.nodeId,
  representation: "cards",
  limit: pageSize.value,
  offset: offset.value,
}))
const content = useContent(connectorId, request)
const errorKind = computed(() => errorKindOf(content.error.value))
const error = computed(() =>
  content.isError.value ? messageOf(content.error.value, t("content.common.could_not_open_file")) : ""
)
const page = computed<CardsContent | null>(() => {
  const value = content.data.value
  return value?.kind === "cards" ? value : null
})
const openLinked = useOpenLinkedNode(() => props.connectorId)

function turn(step: number) {
  offset.value = Math.max(0, offset.value + step * pageSize.value)
}

function choosePageSize(value: unknown) {
  if (!isDocumentPageSize(value) || value === pageSize.value) return
  pageSize.value = value
  saveDocumentPageSize(value)
  offset.value = 0
}

useReloadable(() => props.panelId, async () => {
  await content.refetch()
})
</script>

<template>
  <div class="file-cards">
    <div class="file-cards__head">
      <span class="file-cards__details">
        <template v-if="page?.found_in">{{ t("content.cards.found_in", { key: page.found_in }) }}</template>
        <template v-else-if="page?.total != null && page.refusal == null">
          {{ t("content.cards.total", { count: page.total }) }}
        </template>
      </span>
      <!-- One block, so the head puts it at the end: the commands are
           several elements, each a flex item of its own. -->
      <div class="file-cards__commands">
        <PanelCommands
          :panel-id="panelId"
          :reveal="{ connectorId, nodeId, label: title }"
        />
      </div>
    </div>

    <SourceErrorBanner
      v-if="error"
      :connector-id="connectorId"
      :error-kind="errorKind"
      data-testid="cards-error"
    >
      {{ error }}
    </SourceErrorBanner>
    <AppSpinner v-else-if="content.isPending.value" />
    <AppBanner
      v-else-if="page?.refusal"
      tone="warning"
      data-testid="cards-refused"
    >
      <div class="file-cards__refused">
        {{ t("content.cards.refused") }}
      </div>
      <div>{{ page.refusal }}</div>
    </AppBanner>
    <div
      v-else-if="page !== null"
      class="file-cards__list dp-panel-scroll"
    >
      <div
        v-if="page.items.length === 0"
        class="file-cards__empty"
        data-testid="cards-empty"
      >
        {{ t("content.cards.none") }}
      </div>
      <DocumentEntry
        v-for="(view, index) in page.items"
        :key="page.offset + index"
        :title="view.header.title"
        card
        data-testid="document"
      >
        <DocumentCard
          :view="view"
          @open="openLinked"
        />
      </DocumentEntry>
    </div>

    <DocumentsPager
      v-if="!page?.refusal"
      :page-size="pageSize"
      :offset="offset"
      :count="page?.items.length ?? 0"
      :has-more="page?.has_more === true"
      @page-size="choosePageSize"
      @turn="turn"
    />
  </div>
</template>

<style scoped>
.file-cards {
  display: flex;
  flex-direction: column;
  gap: var(--dp-space-1);
  height: 100%;
  min-height: 0;
  padding: var(--dp-space-1);
}
.file-cards__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  min-height: 40px;
  padding: 0 var(--dp-space-2);
  border-bottom: 1px solid var(--dp-border-faint);
}
.file-cards__commands {
  display: flex;
  align-items: center;
  gap: var(--dp-space-half);
}
.file-cards__details,
.file-cards__empty {
  color: var(--dp-text-muted);
  font-size: var(--dp-font-size-xs);
}
.file-cards__refused {
  font-weight: 600;
}
.file-cards__list {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: var(--dp-space-2);
  min-height: 0;
  overflow: auto;
  padding: var(--dp-space-2);
}
</style>
