import { describe, expect, it } from "vitest"

import {
  AUTO_SOURCE,
  BROWSER_TARGET,
  INTERFACE_TARGET,
  effectiveSourceOf,
  isRtlLanguage,
  isTranslationLanguage,
  normalizeLanguage,
  primaryLanguage,
  resolveTarget,
  sameLanguage,
  swappedChoices,
  TRANSLATION_LANGUAGES,
  translationLanguageName,
} from "./languages"

describe("translation languages", () => {
  it("starts as the interface's languages, its own list to extend", () => {
    expect(TRANSLATION_LANGUAGES).toEqual(["en", "ru", "de", "fr", "zh", "hi", "es", "ar"])
    expect(isTranslationLanguage("ru-RU")).toBe(true)
    expect(isTranslationLanguage("ja")).toBe(false)
  })

  it("normalizes the tags browsers answer in", () => {
    expect(normalizeLanguage("en-US")).toBe("en")
    expect(normalizeLanguage("zh-TW")).toBe("zh")
    expect(normalizeLanguage("cmn")).toBe("zh")
    expect(normalizeLanguage("iw-IL")).toBe("he")
    expect(normalizeLanguage("")).toBe("")
    expect(primaryLanguage("de-DE")).toBe("de")
  })

  it("tells the same language apart by its primary tag", () => {
    expect(sameLanguage("en", "en-GB")).toBe(true)
    expect(sameLanguage("en", "ru")).toBe(false)
    expect(sameLanguage("", "")).toBe(false)
  })

  it("names a language by its own name where the interface has one", () => {
    expect(translationLanguageName("en")).toBe("English")
    expect(translationLanguageName("ar")).toBe("العربية")
    expect(translationLanguageName("ja")).toBe("Japanese")
  })

  it("marks Arabic and its fellow RTL languages", () => {
    expect(isRtlLanguage("ar")).toBe(true)
    expect(isRtlLanguage("ar-EG")).toBe(true)
    expect(isRtlLanguage("he")).toBe(true)
    expect(isRtlLanguage("ru")).toBe(false)
  })

  it("resolves a target choice to a concrete language", () => {
    expect(resolveTarget(INTERFACE_TARGET, "ru", "en-US")).toBe("ru")
    expect(resolveTarget(BROWSER_TARGET, "ru", "de-DE")).toBe("de")
    // The browser's own language, even one the list does not offer.
    expect(resolveTarget(BROWSER_TARGET, "ru", "ja-JP")).toBe("ja")
    expect(resolveTarget(BROWSER_TARGET, "ru", "")).toBe("en")
    expect(resolveTarget("fr", "ru", "en")).toBe("fr")
  })

  it("settles a source choice with what was detected", () => {
    expect(effectiveSourceOf(AUTO_SOURCE, "de-DE")).toBe("de")
    expect(effectiveSourceOf(AUTO_SOURCE, null)).toBeNull()
    expect(effectiveSourceOf("ru", "de")).toBe("ru")
  })

  it("swaps the languages in play, detected included", () => {
    expect(swappedChoices("de", "en", null)).toEqual({ source: "en", target: "de" })
    expect(swappedChoices(AUTO_SOURCE, "en", "de")).toEqual({ source: "en", target: "de" })
    // A detected language the list does not offer goes back to automatic.
    expect(swappedChoices(AUTO_SOURCE, "en", "ja")).toEqual({ source: "en", target: "ja" })
  })
})
