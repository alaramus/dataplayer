<script setup lang="ts">
import { computed, provide, ref } from "vue"

import type { FetchRequest, NodeRepresentation, RowCardsPage } from "@/client"
import { REPRESENTATION_ICONS } from "@/features/catalog/nodes"
import { useRowCards } from "@/features/content/api"
import DocumentCard from "@/features/content/documents/DocumentCard.vue"
import DocumentEntry from "@/features/content/documents/DocumentEntry.vue"
import DocumentsPager from "@/features/content/documents/DocumentsPager.vue"
import {
  isDocumentPageSize,
  loadDocumentPageSize,
  saveDocumentPageSize,
} from "@/features/content/documentsPageSize"
import { saveRowLayout } from "@/features/content/rowCardsLayout"
import { useOpenLinkedNode } from "@/features/content/view/openNode"
import { VIEW_CONNECTOR } from "@/features/content/view/view"
import { loadGridState } from "@/features/grid/persist"
import SourceErrorBanner from "@/features/sshKeys/SourceErrorBanner.vue"
import PanelCommands from "@/features/workspace/PanelCommands.vue"
import { useReloadable } from "@/features/workspace/reloadable"
import { useWorkspaceActions } from "@/features/workspace/state"
import { errorKindOf, messageOf } from "@/shared/api/errors"
import { t } from "@/shared/i18n"
import { AppIconButton, AppSpinner, AppToolbarRule } from "@/shared/ui"

/**
 * A page of rows drawn as cards by the server, in the tab its table was in
 * (D543).
 *
 * The page is the grid's own question: the filters and order the table over
 * the same node was left with, read when this opens and on every reload, so
 * switching shows the same rows. *View as table* puts the table back in this
 * tab; any other representation opens beside it, as from the table.
 */
const props = defineProps<{
  panelId: string
  connectorId: string
  nodeId: string
  title: string
  connectorName: string
  adapterType: string
  representations: NodeRepresentation[]
  describable: boolean
  containerId?: string
}>()

const workspace = useWorkspaceActions()
const connectorId = computed(() => props.connectorId)
provide(VIEW_CONNECTOR, connectorId)

function gridQuery(): Pick<FetchRequest, "filters" | "sort"> {
  const stored = loadGridState(props.connectorId, props.nodeId)
  return { filters: stored?.filters ?? [], sort: stored?.sort ?? [] }
}

const query = ref(gridQuery())
const offset = ref(0)
const pageSize = ref(loadDocumentPageSize())
const request = computed<FetchRequest>(() => ({
  node_id: props.nodeId,
  limit: pageSize.value,
  offset: offset.value,
  filters: query.value.filters,
  sort: query.value.sort,
}))
const cards = useRowCards(connectorId, request)
const errorKind = computed(() => errorKindOf(cards.error.value))
const error = computed(() =>
  cards.isError.value ? messageOf(cards.error.value, t("content.row_cards.could_not_open")) : ""
)
const page = computed<RowCardsPage | null>(() => cards.data.value ?? null)
const fromTable = computed(() => (query.value.filters?.length ?? 0) + (query.value.sort?.length ?? 0) > 0)
const openLinked = useOpenLinkedNode(() => props.connectorId)

const table = computed(() => props.representations.find((one) => one.kind === "table"))
/** What opens beside this tab rather than in it: the report's SQL, say. */
const others = computed(() =>
  props.representations.filter((one) => one.kind !== "table" && one.kind !== "row_cards")
)

function openRequest(representations: NodeRepresentation[]) {
  return {
    connectorId: props.connectorId,
    nodeId: props.nodeId,
    title: props.title,
    connectorName: props.connectorName,
    adapterType: props.adapterType,
    representations,
    describable: props.describable,
    containerId: props.containerId,
  }
}

function showTable() {
  const chosen = table.value
  if (chosen === undefined) return
  saveRowLayout(props.connectorId, props.nodeId, "table")
  workspace.switchInPlace(
    props.panelId,
    openRequest([chosen, ...props.representations.filter((one) => one !== chosen)])
  )
}

function openOther(chosen: NodeRepresentation) {
  workspace.openRepresentation(
    openRequest([chosen, ...props.representations.filter((one) => one !== chosen)])
  )
}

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
  query.value = gridQuery()
  await cards.refetch()
})
</script>

<template>
  <div class="row-cards">
    <div class="row-cards__head">
      <span class="row-cards__details">
        <template v-if="fromTable">{{ t("content.documents.from_table") }}</template>
      </span>
      <div class="row-cards__commands">
        <AppIconButton
          v-if="table"
          :icon="REPRESENTATION_ICONS.table"
          :tooltip="table.title"
          data-testid="row-cards-table"
          @click="showTable"
        />
        <AppIconButton
          v-for="other in others"
          :key="other.kind"
          :icon="other.icon ?? REPRESENTATION_ICONS[other.kind]"
          :tooltip="other.title"
          :data-testid="`row-cards-${other.kind}`"
          @click="openOther(other)"
        />
        <AppToolbarRule />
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
      data-testid="row-cards-error"
    >
      {{ error }}
    </SourceErrorBanner>
    <AppSpinner v-else-if="cards.isPending.value" />
    <div
      v-else-if="page !== null"
      class="row-cards__list dp-panel-scroll"
    >
      <div
        v-if="page.items.length === 0"
        class="row-cards__empty"
        data-testid="row-cards-empty"
      >
        {{ t("content.row_cards.none") }}
      </div>
      <DocumentEntry
        v-for="(view, index) in page.items"
        :key="page.offset + index"
        :title="view.header.title"
        card
        data-testid="row-card"
      >
        <DocumentCard
          :view="view"
          @open="openLinked"
        />
      </DocumentEntry>
    </div>

    <DocumentsPager
      holds="rows"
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
.row-cards {
  display: flex;
  flex-direction: column;
  gap: var(--dp-space-1);
  height: 100%;
  min-height: 0;
  padding: var(--dp-space-1);
}
.row-cards__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  min-height: 40px;
  padding: 0 var(--dp-space-2);
  border-bottom: 1px solid var(--dp-border-faint);
}
.row-cards__commands {
  display: flex;
  align-items: center;
  gap: var(--dp-space-half);
}
.row-cards__details,
.row-cards__empty {
  color: var(--dp-text-muted);
  font-size: var(--dp-font-size-xs);
}
.row-cards__list {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: var(--dp-space-2);
  min-height: 0;
  overflow: auto;
  padding: var(--dp-space-2);
}
</style>
