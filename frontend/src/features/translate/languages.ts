import { currentLanguage, LANGUAGES, languageName } from "@/shared/i18n"

/**
 * The languages translation offers, and what a choice means (D556).
 *
 * The list starts as the interface's own languages (D224) but is this
 * feature's list, not `LANGUAGES` itself: a language Chrome translates to
 * or from joins here without becoming an interface language. A concrete
 * language anywhere below is a BCP 47 tag, because the browser's detector
 * and the browser's own language answer in tags this list may not hold.
 */
export const TRANSLATION_LANGUAGES: readonly string[] = [...LANGUAGES]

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

/** A tag as Chrome names languages: "zh-TW" is Chinese here, "iw" Hebrew. */
export function normalizeLanguage(tag: string): string {
  // A browser answer in a shape this build does not expect reads as no
  // language rather than throwing its way into a failed translation.
  if (typeof tag !== "string") return ""
  const cleaned = tag.trim().toLowerCase().replaceAll("_", "-")
  if (cleaned === "") return ""
  if (cleaned.startsWith("zh-")) return "zh"
  const [primary = ""] = cleaned.split("-")
  return ALIASES[primary] ?? primary
}

/** The language of a tag, region dropped: "ru-RU" and "ru" are one language. */
export function primaryLanguage(tag: string): string {
  return normalizeLanguage(tag).split("-")[0] ?? ""
}

/** Whether two tags name the same language, region aside. */
export function sameLanguage(a: string, b: string): boolean {
  return primaryLanguage(a) !== "" && primaryLanguage(a) === primaryLanguage(b)
}

export function isTranslationLanguage(tag: string): boolean {
  return TRANSLATION_LANGUAGES.includes(normalizeLanguage(tag))
}

/** A language by its own name where the interface has one, else by `Intl`. */
export function translationLanguageName(tag: string): string {
  const code = normalizeLanguage(tag)
  if (code !== "" && (LANGUAGES as readonly string[]).includes(code)) {
    return languageName(code as (typeof LANGUAGES)[number])
  }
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
