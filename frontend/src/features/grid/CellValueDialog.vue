<script setup lang="ts">
import { computed } from "vue"

import type { ColumnType } from "@/client"
import CodeEditor from "@/features/content/CodeEditor.vue"
import {
  editorLineHeight,
  MAX_EDITOR_FONT_SIZE,
  MIN_EDITOR_FONT_SIZE,
} from "@/features/content/editorFontSize"
import { useEditorFontSize } from "@/features/content/useEditorFontSize"
import { copyText } from "@/shared/clipboard"
import { t } from "@/shared/i18n"
import {
  appIcons,
  AppButton,
  AppCopyButton,
  AppDateTimePicker,
  AppIconButton,
  AppToolbarRule,
  useToast,
} from "@/shared/ui"
import { WindowDialog } from "@/shared/windows"

import {
  cellEditorSurface,
  dateTimeColumnKind,
  formatJsonText,
  inputHint,
  type DateTimeColumnKind,
} from "./model"

const props = defineProps<{
  modelValue: boolean
  columnName: string
  columnType: ColumnType
  value: string
  /** The kind this page's values in a text column are shaped as, when the grid judged one (model.ts). */
  detectedDateTimeKind?: DateTimeColumnKind | null
}>()

const emit = defineEmits<{ "update:modelValue": [value: boolean] }>()
const toast = useToast()

// A JSON value gets the surface an editable one gets (D24): the code editor,
// read-only and laid out over lines, tokens copied verbatim so a number's
// digits survive (D23). That is how a Parquet list, struct or map arrives —
// category json, one compact line — which read as a single line of text here.
const isJson = computed(() => cellEditorSurface(props.columnType, props.value) === "json")
// The same judgements as the cell editor's picker (D24): the column's own
// kind first, then the page's verdict for a text column. The viewer's
// calendar is for looking — no pick is listened for below, so the text on
// screen and what Copy copies stay the source's.
const dateTimeKind = computed(
  () => dateTimeColumnKind(props.columnType, props.value) ?? props.detectedDateTimeKind ?? null
)
const shown = computed(() => (isJson.value ? formatJsonText(props.value) : props.value))
const filename = computed(() => `${props.columnName}.json`)

/** The reader's editor text size, the file and console editors' own (D48), on
 *  both surfaces: the code editor takes it as its size, plain text at it and
 *  at the line it stands on. */
const { editorFontSize, largerText, smallerText } = useEditorFontSize()
const valueStyle = computed(() => ({
  fontSize: `${editorFontSize.value}px`,
  lineHeight: `${editorLineHeight(editorFontSize.value)}px`,
}))

async function copyValue() {
  try {
    // What is on screen, as the cell editor's copy button does: for JSON the
    // laid-out text, for anything else the value as it stands.
    await copyText(shown.value, { from: "grid", detail: props.columnName })
  } catch {
    toast.error(t("grid.cell_viewer.copy_failed"))
  }
}
</script>

<template>
  <WindowDialog
    :model-value="modelValue"
    :title="`${columnName} — ${columnType.sql}`"
    :size="isJson ? 'wide-form' : 'lg'"
    sizing="stable"
    data-testid="grid-viewer"
    @update:model-value="emit('update:modelValue', $event)"
  >
    <div
      class="cell-value-dialog"
      :class="{ 'cell-value-dialog--code': isJson }"
    >
      <div class="cell-value-dialog__head">
        <span class="cell-value-dialog__hint">
          {{ columnType.sql }} — {{ inputHint(columnType) }}
        </span>
        <!-- A moment's calendar, a rule, then smaller, larger, a rule, then
             Copy at the head's right end, as in the cell editor: showing the
             day, the reader size (D48) and copying are ways of reading, so
             they stand with the type line, not beside Close. No listener on
             the picker: a pick there changes nothing here. -->
        <div class="cell-value-dialog__tools">
          <AppDateTimePicker
            v-if="dateTimeKind !== null && !isJson"
            :mode="dateTimeKind"
            :model-value="value"
            :tooltip="t('grid.cell_viewer.show_moment')"
            data-testid="grid-viewer-date-time-picker"
          />
          <AppToolbarRule v-if="dateTimeKind !== null && !isJson" />
          <AppIconButton
            :icon="appIcons.textDecrease"
            :tooltip="t('content.editor.smaller_text')"
            :disable="editorFontSize <= MIN_EDITOR_FONT_SIZE"
            data-testid="grid-viewer-text-smaller"
            @click="smallerText"
          />
          <AppIconButton
            :icon="appIcons.textIncrease"
            :tooltip="t('content.editor.larger_text')"
            :disable="editorFontSize >= MAX_EDITOR_FONT_SIZE"
            data-testid="grid-viewer-text-larger"
            @click="largerText"
          />
          <AppToolbarRule />
          <AppCopyButton
            :tooltip="t('grid.cell_viewer.copy')"
            data-testid="grid-viewer-copy"
            @click="copyValue"
          />
        </div>
      </div>
      <CodeEditor
        v-if="isJson"
        :model-value="shown"
        :filename="filename"
        language-hint="json"
        validation="json"
        readonly
        :font-size="editorFontSize"
        wrap
        class="cell-value-dialog__editor"
        data-testid="grid-viewer-value"
      />
      <pre
        v-else
        class="cell-value-dialog__value"
        :style="valueStyle"
        data-testid="grid-viewer-value"
      >{{ value }}</pre>
    </div>
    <template #actions>
      <AppButton
        :label="t('catalog.common.close')"
        @click="emit('update:modelValue', false)"
      />
    </template>
  </WindowDialog>
</template>

<style scoped>
.cell-value-dialog {
  padding: var(--dp-space-4);
}
.cell-value-dialog__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--dp-space-3);
  margin-bottom: var(--dp-space-3);
}
.cell-value-dialog__hint {
  color: var(--dp-text-muted);
  font-size: var(--dp-font-size-sm);
}
.cell-value-dialog__tools {
  display: flex;
  align-items: center;
  gap: var(--dp-space-half);
  flex: none;
}
.cell-value-dialog--code {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-height: 0;
}
/* A document, not a field: it takes the height the window can spare and
   scrolls inside itself, as in the cell editor. */
.cell-value-dialog__editor {
  flex: 1;
  min-height: 0;
}
.cell-value-dialog__value {
  margin: 0;
  overflow-wrap: anywhere;
  white-space: pre-wrap;
}
</style>
