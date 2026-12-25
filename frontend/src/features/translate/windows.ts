import { ref } from "vue"

/**
 * The translator windows' shared state (D556), drawn once at the root like
 * the quick chat: a press anywhere opens the same two windows.
 */

/** Whether the general translator window is open. */
const translatorOpen = ref(false)

/** Whether the compact selection window is open. */
const selectionOpen = ref(false)

/** The selection being translated, where its window is open for one. */
const selectionText = ref<string | null>(null)
/** Counts selections offered, so the same text pressed twice reopens. */
const selectionOffered = ref(0)

export function useTranslatorWindow() {
  return {
    open: translatorOpen,
    toggle() {
      translatorOpen.value = !translatorOpen.value
    },
    close() {
      translatorOpen.value = false
    },
  }
}

export function useSelectionTranslation() {
  function offer(text: string) {
    selectionText.value = text
    selectionOffered.value += 1
    selectionOpen.value = true
  }

  function close() {
    selectionOpen.value = false
  }

  return { open: selectionOpen, text: selectionText, offered: selectionOffered, offer, close }
}
