<script setup lang="ts">
import { computed, ref, watch } from "vue"

import type { FetchColumn } from "@/client"
import CodeEditor from "@/features/content/CodeEditor.vue"
import { MAX_EDITOR_FONT_SIZE, MIN_EDITOR_FONT_SIZE } from "@/features/content/editorFontSize"
import { useEditorFontSize } from "@/features/content/useEditorFontSize"
import { copyText } from "@/shared/clipboard"
import { t } from "@/shared/i18n"
import {
  appIcons,
  AppBanner,
  AppButton,
  AppCheckbox,
  AppCopyButton,
  AppDateTimeInput,
  AppForm,
  AppIconButton,
  AppInput,
  AppSelect,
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
  column: FetchColumn
  value: string | null
  saving: boolean
  error: string
  /** The kind this page's values in a text column are shaped as, when the grid judged one (model.ts). */
  detectedDateTimeKind?: DateTimeColumnKind | null
}>()
const emit = defineEmits<{
  "update:modelValue": [value: boolean]
  save: [value: string | null]
}>()

const draft = ref("")
const isNull = ref(false)

// Decided by the value the editor opened with, not by the draft: typing a
// value into JSON (or out of it) must not swap the surface under the caret.
const surface = computed(() => cellEditorSurface(props.column.type, props.value))
// A typed column's own kind outranks the page verdict for a text one.
const dateTimeKind = computed(
  () => dateTimeColumnKind(props.column.type, props.value) ?? props.detectedDateTimeKind ?? null
)
const isCode = computed(() => surface.value === "json" || surface.value === "multiline")
const filename = computed(() =>
  surface.value === "json" ? `${props.column.name}.json` : `${props.column.name}.txt`
)

/** The reader's editor text size, the file and console editors' own (D48):
 *  the code surface steps it, a one-line field keeps the kit's size. */
const { editorFontSize, largerText, smallerText } = useEditorFontSize()

watch(
  () => [props.value, props.modelValue] as const,
  ([value]) => {
    draft.value =
      value === null
        ? ""
        : surface.value === "json"
          ? formatJsonText(value)
          : value
    isNull.value = value === null
  },
  { immediate: true }
)

const toast = useToast()

// What is on screen, edited or not: the draft is the value a save would
// write, and the button is disabled while NULL stands in its place.
async function copyValue() {
  try {
    await copyText(draft.value, { from: "grid", detail: props.column.name })
  } catch {
    toast.error(t("grid.cell_editor.copy_failed"))
  }
}

function save() {
  emit("save", isNull.value ? null : draft.value)
}
</script>

