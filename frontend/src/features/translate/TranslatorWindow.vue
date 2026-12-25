<script setup lang="ts">
import { computed, onBeforeUnmount, ref, useTemplateRef, watch } from "vue"

import type { TranslationBrief } from "@/client"
import { copyText } from "@/shared/clipboard"
import { messageOf } from "@/shared/api/errors"
import { t } from "@/shared/i18n"
import {
  AppButton,
  AppCopyButton,
  AppEmptyState,
  AppIconButton,
  AppInput,
  AppPopup,
  AppSpinner,
  appIcons,
  useConfirm,
  useToast,
} from "@/shared/ui"
import { WindowDialog } from "@/shared/windows"
import DictateButton from "@/features/speech/DictateButton.vue"
import ReadAloudButton from "@/features/speech/ReadAloudButton.vue"
import { SpeechWriter, useDictation } from "@/features/speech/dictation"
import { useReadAloud } from "@/features/speech/readAloud"

import { useDeleteTranslations, useRecordTranslation, useTranslationItems, wholeTranslation } from "./api"
import { useTranslationDefaults } from "./defaults"
import type { TranslationEngine } from "./engine"
import {
  alreadyRecorded,
  historyPreview,
  restoredSourceChoice,
  type RecordedText,
} from "./history"
import {
  AUTO_SOURCE,
  isRtlLanguage,
  swappedChoices,
  TRANSLATION_LANGUAGES,
} from "./languages"
import { useTranslationSession } from "./session"
import type { TranslationOutcome } from "./session"
import TranslationLanguageSelect from "./TranslationLanguageSelect.vue"
import TranslationStatus from "./TranslationStatus.vue"
import { useTranslatorWindow } from "./windows"

/**
 * The general translator (D556): two panels side by side, translated after
 * a pause in typing, with the source texts kept on the account — fifty of
 * them, newest first — in the history beside the clear button. A selection
 * translation never lands here; that window keeps nothing at all.
 */
const props = withDefaults(defineProps<{ engine?: TranslationEngine }>(), { engine: undefined })

const translatorWindow = useTranslatorWindow()
const toast = useToast()
const confirm = useConfirm()
const voice = useReadAloud()
const { defaults } = useTranslationDefaults()

const initial = defaults()
const sourceText = ref("")
const sourceChoice = ref(initial.source)
const target = ref(initial.target)

/** The history entry the current text belongs to, once one was kept. */
const currentEntry = ref<string | null>(null)
/** What that entry holds, so an unchanged text is not kept again. */
const recorded = ref<RecordedText | null>(null)
const record = useRecordTranslation()
/** The history popup beside the clear button, shut with the window. */
const historyOpen = ref(false)

async function keep(outcome: TranslationOutcome) {
  if (outcome.text.trim() === "" || alreadyRecorded(recorded.value, outcome.text, outcome.sourceLanguage)) {
    return
  }
  try {
    const brief = await record.mutateAsync({
      id: currentEntry.value,
      text: outcome.text,
      source_language: outcome.sourceLanguage,
    })
    currentEntry.value = brief.id
    recorded.value = { text: outcome.text, sourceLanguage: outcome.sourceLanguage }
  } catch {
    // Recording is quiet, as the copy history's is (D460): the translation
    // already succeeded, and its history is not worth an error over it.
  }
}

const session = useTranslationSession({
  text: sourceText,
  source: sourceChoice,
  target,
  debounceMs: 450,
  onTranslated: (outcome) => void keep(outcome),
  ...(props.engine === undefined ? {} : { engine: props.engine }),
})

const sourceLanguage = computed(
  () => session.effectiveSource.value ?? (sourceChoice.value === AUTO_SOURCE ? undefined : sourceChoice.value)
)

const field = useTemplateRef<InstanceType<typeof AppInput>>("field")

/**
 * Words spoken into the source (D138, D556): the field's caret is where
 * they go, revised in place until somebody types something of their own,
 * and heard in the source language in play — the chosen or detected one
 * where there is one, the browser's where the source is still automatic.
 */
const speech = new SpeechWriter()
/** Whether the change going through is this window's own dictation. */
let speechWriting = false
const dictation = useDictation(
  (heard) => writeSpeech(heard),
  undefined,
  () => sourceLanguage.value ?? navigator.language
)
onBeforeUnmount(() => dictation.stop())

function startSpeech() {
  const area = field.value?.nativeElement()
  if (!(area instanceof HTMLTextAreaElement)) return
  area.focus()
  speech.begin({ from: area.selectionStart, to: area.selectionEnd })
}

