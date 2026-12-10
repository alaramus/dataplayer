import { ref } from "vue"
import type { Ref } from "vue"

import {
  largerEditorFontSize,
  loadEditorFontSize,
  saveEditorFontSize,
  smallerEditorFontSize,
} from "./editorFontSize"

/**
 * The one editor text size, shared by every editor open at once: a file and
 * a console side by side are read by the same eyes (D48). Re-read on each
 * call, so an editor opened after the choice was saved starts from the
 * saved size rather than the one this module first loaded.
 */
let shared: Ref<number> | null = null

export function useEditorFontSize(): {
  editorFontSize: Ref<number>
  largerText: () => void
  smallerText: () => void
} {
  const editorFontSize = (shared ??= ref(loadEditorFontSize()))
  editorFontSize.value = loadEditorFontSize()

  function largerText(): void {
    editorFontSize.value = largerEditorFontSize(editorFontSize.value)
    saveEditorFontSize(editorFontSize.value)
  }

  function smallerText(): void {
    editorFontSize.value = smallerEditorFontSize(editorFontSize.value)
    saveEditorFontSize(editorFontSize.value)
  }

  return { editorFontSize, largerText, smallerText }
}