<template>
  <WindowDialog
    :model-value="modelValue"
    :title="t('grid.cell_editor.title', { column: column.name })"
    :size="isCode ? 'wide-form' : 'compact-form'"
    sizing="stable"
    data-testid="grid-cell-editor"
    @update:model-value="emit('update:modelValue', $event)"
  >
    <div
      v-if="isCode"
      class="cell-editor-dialog__code"
    >
      <!-- A JSON, long or multi-line value is a document, not a field: it is
           edited in the code editor the file and document screens use, with
           line numbers, wrapping and — for JSON — the language and its lint.
           A JSON value arrives laid out over lines (its tokens unchanged), so
           a one-line document can be read; what is typed from there is saved
           as typed. A refusal is said over the value, as a document editor
           says it (D48). -->
      <div class="cell-editor-dialog__head">
        <span class="cell-editor-dialog__hint">
          {{ column.type.sql }} — {{ inputHint(column.type) }}
        </span>
        <!-- Smaller, then larger, a rule, then Copy at the head's right end:
             the reader size (D48) and copying what is on screen are ways of
             reading, not of saving, so they stand with the type line and
             not beside Cancel and Save. -->
        <div class="cell-editor-dialog__tools">
          <AppIconButton
            :icon="appIcons.textDecrease"
            :tooltip="t('content.editor.smaller_text')"
            :disable="editorFontSize <= MIN_EDITOR_FONT_SIZE"
            data-testid="grid-edit-text-smaller"
            @click="smallerText"
          />
          <AppIconButton
            :icon="appIcons.textIncrease"
            :tooltip="t('content.editor.larger_text')"
            :disable="editorFontSize >= MAX_EDITOR_FONT_SIZE"
            data-testid="grid-edit-text-larger"
            @click="largerText"
          />
          <AppToolbarRule />
          <AppCopyButton
            :tooltip="t('grid.cell_editor.copy')"
            :disable="isNull || saving"
            data-testid="grid-edit-copy"
            @click="copyValue"
          />
        </div>
      </div>
      <AppBanner
        v-if="error"
        tone="error"
      >
        {{ error }}
      </AppBanner>
      <CodeEditor
        v-model="draft"
        :filename="filename"
        :language-hint="surface === 'json' ? 'json' : null"
        :validation="surface === 'json' ? 'json' : null"
        :readonly="isNull || saving"
        :font-size="editorFontSize"
        wrap
        class="cell-editor-dialog__editor"
        data-testid="grid-edit-value"
      />
      <AppCheckbox
        v-if="column.nullable === true"
        :model-value="isNull"
        :label="t('grid.cell_editor.set_null')"
        data-testid="grid-edit-null"
        @update:model-value="isNull = $event"
      />
    </div>
    <AppForm
      v-else
      layout="section"
    >
      <!-- What the source refused is said under the value it refused, as any
           field's error is, rather than in a banner above the whole form; and
           NULL, the alternative to a value, follows the value (D187). -->
      <AppSelect
        v-if="column.type.category === 'boolean'"
        :model-value="draft"
        :options="[
          { label: t('grid.cell_editor.true'), value: 'true' },
          { label: t('grid.cell_editor.false'), value: 'false' },
        ]"
        :label="t('grid.cell_editor.value')"
        :error="error"
        :disable="isNull || saving"
        data-testid="grid-edit-value"
        @update:model-value="draft = String($event)"
      />
      <!-- A moment keeps its one-line field and gains the kit's picker
           beside it: the picked day or time is written back in the
           spelling the cell arrived in (dateTime.ts), never as a UTC
           instant the column did not have. -->
      <AppDateTimeInput
        v-else-if="dateTimeKind !== null"
        :mode="dateTimeKind"
        :model-value="draft"
        :label="t('grid.cell_editor.value')"
        :hint="`${column.type.sql} — ${inputHint(column.type)}`"
        :error="error"
        :disable="isNull || saving"
        data-testid="grid-edit-value"
        @update:model-value="draft = $event"
      />
      <AppInput
        v-else
        :model-value="draft"
        :label="t('grid.cell_editor.value')"
        :hint="`${column.type.sql} — ${inputHint(column.type)}`"
        :error="error"
        :disable="isNull || saving"
        data-testid="grid-edit-value"
        @update:model-value="draft = $event"
      />
      <AppCheckbox
        v-if="column.nullable === true"
        :model-value="isNull"
        :label="t('grid.cell_editor.set_null')"
        data-testid="grid-edit-null"
        @update:model-value="isNull = $event"
      />
    </AppForm>
    <template #actions>
      <!-- Copy in the footer only where the head carries no tools: a field,
           not a document. -->
      <AppCopyButton
        v-if="!isCode"
        :tooltip="t('grid.cell_editor.copy')"
        :disable="isNull || saving"
        data-testid="grid-edit-copy"
        @click="copyValue"
      />
      <AppButton
        variant="quiet"
        :label="t('catalog.common.cancel')"
        :disable="saving"
        @click="emit('update:modelValue', false)"
      />
      <AppButton
        variant="primary"
        :label="t('catalog.common.save')"
        :loading="saving"
        data-testid="grid-edit-save"
        @click="save"
      />
    </template>
  </WindowDialog>
</template>

<style scoped>
.cell-editor-dialog__code {
  display: flex;
  flex-direction: column;
  gap: var(--dp-space-3);
  height: 100%;
  min-height: 0;
  padding: var(--dp-space-4);
}
.cell-editor-dialog__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--dp-space-3);
}
.cell-editor-dialog__hint {
  color: var(--dp-text-muted);
  font-size: var(--dp-font-size-sm);
}
.cell-editor-dialog__tools {
  display: flex;
  align-items: center;
  gap: var(--dp-space-half);
  flex: none;
}
/* A document, not a field: it takes the height the window can spare and
   scrolls inside itself. */
.cell-editor-dialog__editor {
  flex: 1;
  min-height: 0;
}
</style>
