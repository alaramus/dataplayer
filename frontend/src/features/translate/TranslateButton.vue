<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue"

import { t } from "@/shared/i18n"
import { AppIconButton, appIcons } from "@/shared/ui"

import { nonEmpty } from "./selection"
import { useSelectionTranslation } from "./windows"

/**
 * The translate button beside a text's listen and dictate buttons (D556).
 *
 * It is enabled only while the surface behind it holds a selection, and it
 * asks that surface for the text at the press — through the caller's
 * `getSelection`, which is CodeMirror's own API in an editor, the field's
 * selection in a field, the document's in rendered text. The last selection
 * it saw is kept beside the fresh answer, because the press itself moves
 * the keyboard: a DOM selection read only after the click may already be
 * gone, while the one taken on the way down is still the person's.
 */
const props = withDefaults(
  defineProps<{
    /** The surface's current selection, read at the press. */
    getSelection?: () => string
    /** A selection the caller already tracks reactively, where it has one. */
    selection?: string
    disable?: boolean
    testid?: string
  }>(),
  { getSelection: undefined, selection: undefined, disable: false, testid: "translate-selection" }
)

const tracked = ref("")

const shown = computed(() => props.selection ?? tracked.value)
const enabled = computed(() => nonEmpty(shown.value) && !props.disable)

function refresh() {
  if (props.selection !== undefined) {
    tracked.value = props.selection
    return
  }
  const fresh = props.getSelection?.() ?? ""
  if (nonEmpty(fresh)) tracked.value = fresh
  else if (fresh !== tracked.value && document.activeElement?.tagName !== "BUTTON") {
    // A cleared selection clears the button too — except the press landing
    // on this button, whose blur is not the person clearing anything.
    tracked.value = fresh
  }
}

watch(
  () => props.selection,
  (value) => {
    if (value !== undefined) tracked.value = value
  },
  { immediate: true }
)

/**
 * A selection made with the pointer is not always readable when
 * `selectionchange` fires: an editor syncs its own state from the DOM in
 * its own listener, and ours may run before it — and no second event
 * follows. Asking again on the next frame, after the drag ended, reads
 * the selection the editor settled on.
 */
function refreshSoon() {
  requestAnimationFrame(refresh)
}

onMounted(() => {
  refresh()
  document.addEventListener("selectionchange", refresh)
  document.addEventListener("pointerup", refreshSoon)
  document.addEventListener("keyup", refreshSoon)
})

onBeforeUnmount(() => {
  document.removeEventListener("selectionchange", refresh)
  document.removeEventListener("pointerup", refreshSoon)
  document.removeEventListener("keyup", refreshSoon)
})

const selectionWindow = useSelectionTranslation()

function press() {
  if (!enabled.value) return
  // Snapshot first, from the surface if it still has it, else the last one
  // seen: either way the window opens on the text that was selected when
  // the button was pressed, and the document behind it is never touched.
  const fresh = props.getSelection?.() ?? ""
  const text = nonEmpty(fresh) ? fresh : shown.value
  if (nonEmpty(text)) selectionWindow.offer(text)
}
</script>

<template>
  <span @pointerdown="refresh">
    <AppIconButton
      :icon="appIcons.translate"
      :tooltip="t('translate.selection.button')"
      :aria-label="t('translate.selection.button')"
      :disable="!enabled"
      :data-testid="testid"
      @click="press"
    />
  </span>
</template>