function writeSpeech(heard: string) {
  const area = field.value?.nativeElement()
  if (!(area instanceof HTMLTextAreaElement)) return
  const edit = speech.write(area.value.length, area.selectionStart, heard)
  speechWriting = true
  try {
    area.setRangeText(edit.text, edit.from, edit.to, "end")
    // The field's own event is what v-model hears, and setRangeText says nothing.
    area.dispatchEvent(new Event("input", { bubbles: true }))
  } finally {
    speechWriting = false
  }
}

/** Typing of one's own takes over the place dictation had. */
function onSourceText(value: string) {
  if (!speechWriting) speech.interrupt()
  sourceText.value = value
}

// Below the dictation on purpose: the immediate run reads `dictation`, which
// does not exist yet above its declaration (D556).
watch(
  () => translatorWindow.open.value,
  (open) => {
    if (!open) {
      voice.stop()
      dictation.stop()
      historyOpen.value = false
      // A closed translator starts empty next time: the text, its result
      // and the history entry it belonged to all go with the window, and
      // the session is run at once so no old translation flashes back.
      sourceText.value = ""
      currentEntry.value = null
      recorded.value = null
      void session.run()
      return
    }
    const next = defaults()
    sourceChoice.value = next.source
    target.value = next.target
  },
  { immediate: true }
)

/** Clearing the field ends the entry: the next text is a new one (D556). */
function clearText() {
  sourceText.value = ""
  currentEntry.value = null
  recorded.value = null
  field.value?.nativeElement()?.focus()
}

function swap() {
  const swapped = swappedChoices(
    sourceChoice.value,
    target.value,
    session.effectiveSource.value ?? session.detected.value?.language ?? null
  )
  sourceChoice.value = swapped.source
  target.value = swapped.target
}

async function copyTranslation() {
  if (session.result.value === "") return
  try {
    await copyText(session.result.value, { from: "translation" })
    toast.success(t("translate.window.copied"))
  } catch {
    toast.error(t("translate.window.copy_failed"))
  }
}

function close() {
  voice.stop()
  dictation.stop()
  translatorWindow.close()
}

// The history, beside the clear button in the source panel.
const history = useTranslationItems(historyOpen)
const deleting = useDeleteTranslations()

async function restore(entry: TranslationBrief) {
  try {
    const text = await wholeTranslation(entry.id)
    sourceText.value = text
    sourceChoice.value = restoredSourceChoice(entry.source_language, [
      AUTO_SOURCE,
      ...TRANSLATION_LANGUAGES,
    ])
    currentEntry.value = entry.id
    recorded.value = { text, sourceLanguage: entry.source_language }
    historyOpen.value = false
    field.value?.nativeElement()?.focus()
  } catch (cause) {
    toast.error(messageOf(cause, t("translate.window.history_read_failed")))
  }
}

async function remove(entry: TranslationBrief) {
  try {
    await deleting.mutateAsync([entry.id])
    if (currentEntry.value === entry.id) {
      currentEntry.value = null
      recorded.value = null
    }
  } catch (cause) {
    toast.error(messageOf(cause, t("translate.window.history_delete_failed")))
  }
}

async function clearHistory() {
  const sure = await confirm({
    title: t("translate.window.clear_title"),
    message: t("translate.window.clear_message"),
    confirmLabel: t("translate.window.clear_history"),
    danger: true,
  })
  if (!sure) return
  try {
    await deleting.mutateAsync(null)
    currentEntry.value = null
    recorded.value = null
    historyOpen.value = false
  } catch (cause) {
    toast.error(messageOf(cause, t("translate.window.history_delete_failed")))
  }
}
</script>

