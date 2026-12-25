<script setup lang="ts">
import { appIcons } from "@/shared/ui"
import { computed, ref } from "vue"

import type { ContentRequest } from "@/client"
import CodeEditor from "@/features/content/CodeEditor.vue"
import { useContent } from "@/features/content/api"
import { MAX_EDITOR_FONT_SIZE, MIN_EDITOR_FONT_SIZE } from "@/features/content/editorFontSize"
import { useEditorFontSize } from "@/features/content/useEditorFontSize"
import ReadAloudButton from "@/features/speech/ReadAloudButton.vue"
import TranslateButton from "@/features/translate/TranslateButton.vue"
import SourceErrorBanner from "@/features/sshKeys/SourceErrorBanner.vue"
import PanelCommands from "@/features/workspace/PanelCommands.vue"
import { useReloadable } from "@/features/workspace/reloadable"
import { useWorkspaceActions } from "@/features/workspace/state"
import { errorKindOf, messageOf } from "@/shared/api/errors"
import { t } from "@/shared/i18n"
import { AppBanner, AppIconButton, AppSpinner, AppToolbarRule } from "@/shared/ui"

const props = defineProps<{
  panelId: string
  connectorId: string
  nodeId: string
  title: string
  connectorName: string
  adapterType: string
  tableTitle?: string
}>()

const connectorId = computed(() => props.connectorId)
const request = computed<ContentRequest>(() => ({
  node_id: props.nodeId,
  representation: "sql",
}))
const content = useContent(connectorId, request)
const errorKind = computed(() => errorKindOf(content.error.value))
const workspace = useWorkspaceActions()
/** The editor itself, read for its selection (D556). */
const code = ref<InstanceType<typeof CodeEditor> | null>(null)

function selectedText(): string {
  return code.value?.selectedText?.() ?? ""
}
/** The reader's text size, every other editor's own (D48): read-only here too. */
const { editorFontSize, largerText, smallerText } = useEditorFontSize()
const ddl = computed(() => (content.data.value?.kind === "sql" ? content.data.value : null))
/** The selection as the editor reports it, for the translate button (D556). */
const editorSelection = ref({ from: 0, to: 0 })
const selected = computed(() => {
  const text = ddl.value?.text ?? ""
  const from = Math.min(editorSelection.value.from, text.length)
  const to = Math.min(editorSelection.value.to, text.length)
  return from <= to ? text.slice(from, to) : ""
})
const error = computed(() =>
  content.isError.value ? messageOf(content.error.value, t("content.sql.could_not_read")) : ""
)

useReloadable(() => props.panelId, async () => {
  await content.refetch()
})

function showTable() {
  workspace.openRows({
    connectorId: props.connectorId,
    nodeId: props.nodeId,
    title: props.title,
    connectorName: props.connectorName,
    adapterType: props.adapterType,
    describable: true,
  })
}
</script>

<template>
  <div class="sql-panel">
    <div class="sql-panel__head">
      <span class="sql-panel__kind">{{ t("content.sql.kind") }}</span>
      <div class="sql-panel__actions">
        <ReadAloudButton
          v-if="ddl"
          :text="ddl.text"
          :listen-label="t('content.sql.listen')"
          testid="sql-listen"
        />
        <TranslateButton
          v-if="ddl"
          :get-selection="selectedText"
          :selection="selected"
          testid="sql-translate"
        />
        <AppToolbarRule v-if="ddl" />
        <AppIconButton
          v-if="ddl"
          :icon="appIcons.textDecrease"
          :tooltip="t('content.editor.smaller_text')"
          :disable="editorFontSize <= MIN_EDITOR_FONT_SIZE"
          data-testid="sql-text-smaller"
          @click="smallerText"
        />
        <AppIconButton
          v-if="ddl"
          :icon="appIcons.textIncrease"
          :tooltip="t('content.editor.larger_text')"
          :disable="editorFontSize >= MAX_EDITOR_FONT_SIZE"
          data-testid="sql-text-larger"
          @click="largerText"
        />
        <template v-if="tableTitle">
          <AppToolbarRule v-if="ddl" />
          <AppIconButton
            :icon="appIcons.gridOn"
            :tooltip="tableTitle"
            data-testid="sql-view-table"
            @click="showTable"
          />
        </template>
        <AppToolbarRule v-if="ddl || tableTitle" />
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
      data-testid="sql-error"
    >
      {{ error }}
    </SourceErrorBanner>
    <AppSpinner v-else-if="content.isPending.value" />
    <div
      v-else-if="ddl"
      class="sql-panel__body"
    >
      <AppBanner
        v-if="ddl.notice"
        tone="warning"
        class="sql-panel__notice"
        data-testid="sql-notice"
      >
        {{ ddl.notice }}
      </AppBanner>
      <CodeEditor
        ref="code"
        :model-value="ddl.text"
        :filename="`${title}.sql`"
        :font-size="editorFontSize"
        language-hint="sql"
        readonly
        bare
        class="sql-panel__editor dp-panel-scroll"
        data-testid="sql-editor"
        @update:selection="editorSelection = $event"
      />
    </div>
  </div>
</template>

<style scoped>
.sql-panel {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-height: 0;
  padding: var(--dp-space-1);
}
.sql-panel__actions {
  display: flex;
  align-items: center;
  gap: var(--dp-space-half);
}
.sql-panel__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  min-height: 40px;
  padding: 0 var(--dp-space-2);
  border-bottom: 1px solid var(--dp-border-faint);
}
.sql-panel__kind {
  color: var(--dp-text-muted);
  font-size: var(--dp-font-size-xs);
}
.sql-panel__body {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-height: 0;
  padding: var(--dp-space-2) 0 0;
}
.sql-panel__notice {
  flex: none;
  margin-bottom: var(--dp-space-2);
}
.sql-panel__editor {
  flex: 1;
  min-height: 0;
}
</style>
