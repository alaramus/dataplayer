import { normalizeLanguage } from "./languages"

/**
 * What the history list shows, and when a translation joins it (D556).
 *
 * Plain functions: the window that draws them is tested through these.
 */

/** How much of a source text a history row shows, in words and in characters. */
export const PREVIEW_WORDS = 5
export const PREVIEW_CHARS = 80

/**
 * The start of a source text, as a history row shows it: about the first
 * five words, and never more than the character ceiling — a five-word
 * preview of one huge word is that word cut, not the word whole.
 */
export function historyPreview(text: string): string {
  const words = text.trim().split(/\s+/).filter((word) => word !== "")
  const joined = words.slice(0, PREVIEW_WORDS).join(" ")
  const preview = joined.length > PREVIEW_CHARS ? joined.slice(0, PREVIEW_CHARS) : joined
  const truncated = words.length > PREVIEW_WORDS || joined.length > PREVIEW_CHARS
  return preview !== "" && truncated ? `${preview}…` : preview
}

/** What was last kept, so the same text is not kept again unchanged. */
export interface RecordedText {
  text: string
  sourceLanguage: string
}

/**
 * Whether `text` translated from `sourceLanguage` is already the entry
 * being edited, unchanged: recording it again would only move the same
 * entry's date, and a pause in typing is not a new entry anyway.
 */
export function alreadyRecorded(
  recorded: RecordedText | null,
  text: string,
  sourceLanguage: string
): boolean {
  return (
    recorded !== null &&
    recorded.text === text &&
    normalizeLanguage(recorded.sourceLanguage) === normalizeLanguage(sourceLanguage)
  )
}

/**
 * The source choice a restored entry brings back: its own language where
 * the window offers it, automatic where the entry was kept from a language
 * the list does not hold — restoring still retranslates, from a fresh
 * detection.
 */
export function restoredSourceChoice(
  sourceLanguage: string,
  offered: readonly string[]
): string {
  const code = normalizeLanguage(sourceLanguage)
  return offered.includes(code) ? code : "auto"
}
