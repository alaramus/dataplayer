<script setup lang="ts">
import { appIcons } from "@/shared/ui"
import { computed, onBeforeUnmount, ref, watch } from "vue"

import type { EditorContent, EditorContentRequest } from "@/client"
import CodeEditor from "@/features/content/CodeEditor.vue"
import { useEditorContent, useUpdateContent } from "@/features/content/api"
import { MAX_EDITOR_FONT_SIZE, MIN_EDITOR_FONT_SIZE } from "@/features/content/editorFontSize"
import { useEditorFontSize } from "@/features/content/useEditorFontSize"
import DictateButton from "@/features/speech/DictateButton.vue"
import TranslateButton from "@/features/translate/TranslateButton.vue"
import ReadAloudButton from "@/features/speech/ReadAloudButton.vue"
import { useDictation } from "@/features/speech/dictation"
import SourceErrorBanner from "@/features/sshKeys/SourceErrorBanner.vue"
import PanelCommands from "@/features/workspace/PanelCommands.vue"
import { useReloadable } from "@/features/workspace/reloadable"
import { useClosable } from "@/features/workspace/closable"
import { useWorkspaceActions } from "@/features/workspace/state"
import { errorKindOf, messageOf, statusOf } from "@/shared/api/errors"
import { t } from "@/shared/i18n"
import {
  AppBanner,
  AppButton,
  AppIconButton,
  AppSpinner,
  AppToolbarRule,
  useConfirm,
  useToast,
} from "@/shared/ui"

const props = defineProps<{
  panelId: string
  connectorId: string
  nodeId: string
  title: string
  connectorName: string
  adapterType: string
  representation: "text" | "json" | "jsonl"
  tableTitle?: string
  cardsTitle?: string
}>()

const connectorId = computed(() => props.connectorId)
const request = computed<EditorContentRequest>(() => ({ node_id: props.nodeId }))
const editor = useEditorContent(connectorId, request)
const errorKind = computed(() => errorKindOf(editor.error.value))
const updateContent = useUpdateContent(connectorId)
const workspace = useWorkspaceActions()
const toast = useToast()
const confirm = useConfirm()

const draft = ref("")
const baseline = ref("")
const loadedVersion = ref<string | null>(null)
const saveError = ref("")
const saveConflict = ref(false)

/** The editor itself, which is where words spoken go (D138). */
const code = ref<InstanceType<typeof CodeEditor> | null>(null)
const dictation = useDictation((heard) => code.value?.writeSpeech(heard))
onBeforeUnmount(() => dictation.stop())

/** The selection CodeMirror holds, for the translate button beside Listen (D556). */
function selectedText(): string {
  return code.value?.selectedText?.() ?? ""
}

/**
 * The same selection as the editor reports it (its own state, on the change):
 * the button's enabled state follows it without waiting for the document's
 * selection event, whose order against the editor's own sync is not ours
 * to rely on.
 */
const editorSelection = ref({ from: 0, to: 0 })
const selected = computed(() => {
  const from = Math.min(editorSelection.value.from, draft.value.length)
  const to = Math.min(editorSelection.value.to, draft.value.length)
  return from <= to ? draft.value.slice(from, to) : ""
})

const dirty = computed(() => draft.value !== baseline.value)
useClosable(props.panelId, async () => {
  if (updateContent.isPending.value) {
    toast.info(t("content.editor.wait_for_save"))
    return false
  }
  return !dirty.value || await confirm({
    title: t("content.editor.discard_title"),
    message: t("content.editor.discard_message", { name: props.title }),
    confirmLabel: t("content.editor.discard_confirm"),
    danger: true,
  })
})
/**
 * How large the text is drawn, chosen in the head and kept for every editor
 * (D48). It is the reader's size, so a file that cannot be written offers
 * it too: there is still text to read.
 */
const { editorFontSize, largerText, smallerText } = useEditorFontSize()

