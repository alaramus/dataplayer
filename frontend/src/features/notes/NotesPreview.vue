<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, useTemplateRef, watch } from "vue"

import CodeEditor from "@/features/content/CodeEditor.vue"
import { MAX_EDITOR_FONT_SIZE, MIN_EDITOR_FONT_SIZE } from "@/features/content/editorFontSize"
import { useEditorFontSize } from "@/features/content/useEditorFontSize"
import DictateButton from "@/features/speech/DictateButton.vue"
import ReadAloudButton from "@/features/speech/ReadAloudButton.vue"
import { useDictation } from "@/features/speech/dictation"
import TranslateButton from "@/features/translate/TranslateButton.vue"
import { newId } from "@/shared/ids"
import { currentLanguage, t } from "@/shared/i18n"
import { formatDateTime } from "@/shared/i18n/format"
import { AppBanner, AppButton, AppCheckbox, AppEmptyState, AppIconButton, AppInput, AppMenu, AppSpinner, AppToolbarRule, appIcons, useConfirm, useToast } from "@/shared/ui"

import { noteHeading, useNotes } from "./notes"
import type { Note } from "./notes"
import { sortNotes } from "./sort"
import type { NoteSort } from "./sort"

const { notes, ready, loading, loadError, reloadList, failure, save, remove, flush, retry, reload } = useNotes()
const confirm = useConfirm()
const toast = useToast()
const titleField = useTemplateRef<InstanceType<typeof AppInput>>("title-field")
const draft = ref<Note | null>(null)
const code = useTemplateRef<InstanceType<typeof CodeEditor>>("code")
const { editorFontSize, largerText, smallerText } = useEditorFontSize()
let dictationNoteId: string | null = null
const dictation = useDictation((heard) => {
  if (draft.value?.id === dictationNoteId) code.value?.writeSpeech(heard)
})

function startDictation() {
  dictationNoteId = draft.value?.id ?? null
  code.value?.startSpeech()
}

/** The selection CodeMirror holds, for the translate button (D556). */
function selectedText(): string {
  return code.value?.selectedText?.() ?? ""
}

/** The same selection, as the editor reports it. */
const editorSelection = ref({ from: 0, to: 0 })
const bodySelected = computed(() => {
  const text = draft.value?.body ?? ""
  const from = Math.min(editorSelection.value.from, text.length)
  const to = Math.min(editorSelection.value.to, text.length)
  return from <= to ? text.slice(from, to) : ""
})

watch(() => draft.value?.id, () => {
  dictationNoteId = null
  dictation.stop()
}, { flush: "sync" })
onBeforeUnmount(() => {
  dictationNoteId = null
  dictation.stop()
  flush()
})

watch(notes, (items) => {
  const current = draft.value
  const saved = items.find((item) => item.id === current?.id)
  if (current && saved && current.title === saved.title && current.body === saved.body) {
    draft.value = { ...current, revision: saved.revision, updatedAt: saved.updatedAt }
  }
})
const selected = ref(new Set<string>())
const sort = ref<NoteSort>("date_desc")
const filter = ref("")
const filterOpen = ref(false)
const bar = useTemplateRef<HTMLElement>("bar")
const sortOptions = computed<{ name: NoteSort; label: string }[]>(() => [
  { name: "date_desc", label: t("notes.sort_date_desc") },
  { name: "date_asc", label: t("notes.sort_date_asc") },
  { name: "name_asc", label: t("notes.sort_name_asc") },
  { name: "name_desc", label: t("notes.sort_name_desc") },
])
const sortItems = computed(() => sortOptions.value.map((option) => ({
  ...option,
  icon: sort.value === option.name ? appIcons.check : undefined,
})))

function selectSort(name: string) {
  const option = sortOptions.value.find((item) => item.name === name)
  if (option) sort.value = option.name
}

// A new, empty draft is visible in the list immediately. It enters the history
// once something is written in it.
const shown = computed(() => {
  const current = draft.value
  const items = current && !notes.value.some((note) => note.id === current.id)
    ? [current, ...notes.value]
    : notes.value
  return sortNotes(items, sort.value, currentLanguage(), t("notes.untitled"))
})

