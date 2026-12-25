/**
 * What is selected, wherever the text stands (D556).
 *
 * Three places hold a selection in this application: a CodeMirror editor,
 * which is asked through its own API (`CodeEditor.selectedText`); a plain
 * field, whose selection is its start and end; and rendered text, whose
 * selection is the document's. Each helper reads one of them, so a caller
 * says which surface it stands on rather than the button guessing.
 */

/** The selected slice of a plain field, "" where it holds none. */
export function fieldSelection(field: HTMLInputElement | HTMLTextAreaElement | null): string {
  if (field === null) return ""
  const { selectionStart: from, selectionEnd: to } = field
  if (from === null || to === null || from === to) return ""
  return field.value.slice(from, to)
}

/** The document's selection, "" where there is none. */
export function documentSelection(root?: HTMLElement | null): string {
  const selection = window.getSelection()
  if (selection === null || selection.isCollapsed || selection.rangeCount === 0) return ""
  if (root !== undefined && root !== null) {
    const range = selection.getRangeAt(0)
    if (!root.contains(range.commonAncestorContainer)) return ""
  }
  return selection.toString()
}

/**
 * Whether windows may take the keyboard away for a selection to be read
 * back — the snapshot a translate button keeps while its window opens is
 * taken before the press moves focus, in `TranslateButton.vue`.
 */
export function nonEmpty(text: string): boolean {
  return text.trim() !== ""
}