<template>
  <WindowDialog
    :model-value="translatorWindow.open.value"
    size="wide-form"
    sizing="stable"
    :title="t('translate.window.title')"
    data-testid="translator-window"
    @update:model-value="(value) => { if (!value) close() }"
  >
    <div class="translator">
      <div class="translator__panels">
        <section
          class="translator__panel translator__panel--original"
          :aria-label="t('translate.window.original')"
        >
          <TranslationLanguageSelect
            v-model="sourceChoice"
            kind="source"
            :detected="session.detected.value?.language ?? null"
            testid="translator-source-language"
          />
          <AppInput
            ref="field"
            :model-value="sourceText"
            type="textarea"
            compact
            :dir="sourceLanguage !== undefined && isRtlLanguage(sourceLanguage) ? 'rtl' : 'auto'"
            :placeholder="t('translate.window.source_placeholder')"
            :aria-label="t('translate.window.original')"
            data-testid="translator-source"
            @update:model-value="onSourceText"
          />
          <div class="translator__tools">
            <ReadAloudButton
              :text="sourceText"
              :language="sourceLanguage"
              :listen-label="t('translate.window.listen_original')"
              :disable="sourceText.trim() === ''"
              testid="translator-listen-original"
            />
            <DictateButton
              :dictation="dictation"
              testid="translator-dictate"
              @start="startSpeech"
            />
            <AppIconButton
              :icon="appIcons.delete"
              :tooltip="t('translate.window.clear_text')"
              :aria-label="t('translate.window.clear_text')"
              :disable="sourceText === ''"
              data-testid="translator-clear"
              @click="clearText"
            />
            <span class="translator__history">
              <AppIconButton
                :icon="appIcons.history"
                :tooltip="t('translate.window.history')"
                :aria-label="t('translate.window.history')"
                :aria-expanded="historyOpen"
                :live="historyOpen"
                data-testid="translator-history-button"
                @click="historyOpen = !historyOpen"
              />
              <AppPopup
                v-model="historyOpen"
                anchor="bottom left"
                self="top left"
                fit
                no-parent-event
              >
                <div class="translator-history">
                  <div class="translator-history__head">
                    <span>{{ t('translate.window.history') }}</span>
                    <AppButton
                      v-if="history.items.value.length > 0"
                      variant="danger-quiet"
                      size="sm"
                      :icon="appIcons.deleteSweep"
                      :label="t('translate.window.clear_history')"
                      :disable="deleting.isPending.value"
                      data-testid="translator-history-clear"
                      @click="clearHistory"
                    />
                  </div>
                  <AppSpinner v-if="history.isLoading.value" />
                  <AppEmptyState
                    v-else-if="history.items.value.length === 0"
                    :icon="appIcons.history"
                    :text="t('translate.window.history_empty')"
                    data-testid="translator-history-empty"
                  />
                  <ul
                    v-else
                    class="translator-history__list"
                  >
                    <li
                      v-for="entry in history.items.value"
                      :key="entry.id"
                      class="translator-history__item"
                    >
                      <button
                        type="button"
                        class="translator-history__restore"
                        data-testid="translator-history-item"
                        @click="restore(entry)"
                      >
                        <span class="translator-history__preview">{{ historyPreview(entry.preview) }}</span>
                      </button>
                      <AppIconButton
                        :icon="appIcons.delete"
                        :tooltip="t('translate.window.delete_entry')"
                        variant="danger-quiet"
                        :disable="deleting.isPending.value"
                        data-testid="translator-history-delete"
                        @click="remove(entry)"
                      />
                    </li>
                  </ul>
                </div>
              </AppPopup>
            </span>
          </div>
        </section>

        <!-- The swap press and, under its centre, the one dividing line:
             the fields carry no line of their own, so this is the only
             rule between the texts. -->
        <div class="translator__middle">
          <AppIconButton
            :icon="appIcons.swapSides"
            :tooltip="t('translate.window.swap')"
            :aria-label="t('translate.window.swap')"
            class="translator__swap"
            data-testid="translator-swap"
            @click="swap"
          />
          <div
            class="translator__rule"
            aria-hidden="true"
          />
        </div>

        <section
          class="translator__panel translator__panel--translation"
          :aria-label="t('translate.window.translation')"
        >
          <TranslationLanguageSelect
            v-model="target"
            kind="target"
            testid="translator-target-language"
          />
          <AppInput
            :model-value="session.result.value"
            type="textarea"
            compact
            readonly
            :dir="isRtlLanguage(target) ? 'rtl' : 'auto'"
            :placeholder="t('translate.window.translation_placeholder')"
            :aria-label="t('translate.window.translation')"
            data-testid="translator-result"
          />
          <div class="translator__tools">
            <ReadAloudButton
              :text="session.result.value"
              :language="target"
              :listen-label="t('translate.window.listen_translation')"
              :disable="session.result.value.trim() === ''"
              testid="translator-listen-translation"
            />
            <AppCopyButton
              :tooltip="t('translate.window.copy_translation')"
              :disable="session.result.value.trim() === ''"
              data-testid="translator-copy"
              @click="copyTranslation"
            />
          </div>
        </section>
      </div>
    </div>

    <template #actions>
      <div class="translator__actions">
        <!-- What needs the person stands in this row, beside Close: the
             panels above never resize when a banner appears. -->
        <TranslationStatus
          :status="session.status.value"
          :detector-unsupported="session.detectorUnsupported.value"
          :detected-language="session.detected.value?.language ?? null"
          :failure="session.failure?.value ?? null"
          :source-language="session.effectiveSource.value"
          :target-language="target"
          @download="session.run()"
        />
        <AppButton
          variant="quiet"
          :label="t('catalog.common.close')"
          data-testid="translator-close"
          @click="close"
        />
      </div>
    </template>
  </WindowDialog>