const writable = computed(() => editor.data.value?.writable === true)
const canSave = computed(() => writable.value && loadedVersion.value !== null && dirty.value)
const error = computed(() =>
  editor.isError.value ? messageOf(editor.error.value, t("content.common.could_not_open_file")) : ""
)
/* Said the way a media panel says "PNG · 68 B": a format's name, in capitals
   only where it is an acronym. "TEXT" above an editor read as the one
   overline among the panels' meta lines. */
const kindLabel = computed(() => {
  if (props.representation === "jsonl") return t("content.editor.json_lines")
  if (props.representation === "text") return t("content.editor.plain_text")
  return props.representation.toUpperCase()
})

function hydrate(value: EditorContent) {
  draft.value = value.text
  baseline.value = value.text
  loadedVersion.value = value.version ?? null
  saveError.value = ""
  saveConflict.value = false
}

async function reload() {
  const result = await editor.refetch()
  if (result.data) hydrate(result.data)
}

// Re-reading would discard an edit that only exists here, so an unsaved
// document is left alone and the reason is said rather than guessed at.
useReloadable(() => props.panelId, async (why) => {
  if (dirty.value) {
    if (why !== "live") toast.info(t("content.editor.unsaved_before_reload"))
    return
  }
  await reload()
})

async function save() {
  const version = loadedVersion.value
  if (!canSave.value || version === null) return
  saveError.value = ""
  saveConflict.value = false
  const saved = draft.value
  try {
    const result = await updateContent.mutateAsync({
      node_id: props.nodeId,
      text: saved,
      version,
    })
    baseline.value = saved
    loadedVersion.value = result.version
    toast.success(t("content.editor.saved", { name: props.title }))
  } catch (cause) {
    saveError.value = messageOf(cause, t("content.editor.could_not_save"))
    saveConflict.value = statusOf(cause) === 409
  }
}

function showTable() {
  workspace.openRows({
    connectorId: props.connectorId,
    nodeId: props.nodeId,
    title: props.title,
    connectorName: props.connectorName,
    adapterType: props.adapterType,
    // A file has no structure to describe: its columns exist only in the
    // projection this tab is asking for.
    describable: false,
    // Said so the tab is drawn as the grid the catalog drew, rather than as
    // the folder its source is. The title is the source's own: this panel was
    // given it because the node declared a table.
    representations: props.tableTitle
      ? [{ kind: "table", title: props.tableTitle }]
      : undefined,
  })
}

/** The file's records as cards, in a tab of their own beside this one (D535). */
function showCards() {
  if (!props.cardsTitle) return
  workspace.openRepresentation({
    connectorId: props.connectorId,
    nodeId: props.nodeId,
    title: props.title,
    connectorName: props.connectorName,
    adapterType: props.adapterType,
    representations: [{ kind: "cards", title: props.cardsTitle }],
    describable: false,
  })
}

watch(
  () => editor.data.value,
  (value) => {
    // Only the first answer fills the editor: a later refetch must not take
    // back what is being typed.
    if (value && loadedVersion.value === null && !dirty.value) hydrate(value)
  },
  { immediate: true }
)
</script>

