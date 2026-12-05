<script setup lang="ts">
import { computed, provide, ref } from "vue"

import type { FetchRequest, NodeRepresentation, RowCardsPage, RowCommand } from "@/client"
import ActionDialog from "@/features/catalog/ActionDialog.vue"
import type { ActionCommand } from "@/features/catalog/actions"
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
import { commandsFor, keyIn } from "@/features/grid/rowCommands"
import { useActionsOverRows, useRowCommandRunner } from "@/features/grid/useRowCommands"
import { tipOf } from "@/features/grid/toolbar"
import SourceErrorBanner from "@/features/sshKeys/SourceErrorBanner.vue"
import PanelCommands from "@/features/workspace/PanelCommands.vue"
import { useReloadable } from "@/features/workspace/reloadable"
import { useWorkspaceActions } from "@/features/workspace/state"
import { errorKindOf, messageOf } from "@/shared/api/errors"
import { t } from "@/shared/i18n"
import { AppButton, AppIconButton, AppSpinner, AppToolbarRule } from "@/shared/ui"

/**
 * A page of rows drawn as cards by the server, in the tab its table was in
 * (D543).
 *
 * The page is the grid's own question: the filters and order the table over
 * the same node was left with, read when this opens and on every reload, so
 * switching shows the same rows. *View as table* puts the table back in this
 * tab; any other representation opens beside it, as from the table. A card's
 * head offers what its row offers in the grid (D70), and the panel's head what
 * the source offers over the rows (D79). A report of names and values comes
 * back as one card of all of it, with nothing to page.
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
// Set before a read that must pass the cache by: after a command, the page
// the cache holds is the one from before it.
const refreshNext = ref(false)
function takeRefresh(): boolean {
  const wanted = refreshNext.value
  refreshNext.value = false
  return wanted
}
const cards = useRowCards(connectorId, request, takeRefresh)

async function refresh() {
  refreshNext.value = true
  try {
    await cards.refetch()
  } finally {
    refreshNext.value = false
  }
}

const nodeId = computed(() => props.nodeId)
const rowCommands = useRowCommandRunner(connectorId, nodeId, refresh)
const overRows = useActionsOverRows(connectorId, nodeId, refresh)
const openAction = ref<ActionCommand | null>(null)

/** What this card's row offers, read from the values the server sent with it. */
function commandsOf(index: number): RowCommand[] {
  const values = page.value?.row_keys?.[index]
  return values === undefined ? [] : commandsFor(page.value?.row_commands ?? [], values)
}

async function runCommand(command: RowCommand, index: number) {
  const key = keyIn(command, page.value?.row_keys?.[index] ?? {})
  if (key !== null) await rowCommands.runCommand(command, key)
}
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
  await refresh()
})
</script>

<template>
  <div class="row-cards">
    <div class="row-cards__head">
      <span class="row-cards__details">
        <template v-if="fromTable">{{ t("content.documents.from_table") }}</template>
      </span>
      <div class="row-cards__commands">
        <!-- What the source offers over these rows, as over the table's (D79). -->
        <template
          v-for="action in overRows.actions.value"
          :key="action.name"
        >
          <AppIconButton
            v-if="action.icon"
            :icon="action.icon"
            :variant="action.destructive ? 'danger-quiet' : 'quiet'"
            :tooltip="action.label"
            :data-testid="`row-cards-action-${action.name}`"
            @click="openAction = action"
          />
          <AppButton
            v-else
            :variant="action.destructive ? 'danger-quiet' : 'quiet'"
            size="sm"
            :label="action.label"
            :data-testid="`row-cards-action-${action.name}`"
            @click="openAction = action"
          />
        </template>
        <AppToolbarRule v-if="overRows.actions.value.length > 0" />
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
        <template #actions>
          <!-- What the row offers in the grid's corner (D70), on its card. -->
          <AppIconButton
            v-for="command in commandsOf(index)"
            :key="command.name"
            :icon="command.icon"
            :variant="command.destructive ? 'danger-quiet' : 'quiet'"
            :tooltip="tipOf(command.title, command.description)"
            :disable="rowCommands.pending.value"
            :data-testid="`row-card-command-${command.name}-${index}`"
            @click="runCommand(command, index)"
          />
        </template>
        <DocumentCard
          :view="view"
          @open="openLinked"
        />
      </DocumentEntry>
    </div>

    <ActionDialog
      v-if="openAction !== null"
      :command="openAction"
      :connector-id="connectorId"
      :node-ids="[nodeId]"
      :node-label="title"
      @update:command="openAction = $event"
      @done="overRows.done"
    />
    <!-- A report of names and values is one card of all of it: no pages. -->
    <DocumentsPager
      v-if="page?.single !== true"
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