const filtered = computed(() => {
  const language = currentLanguage()
  const query = filter.value.trim().toLocaleLowerCase(language)
  if (!query) return shown.value
  return shown.value.filter((note) =>
    (noteHeading(note) || t("notes.untitled")).toLocaleLowerCase(language).includes(query)
  )
})

// Only visible notes can be selected for deletion.
watch(filtered, (items) => {
  const visible = new Set(items.map((note) => note.id))
  selected.value = new Set([...selected.value].filter((id) => visible.has(id)))
})

function selectNote(id: string, checked: boolean) {
  if (checked) selected.value.add(id)
  else selected.value.delete(id)
}

const allSelected = computed(() => filtered.value.length > 0 && filtered.value.every((note) => selected.value.has(note.id)))
const partlySelected = computed(() => !allSelected.value && filtered.value.some((note) => selected.value.has(note.id)))

function selectAll(checked: boolean) {
  selected.value = checked ? new Set(filtered.value.map((note) => note.id)) : new Set()
}

async function openFilter() {
  filterOpen.value = true
  await nextTick()
  bar.value?.querySelector("input")?.focus()
}

async function closeFilter() {
  filter.value = ""
  filterOpen.value = false
  await nextTick()
  bar.value?.querySelector<HTMLElement>('[data-testid="notes-filter-open"]')?.focus()
}

function onBarEscape(event: KeyboardEvent) {
  if (!filterOpen.value) return
  event.stopPropagation()
  void closeFilter()
}

async function newNote() {
  flush()
  filter.value = ""
  filterOpen.value = false
  draft.value = { id: newId(), title: "", body: "", updatedAt: Date.now(), revision: 0 }
  await nextTick()
  titleField.value?.nativeElement()?.focus()
}

function edit(note: Note) {
  flush()
  draft.value = { ...note }
}

function changeTitle(title: string) {
  if (draft.value === null) return
  draft.value = { ...draft.value, title, updatedAt: Date.now() }
  save(draft.value)
}

function changeBody(body: string) {
  if (draft.value === null) return
  draft.value = { ...draft.value, body, updatedAt: Date.now() }
  save(draft.value)
}

async function deleteSelected() {
  const ids = new Set(selected.value)
  if (ids.size === 0) return
  const multiple = ids.size > 1
  const yes = await confirm({
    title: t(multiple ? "notes.delete_many_title" : "notes.delete_title"),
    message: t(multiple ? "notes.delete_many_message" : "notes.delete_message"),
    confirmLabel: t("notes.delete"),
    danger: true,
  })
  if (!yes) return
  try {
    await remove(ids)
    if (draft.value && ids.has(draft.value.id)) draft.value = null
    selected.value = new Set()
  } catch {
    toast.error(t("notes.delete_failed"))
  }
}

async function reloadFailed() {
  const failed = failure.value
  if (!failed) return
  const yes = await confirm({
    title: t("notes.discard_title"),
    message: t("notes.discard_message"),
    confirmLabel: t("notes.reload"),
    danger: true,
  })
  if (!yes) return
  try {
    const note = await reload(failed.id)
    if (draft.value?.id === failed.id) draft.value = note
  } catch {
    toast.error(t("notes.load_failed"))
  }
}
</script>

