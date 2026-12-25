<script setup lang="ts">
import { computed, ref, watch } from "vue"

import type { TranslationEngine } from "./engine"
import { useTranslationDefaults } from "./defaults"
import { t } from "@/shared/i18n"
import { copyText } from "@/shared/clipboard"
import { AppButton, AppCopyButton, AppInput, useToast } from "@/shared/ui"
import { WindowDialog } from "@/shared/windows"
import ReadAloudButton from "@/features/speech/ReadAloudButton.vue"
import { useReadAloud } from "@/features/speech/readAloud"

import { isRtlLanguage } from "./languages"
import { useTranslationSession } from "./session"
import TranslationLanguageSelect from "./TranslationLanguageSelect.vue"
import TranslationStatus from "./TranslationStatus.vue"
import { useSelectionTranslation } from "./windows"

/**
 * A selection's translation, in a small window of two stacked panels
 * (D556): the original on one ground, its translation on the other, each
 * spoken in its own language. Nothing here is kept — not in the translator
 * history, which the general window owns, and not anywhere else: the
 * document the selection came from is never touched.
 */
const props = withDefaults(defineProps<{ engine?: TranslationEngine }>(), { engine: undefined })

const selectionWindow = useSelectionTranslation()
const toast = useToast()
const voice = useReadAloud()
const { defaults } = useTranslationDefaults()

const initial = defaults()
const sourceChoice = ref(initial.source)
const target = ref(initial.target)
const sourceText = computed(() => selectionWindow.text.value ?? "")

const session = useTranslationSession({
  text: sourceText,
  source: sourceChoice,
  target,
  ...(props.engine === undefined ? {} : { engine: props.engine }),
})

watch(
  () => [selectionWindow.open.value, selectionWindow.offered.value],
  ([open]) => {
    if (!open) return
    const next = defaults()
    sourceChoice.value = next.source
    target.value = next.target
  },
  { immediate: true }
)

watch(
  () => selectionWindow.open.value,
  (open) => {
    if (!open) voice.stop()
  }
)

const sourceLanguage = computed(
  () => session.effectiveSource.value ?? (sourceChoice.value === "auto" ? undefined : sourceChoice.value)
)

async function copyTranslation() {
  if (session.result.value === "") return
  try {
    await copyText(session.result.value, { from: "translation" })
    toast.success(t("translate.selection.copied"))
  } catch {
    toast.error(t("translate.selection.copy_failed"))
  }
}

function close() {
  voice.stop()
  selectionWindow.close()
}
</script>

<template>
  <WindowDialog
    :model-value="selectionWindow.open.value"
    size="form"
    sizing="stable"
    :title="t('translate.selection.title')"
    data-testid="selection-translation-window"
    @update:model-value="(value) => { if (!value) close() }"
  >
    <div class="selection-translation">
      <section
        class="selection-translation__panel selection-translation__panel--original"
        :aria-label="t('translate.selection.original')"
      >
        <div class="selection-translation__head">
          <TranslationLanguageSelect
            v-model="sourceChoice"
            kind="source"
            :detected="session.detected.value?.language ?? null"
            testid="selection-source-language"
          />
          <ReadAloudButton
            :text="sourceText"
            :language="sourceLanguage"
            :listen-label="t('translate.selection.listen_original')"
            :disable="sourceText.trim() === ''"
            testid="selection-listen-original"
          />
        </div>
        <AppInput
          :model-value="sourceText"
          type="textarea"
          compact
          readonly
          :dir="sourceLanguage !== undefined && isRtlLanguage(sourceLanguage) ? 'rtl' : 'auto'"
          :aria-label="t('translate.selection.original')"
          data-testid="selection-original"
        />
      </section>

      <!-- The one dividing line: over the target choice, between the two
           equal halves. The fields themselves carry no line of their own. -->
      <div
        class="selection-translation__rule"
        aria-hidden="true"
      />

      <section
        class="selection-translation__panel selection-translation__panel--translation"
        :aria-label="t('translate.selection.translation')"
      >
        <div class="selection-translation__head">
          <TranslationLanguageSelect
            v-model="target"
            kind="target"
            testid="selection-target-language"
          />
          <span class="selection-translation__tools">
            <ReadAloudButton
              :text="session.result.value"
              :language="target"
              :listen-label="t('translate.selection.listen_translation')"
              :disable="session.result.value.trim() === ''"
              testid="selection-listen-translation"
            />
            <AppCopyButton
              :tooltip="t('translate.selection.copy_translation')"
              :disable="session.result.value.trim() === ''"
              data-testid="selection-copy-translation"
              @click="copyTranslation"
            />
          </span>
        </div>
        <AppInput
          :model-value="session.result.value"
          type="textarea"
          compact
          readonly
          :dir="isRtlLanguage(target) ? 'rtl' : 'auto'"
          :aria-label="t('translate.selection.translation')"
          data-testid="selection-translation"
        />
      </section>
    </div>

    <template #actions>
      <div class="selection-translation__actions">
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
          @click="close"
        />
      </div>
    </template>
  </WindowDialog>
</template>

<style scoped>
.selection-translation {
  display: flex;
  flex-direction: column;
  gap: var(--dp-space-3);
  height: 100%;
  min-height: 0;
  overflow: auto;
  padding: var(--dp-space-4);
}
.selection-translation__panel {
  display: flex;
  flex: 1 1 0;
  flex-direction: column;
  gap: var(--dp-space-2);
  /* The two halves are equal whatever the texts: each takes half the
     room there is, and its text scrolls inside it. */
  min-height: 0;
  overflow: hidden;
  padding: var(--dp-space-3);
  border-radius: var(--dp-radius-control);
}
.selection-translation__rule {
  /* Full width, edge to edge like the footer's line: a 1px rule in the
     panels' own inset was too faint to read as the division. A 1px box
     of the border colour, not a border on a zero-height item. */
  flex: none;
  height: 1px;
  margin-inline: calc(-1 * var(--dp-space-4));
  background: var(--dp-border-strong);
}
/* The original keeps the field ground; the translation the raised one, so
   the two panels never read as one text said twice (D556). */
.selection-translation__panel--original {
  background: var(--dp-field-surface);
}
.selection-translation__panel--translation {
  background: var(--dp-surface-raised);
}
.selection-translation__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--dp-space-2);
}
.selection-translation__tools {
  display: flex;
  align-items: center;
  gap: var(--dp-space-half);
}
.selection-translation__actions {
  display: flex;
  flex: 1;
  align-items: center;
  /* Close is the row's own command, at its usual right-hand end: with no
     status showing, the row is its alone. */
  justify-content: flex-end;
  gap: var(--dp-space-2);
  min-width: 0;
}
/* The text takes what room its panel has left and scrolls inside it, so
   nothing below or beside it moves as the text grows. Textarea fields
   only — the same rules on every field stretched the language choice. */
.selection-translation__panel :deep(.q-textarea.q-field) {
  flex: 1;
  min-height: calc(var(--dp-row-height) * 3);
}
.selection-translation__panel :deep(.q-textarea .q-field__inner) {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
}
.selection-translation__panel :deep(.q-textarea .q-field__control) {
  flex: 1;
  min-height: 0;
}
.selection-translation__panel :deep(textarea) {
  height: 100%;
  min-height: calc(var(--dp-row-height) * 3);
  overflow: auto;
  resize: none;
  padding-inline-end: calc(var(--dp-space-2) + var(--dp-scrollbar-size));
}
</style>