<template>
  <div class="content-panel">
    <div class="content-panel__head">
      <span class="content-panel__kind">{{ kindLabel }}</span>
      <div class="content-panel__actions">
        <!-- Save first, then the sound commands, then the text size: a rule
             between each group (D48). A file that cannot be written has no
             Save or dictation, and no rule is left standing before Listen. -->
        <AppButton
          v-if="writable"
          variant="primary"
          size="sm"
          layout="toolbar"
          class="content-panel__save"
          :icon="appIcons.save"
          :label="t('content.editor.save')"
          :loading="updateContent.isPending.value"
          :disable="!canSave"
          data-testid="content-save"
          @click="save"
        />
        <AppToolbarRule v-if="writable && editor.data.value" />
        <ReadAloudButton
          v-if="editor.data.value"
          :text="draft"
          :listen-label="t('content.editor.listen')"
          testid="content-listen"
        />
        <DictateButton
          v-if="writable"
          :dictation="dictation"
          testid="content-dictate"
          @start="code?.startSpeech()"
        />
        <TranslateButton
          v-if="editor.data.value"
          :get-selection="selectedText"
          :selection="selected"
          testid="content-translate"
        />
        <AppToolbarRule v-if="editor.data.value" />
        <AppIconButton
          v-if="editor.data.value"
          :icon="appIcons.textDecrease"
          :tooltip="t('content.editor.smaller_text')"
          :disable="editorFontSize <= MIN_EDITOR_FONT_SIZE"
          data-testid="content-text-smaller"
          @click="smallerText"
        />
        <AppIconButton
          v-if="editor.data.value"
          :icon="appIcons.textIncrease"
          :tooltip="t('content.editor.larger_text')"
          :disable="editorFontSize >= MAX_EDITOR_FONT_SIZE"
          data-testid="content-text-larger"
          @click="largerText"
        />
        <!-- Other readings of the file, each opening a tab of its own: icons
             named by the source's words, as a view's are (D424). -->
        <template v-if="cardsTitle || tableTitle">
          <AppToolbarRule v-if="editor.data.value || writable" />
          <AppIconButton
            v-if="cardsTitle"
            :icon="appIcons.viewAgenda"
            :tooltip="cardsTitle"
            data-testid="content-view-cards"
            @click="showCards"
          />
          <AppIconButton
            v-if="tableTitle"
            :icon="appIcons.gridOn"
            :tooltip="tableTitle"
            data-testid="content-view-table"
            @click="showTable"
          />
        </template>
        <AppToolbarRule v-if="editor.data.value || cardsTitle || tableTitle" />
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
      data-testid="content-error"
    >
      {{ error }}
    </SourceErrorBanner>

    <AppSpinner v-else-if="editor.isPending.value" />

    <div
      v-else-if="editor.data.value"
      class="content-panel__editor"
    >
      <AppBanner
        v-if="editor.data.value.reason"
        tone="warning"
        class="content-panel__notice"
        data-testid="content-notice"
      >
        {{ editor.data.value.reason }}
      </AppBanner>
      <AppBanner
        v-if="saveError"
        tone="error"
        class="content-panel__notice"
        data-testid="content-save-error"
      >
        {{ saveError }}
        <AppButton
          v-if="saveConflict"
          variant="quiet"
          size="sm"
          :label="t('content.editor.reload_file')"
          data-testid="content-reload"
          @click="reload"
        />
      </AppBanner>
      <CodeEditor
        ref="code"
        v-model="draft"
        class="content-panel__editor-control dp-panel-scroll"
        bare
        :filename="editor.data.value.filename"
        :language-hint="editor.data.value.language_hint"
        :validation="editor.data.value.validation"
        :readonly="!writable"
        :font-size="editorFontSize"
        data-testid="content-editor"
        @update:selection="editorSelection = $event"
      />
    </div>
  </div>
</template>

<style scoped>
.content-panel {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-height: 0;
  padding: var(--dp-space-1);
}
.content-panel__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  min-height: 40px;
  padding: 0 var(--dp-space-2);
  border-bottom: 1px solid var(--dp-border-faint);
}
.content-panel__actions {
  display: flex;
  align-self: stretch;
  align-items: center;
  gap: var(--dp-space-half);
}
.content-panel__kind {
  color: var(--dp-text-muted);
  font-size: var(--dp-font-size-xs);
}
/* Save keeps its own size in the row: squeezed, its label wrapped under its
   icon and grew the head, jumping as the panel narrowed. */
.content-panel__save {
  flex: none;
}
.content-panel__editor {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-height: 0;
  padding: var(--dp-space-2) 0 0;
}
.content-panel__notice {
  flex: none;
  margin-bottom: var(--dp-space-2);
}
.content-panel__editor-control {
  flex: 1;
  min-height: 0;
}
</style>
