<script setup lang="ts">
import { computed } from "vue"

import type { ColumnType } from "@/client"
import CodeEditor from "@/features/content/CodeEditor.vue"
import { copyText } from "@/shared/clipboard"
import { t } from "@/shared/i18n"
import { AppButton, AppCopyButton, useToast } from "@/shared/ui"
import { WindowDialog } from "@/shared/windows"

import { cellEditorSurface, formatJsonText } from "./model"

const props = defineProps<{
  modelValue: boolean
  columnName: string
  columnType: ColumnType
  value: string
}>()

const emit = defineEmits<{ "update:modelValue": [value: boolean] }>()
const toast = useToast()

// A JSON value gets the surface an editable one gets (D24): the code editor,
// read-only and laid out over lines, tokens copied verbatim so a number's
// digits survive (D23). That is how a Parquet list, struct or map arrives —
// category json, one compact line — which read as a single line of text here.
const isJson = computed(() => cellEditorSurface(props.columnType, props.value) === "json")
const shown = computed(() => (isJson.value ? formatJsonText(props.value) : props.value))
const filename = computed(() => `${props.columnName}.json`)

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
      <CodeEditor
        v-if="isJson"
        :model-value="shown"
        :filename="filename"
        language-hint="json"
        validation="json"
        readonly
        wrap
        class="cell-value-dialog__editor"
        data-testid="grid-viewer-value"
      />
      <pre
        v-else
        class="cell-value-dialog__value"
      >{{ value }}</pre>
    </div>
    <template #actions>
      <AppCopyButton
        :tooltip="t('grid.cell_viewer.copy')"
        data-testid="grid-viewer-copy"
        @click="copyValue"
      />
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