<template>
  <div
    class="notes-preview"
    data-testid="notes-preview"
  >
    <nav
      class="notes-preview__contents"
      :aria-label="t('notes.history')"
      data-testid="notes-contents"
    >
      <div
        ref="bar"
        class="notes-preview__bar"
        role="toolbar"
        @keydown.esc="onBarEscape"
      >
        <template v-if="filterOpen">
          <AppInput
            v-model="filter"
            :placeholder="t('notes.filter')"
            :aria-label="t('notes.filter')"
            autocomplete="off"
            compact
            class="notes-preview__filter-input"
            data-testid="notes-filter"
          />
          <AppIconButton
            :icon="appIcons.close"
            :tooltip="t('notes.close_filter')"
            data-testid="notes-filter-close"
            @click="closeFilter"
          />
        </template>
        <template v-else>
          <AppCheckbox
            :model-value="allSelected"
            :indeterminate="partlySelected"
            :disable="filtered.length === 0"
            :aria-label="t('notes.select_all')"
            dense
            data-testid="notes-select-all"
            @update:model-value="selectAll"
          />
          <div class="notes-preview__commands">
            <AppIconButton
              :icon="appIcons.add"
              :tooltip="t('notes.new_note')"
              :disable="!ready"
              data-testid="notes-new"
              @click="newNote"
            />
            <AppToolbarRule />
            <AppIconButton
              :icon="appIcons.search"
              :tooltip="t('notes.filter')"
              data-testid="notes-filter-open"
              @click="openFilter"
            />
            <span>
              <AppIconButton
                :icon="appIcons.sort"
                :tooltip="t('notes.sort')"
                data-testid="notes-sort"
              />
              <AppMenu
                :items="sortItems"
                @select="selectSort"
              />
            </span>
            <AppToolbarRule />
            <AppIconButton
              :icon="appIcons.deleteOutline"
              :tooltip="t('notes.delete')"
              variant="danger-quiet"
              :disable="selected.size === 0"
              data-testid="notes-delete"
              @click="deleteSelected"
            />
          </div>
        </template>
      </div>
      <AppSpinner v-if="loading" />
      <AppEmptyState
        v-else-if="shown.length === 0"
        :icon="appIcons.notes"
        :text="t('notes.empty')"
        inset
      />
      <AppEmptyState
        v-else-if="filtered.length === 0"
        :icon="appIcons.search"
        :text="t('notes.no_matches')"
        inset
      />
      <ul
        v-else
        class="notes-preview__list"
      >
        <li
          v-for="note in filtered"
          :key="note.id"
          class="notes-preview__entry"
          :class="{ 'notes-preview__entry--current': draft?.id === note.id }"
          data-testid="notes-item"
        >
          <AppCheckbox
            :model-value="selected.has(note.id)"
            :aria-label="noteHeading(note) || t('notes.untitled')"
            dense
            data-testid="notes-check"
            @update:model-value="selectNote(note.id, $event)"
          />
          <button
            type="button"
            class="notes-preview__open"
            :aria-current="draft?.id === note.id ? 'true' : undefined"
            @click="edit(note)"
          >
            <span class="notes-preview__name">{{ noteHeading(note) || t("notes.untitled") }}</span>
          </button>
        </li>
      </ul>
    </nav>
    <div class="notes-preview__body">
      <AppBanner
        v-if="loadError"
        tone="error"
      >
        {{ t("notes.load_failed") }}
        <template #action>
          <AppButton
            variant="quiet"
            size="sm"
            :label="t('notes.retry')"
            @click="reloadList()"
          />
        </template>
      </AppBanner>
      <AppBanner
        v-if="failure"
        tone="error"
      >
        {{ t(failure.conflict ? "notes.conflict" : "notes.save_failed") }}
        <template #action>
          <AppButton
            v-if="failure.conflict"
            variant="quiet"
            size="sm"
            :label="t('notes.reload')"
            @click="reloadFailed"
          />
          <AppButton
            v-else
            variant="quiet"
            size="sm"
            :label="t('notes.retry')"
            @click="retry(failure.id)"
          />
        </template>
      </AppBanner>
      <div
        v-if="draft === null"
        class="notes-preview__blank"
      >
        <AppEmptyState
          :icon="appIcons.notes"
          :text="t('notes.select_note')"
        />
      </div>
      <template v-else>
        <div class="notes-preview__editor">
          <div class="notes-preview__head">
            <AppInput
              ref="title-field"
              :model-value="draft.title"
              :placeholder="t('notes.title')"
              :aria-label="t('notes.title')"
              :disable="!ready"
              maxlength="255"
              compact
              framed
              class="notes-preview__title"
              data-testid="notes-title"
              @update:model-value="changeTitle"
            />
            <div class="notes-preview__tools">
              <ReadAloudButton
                :key="draft.id"
                :text="draft.body"
                :disable="!draft.body.trim()"
                :listen-label="t('notes.listen')"
                testid="notes-listen"
              />
              <DictateButton
                :dictation="dictation"
                testid="notes-dictate"
                @start="startDictation"
              />
              <TranslateButton
                :get-selection="selectedText"
                :selection="bodySelected"
                testid="notes-translate"
              />
              <AppToolbarRule />
              <AppIconButton
                :icon="appIcons.textDecrease"
                :tooltip="t('content.editor.smaller_text')"
                :disable="editorFontSize <= MIN_EDITOR_FONT_SIZE"
                data-testid="notes-text-smaller"
                @click="smallerText"
              />
              <AppIconButton
                :icon="appIcons.textIncrease"
                :tooltip="t('content.editor.larger_text')"
                :disable="editorFontSize >= MAX_EDITOR_FONT_SIZE"
                data-testid="notes-text-larger"
                @click="largerText"
              />
            </div>
          </div>
          <CodeEditor
            :key="draft.id"
            ref="code"
            :model-value="draft.body"
            :placeholder="t('notes.body')"
            :aria-label="t('notes.body')"
            :readonly="!ready"
            filename="note.txt"
            :font-size="editorFontSize"
            bare
            wrap
            class="notes-preview__text"
            data-testid="notes-body"
            @update:model-value="changeBody"
            @update:selection="editorSelection = $event"
          />
        </div>
      </template>
      <div
        v-if="draft"
        class="notes-preview__foot"
        data-testid="notes-modified"
      >
        {{ t("notes.last_modified") }}
        <time :datetime="new Date(draft.updatedAt).toISOString()">{{ formatDateTime(draft.updatedAt) }}</time>
      </div>
    </div>
  </div>