</template>

<style scoped>
.translator {
  display: flex;
  flex-direction: column;
  gap: var(--dp-space-3);
  height: 100%;
  min-height: 0;
  overflow: auto;
  /* The foot of the panels sits close over the footer's line: the commands
     under the texts are the last thing in each panel. */
  padding: var(--dp-space-4) var(--dp-space-4) var(--dp-space-2);
}
.translator__panels {
  display: flex;
  flex: 1;
  align-items: stretch;
  flex-wrap: wrap;
  gap: var(--dp-space-3);
  /* Below this the panels keep their height and the window scrolls,
     rather than the text, commands and status climbing over each other. */
  min-height: calc(var(--dp-row-height) * 6);
}
.translator__panel {
  display: flex;
  flex: 1 1 var(--dp-width-note);
  flex-direction: column;
  gap: var(--dp-space-2);
  min-width: 0;
  min-height: calc(var(--dp-row-height) * 5);
  overflow: hidden;
  padding: var(--dp-space-3) var(--dp-space-3) var(--dp-space-2);
  border-radius: var(--dp-radius-control);
}
.translator__panel--original {
  background: var(--dp-field-surface);
}
.translator__panel--translation {
  background: var(--dp-surface-raised);
}
.translator__middle {
  /* The swap press on the choices' line, and under its centre the dividing
     line for the rest of the panels' height. */
  display: flex;
  flex-direction: column;
  align-items: center;
  flex: none;
  align-self: stretch;
  margin-top: var(--dp-space-3);
}
.translator__swap {
  /* Between the two language choices, on their line: the press exchanges
     what the choices name. */
  flex: none;
}
.translator__rule {
  flex: 1;
  width: 1px;
  margin-top: var(--dp-space-2);
  background: var(--dp-border-strong);
}
.translator__tools {
  display: flex;
  align-items: center;
  gap: var(--dp-space-half);
}
.translator__actions {
  display: flex;
  flex: 1;
  align-items: center;
  /* Close is the row's own command, at its usual right-hand end: with no
     status showing, the row is its alone. */
  justify-content: flex-end;
  gap: var(--dp-space-2);
  min-width: 0;
}
.translator__history {
  display: inline-flex;
}
/* The text takes what room the panel has left and scrolls inside it: the
   commands under it stay pinned at the panel's foot whatever the text.
   Textarea fields only — the same rules on every field stretched the
   language choice to half the panel, pushing the text start to the middle. */
.translator__panel :deep(.q-textarea.q-field) {
  flex: 1;
  min-height: calc(var(--dp-row-height) * 3);
}
.translator__panel :deep(.q-textarea .q-field__inner) {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
}
.translator__panel :deep(.q-textarea .q-field__control) {
  flex: 1;
  min-height: 0;
}
.translator__panel :deep(textarea) {
  height: 100%;
  min-height: calc(var(--dp-row-height) * 3);
  overflow: auto;
  resize: none;
  padding-inline-end: calc(var(--dp-space-2) + var(--dp-scrollbar-size));
}
.translator-history {
  display: flex;
  flex-direction: column;
  gap: var(--dp-space-2);
  width: var(--dp-width-popover);
  max-height: calc(var(--dp-row-height) * 12);
  padding: var(--dp-space-2);
  overflow: auto;
}
.translator-history__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--dp-space-2);
}
.translator-history__list {
  list-style: none;
  margin: 0;
  padding: 0;
}
.translator-history__item {
  display: flex;
  align-items: flex-start;
  gap: var(--dp-space-1);
  border-top: 1px solid var(--dp-border-faint);
}
.translator-history__restore {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: var(--dp-space-half);
  min-width: 0;
  padding: var(--dp-space-2) var(--dp-space-1);
  border: 0;
  background: transparent;
  color: inherit;
  font: inherit;
  text-align: start;
  cursor: pointer;
}
.translator-history__preview {
  overflow-wrap: anywhere;
}
</style>
