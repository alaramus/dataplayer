import { currentLanguage } from "@/shared/i18n"

/**
 * The languages translation offers, and what a choice means (D556).
 *
 * Every language Chrome's on-device Translator supports: the interface's
 * own eight (D224) first, in their order, then the rest of Chrome's in
 * alphabetical order. This is the feature's list, not `LANGUAGES`
 * itself: a language here need not become an interface language, and
 * its name comes from `Intl` below. Chrome publishes no way to list
 * its pairs (every pair reads `downloadable` until one is created),
 * so the list is curated here and mirrored in the backend's matching
 * `Literal` preferences; a code added in one place only is offered
 * and then refused. A concrete language anywhere below is a BCP 47
 * tag, because the browser's detector and the browser's own language
 * answer in tags this list may not hold.
 */
export const TRANSLATION_LANGUAGES: readonly string[] = [
  "en",
  "ru",
  "de",
  "fr",
  "zh",
  "hi",
  "es",
  "ar",
  "bg",
  "bn",
  "cs",
  "da",
  "el",
  "fi",
  "he",
  "hr",
  "hu",
  "id",
  "it",
  "ja",
  "kn",
  "ko",
  "lt",
  "mr",
  "nl",
  "no",
  "pl",
  "pt",
  "ro",
  "sk",
  "sl",
  "sv",
  "ta",
  "te",
  "th",
  "tr",
  "uk",
  "vi",
  "zh-Hant",
]

/** The source choice that asks the browser to tell the language itself. */
export const AUTO_SOURCE = "auto"
/** The target choice that means the interface's language. */
export const INTERFACE_TARGET = "interface"
/** The target choice that means this browser's language. */
export const BROWSER_TARGET = "browser"

/**
 * A confidence under this is not a language, whatever it ranked first: the
 * detector's own guidance is that short or mixed text comes back with a
 * guess, and translating from a guess is worse than asking (D556).
 */
export const DETECTION_CONFIDENCE_FLOOR = 0.5

const ALIASES: Record<string, string> = {
  cmn: "zh",
  iw: "he",
  in: "id",
  tl: "fil",
  nb: "no",
  nn: "no",
}

/**
 * A tag as Chrome names languages: "zh-TW" is Chinese here, "iw" Hebrew.
 * Traditional Chinese is its own pair ("zh-Hant"), so its script is the
 * one part of a tag normalization keeps; every other region or script
 * is dropped, and a detector answering "zh-Hant-TW" settles on it too.
 */
export function normalizeLanguage(tag: string): string {
  // A browser answer in a shape this build does not expect reads as no
  // language rather than throwing its way into a failed translation.
  if (typeof tag !== "string") return ""
  const cleaned = tag.trim().toLowerCase().replaceAll("_", "-")
  if (cleaned === "") return ""
  if (cleaned === "zh-hant" || cleaned.startsWith("zh-hant-")) return "zh-Hant"
  if (cleaned.startsWith("zh-")) return "zh"
  const [primary = ""] = cleaned.split("-")
  return ALIASES[primary] ?? primary
}

/** The language of a tag, region dropped: "ru-RU" and "ru" are one language. */
export function primaryLanguage(tag: string): string {
  return normalizeLanguage(tag).split("-")[0] ?? ""
}

/**
 * Whether two tags name the same language, region aside. Compared after
 * normalization, so "zh" and "zh-Hant" stay different languages — Chrome
 * translates between them — while "en" and "en-GB" are one.
 */
export function sameLanguage(a: string, b: string): boolean {
  const first = normalizeLanguage(a)
  return first !== "" && first === normalizeLanguage(b)
}

export function isTranslationLanguage(tag: string): boolean {
  return TRANSLATION_LANGUAGES.includes(normalizeLanguage(tag))
}

/**
 * A language named in the interface's language, every language alike (D556):
 * the translator is read in that language already, unlike the interface
 * picker, whose names are their own so a language can be found from one
 * the reader may not know. The browser's `Intl` data names languages
 * Chrome pairs that no locale file here translates.
 */
export function translationLanguageName(tag: string): string {
  const code = normalizeLanguage(tag)
  try {
    return new Intl.DisplayNames([currentLanguage()], { type: "language" }).of(code) ?? code
  } catch {
    return code
  }
}

const RTL_LANGUAGES = new Set(["ar", "he", "fa", "ur", "ps", "sd", "ug", "yi", "ckb"])

/** Whether text in this language reads right to left. */
export function isRtlLanguage(tag: string): boolean {
  return RTL_LANGUAGES.has(primaryLanguage(tag))
}

/**
 * What a target choice means as a concrete language: the interface's, the
 * browser's, or the choice itself. The browser's may be a language this
 * list does not offer — the choice named the browser, not the list.
 */
export function resolveTarget(
  choice: string,
  interfaceLanguage: string,
  browserTag: string
): string {
  if (choice === INTERFACE_TARGET) return normalizeLanguage(interfaceLanguage)
  if (choice === BROWSER_TARGET) return normalizeLanguage(browserTag) || "en"
  return normalizeLanguage(choice)
}

/** The concrete source a choice and a detection settle on, if either did. */
export function effectiveSourceOf(choice: string, detected: string | null): string | null {
  if (choice !== AUTO_SOURCE) return normalizeLanguage(choice)
  return detected === null ? null : normalizeLanguage(detected)
}

/**
 * The two choices exchanged. When the source was automatic, what was
 * detected becomes the new target, so swapping still swaps the languages
 * that were actually in play; a detected language this list does not offer
 * as a source goes back to automatic rather than to a choice nobody can see.
 */
export function swappedChoices(
  source: string,
  target: string,
  detected: string | null
): { source: string; target: string } {
  const from = effectiveSourceOf(source, detected)
  const nextSource = isTranslationLanguage(target) ? normalizeLanguage(target) : AUTO_SOURCE
  return {
    source: nextSource,
    target: from !== null && from !== "" ? from : target,
  }
}