</template>

<style scoped>
.notes-preview {
  flex: 1;
  min-height: 0;
  display: flex;
}
.notes-preview__contents {
  flex: 0 0 var(--dp-side-column-width);
  min-width: 0;
  max-width: var(--dp-side-column-width);
  min-height: 0;
  display: flex;
  flex-direction: column;
  border-inline-end: 1px solid var(--dp-border-faint);
}
.notes-preview__bar {
  flex: none;
  display: flex;
  align-items: center;
  gap: var(--dp-space-1);
  padding: var(--dp-space-2);
  border-bottom: 1px solid var(--dp-border);
}
.notes-preview__commands {
  display: flex;
  align-items: center;
  gap: var(--dp-space-1);
  margin-inline-start: auto;
}
.notes-preview__filter-input {
  flex: 1;
  min-width: 0;
}
.notes-preview__list {
  flex: 1;
  min-width: 0;
  min-height: 0;
  overflow-x: hidden;
  overflow-y: auto;
  overscroll-behavior: contain;
  padding: 0;
  margin: 0;
  list-style: none;
}
.notes-preview__entry {
  display: flex;
  align-items: center;
  min-width: 0;
  width: 100%;
  min-height: var(--dp-row-height);
  padding-inline-start: var(--dp-space-2);
  background: transparent;
}
.notes-preview__open {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  padding: var(--dp-space-2);
  border: 0;
  background: transparent;
  color: var(--dp-text);
  font: inherit;
  text-align: start;
  cursor: pointer;
}
.notes-preview__entry:hover {
  background: var(--dp-hover);
}
.notes-preview__open:focus-visible {
  outline: 1px solid var(--dp-focus-border);
}
.notes-preview__entry--current {
  background: var(--dp-tab-current);
}
.notes-preview__name {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.notes-preview__name {
  font-weight: 500;
}
.notes-preview__foot {
  color: var(--dp-text-muted);
  font-size: var(--dp-font-size-sm);
}
.notes-preview__body {
  flex: 1;
  min-width: 0;
  min-height: 0;
  display: flex;
  flex-direction: column;
  padding: var(--dp-space-3) var(--dp-space-4);
}
.notes-preview__blank {
  flex: 1;
  display: flex;
  align-items: center;
  justify-content: center;
}
.notes-preview__head {
  display: flex;
  align-items: center;
  gap: var(--dp-space-2);
}
.notes-preview__title {
  flex: 0 1 50%;
  min-width: 0;
}
.notes-preview__tools {
  flex: none;
  display: flex;
  align-items: center;
  margin-inline-start: auto;
  gap: var(--dp-space-1);
}
.notes-preview__editor {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
  gap: var(--dp-space-2);
}
.notes-preview__title :deep(.q-field__native) {
  font-size: var(--dp-font-size);
  font-weight: 400;
}
.notes-preview__text {
  flex: 1 1 0;
  height: 0;
  min-height: 0;
}
.notes-preview__title :deep(input::placeholder),
.notes-preview__text :deep(.cm-placeholder) {
  color: var(--dp-text-muted);
}
.notes-preview__foot {
  border-top: 1px solid var(--dp-border);
  padding-top: var(--dp-space-2);
}
</style>
