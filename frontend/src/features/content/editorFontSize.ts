import { z } from "zod"

import { serverStorageKey } from "@/shared/servers/context"

/**
 * The file editor's text size, chosen from its head with two buttons and
 * kept for every file: eyesight is the reader's, not the document's, so one
 * choice serves all of them, as the documents page size does (D459). The
 * default is the mono role's size (`--dp-font-size-mono`); a size outside
 * the chrome's scale is the reader's own call, bounded so it stays readable
 * and the panel stays usable.
 */
export const DEFAULT_EDITOR_FONT_SIZE = 13
export const MIN_EDITOR_FONT_SIZE = 9
export const MAX_EDITOR_FONT_SIZE = 28
const STEP = 1

const KEY = "dataplayer:content:editor-font-size"
const schema = z.number()

export function clampEditorFontSize(value: number): number {
  if (!Number.isFinite(value)) return DEFAULT_EDITOR_FONT_SIZE
  return Math.min(MAX_EDITOR_FONT_SIZE, Math.max(MIN_EDITOR_FONT_SIZE, Math.round(value)))
}

export function largerEditorFontSize(size: number): number {
  return clampEditorFontSize(size + STEP)
}

export function smallerEditorFontSize(size: number): number {
  return clampEditorFontSize(size - STEP)
}

/**
 * The line a size stands on (D48): the mono line token's 20px on its 13px
 * text, kept as a ratio so larger glyphs are not clipped by the line the
 * default size was tuned for.
 */
export function editorLineHeight(size: number): number {
  return Math.round((clampEditorFontSize(size) * 20) / DEFAULT_EDITOR_FONT_SIZE)
}

export function loadEditorFontSize(): number {
  const raw = localStorage.getItem(serverStorageKey(KEY))
  if (raw === null) return DEFAULT_EDITOR_FONT_SIZE
  try {
    const result = schema.safeParse(JSON.parse(raw))
    return result.success ? clampEditorFontSize(result.data) : DEFAULT_EDITOR_FONT_SIZE
  } catch {
    return DEFAULT_EDITOR_FONT_SIZE
  }
}

export function saveEditorFontSize(size: number): void {
  localStorage.setItem(serverStorageKey(KEY), JSON.stringify(clampEditorFontSize(size)))
}
