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
  it("offers every language Chrome translates, the interface's first", () => {
    expect(TRANSLATION_LANGUAGES).toEqual([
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
    ])
    expect(isTranslationLanguage("ru-RU")).toBe(true)
    expect(isTranslationLanguage("ja")).toBe(true)
    expect(isTranslationLanguage("zh-Hant")).toBe(true)
    expect(isTranslationLanguage("fil")).toBe(false)
  })

  it("normalizes the tags browsers answer in", () => {
    expect(normalizeLanguage("en-US")).toBe("en")
    expect(normalizeLanguage("zh-TW")).toBe("zh")
    expect(normalizeLanguage("zh-Hant")).toBe("zh-Hant")
    expect(normalizeLanguage("zh-Hant-TW")).toBe("zh-Hant")
    expect(normalizeLanguage("cmn")).toBe("zh")
    expect(normalizeLanguage("iw-IL")).toBe("he")
    expect(normalizeLanguage("nb-NO")).toBe("no")
    expect(normalizeLanguage("")).toBe("")
    expect(primaryLanguage("de-DE")).toBe("de")
    expect(primaryLanguage("zh-Hant")).toBe("zh")
  })

  it("tells the same language apart after normalization", () => {
    expect(sameLanguage("en", "en-GB")).toBe(true)
    expect(sameLanguage("en", "ru")).toBe(false)
    // Chrome translates between the two Chineses, so they are not one.
    expect(sameLanguage("zh", "zh-Hant")).toBe(false)
    expect(sameLanguage("zh-Hant", "zh-Hant-TW")).toBe(true)
    expect(sameLanguage("", "")).toBe(false)
  })

  it("names every language in the interface's language", () => {
    expect(translationLanguageName("en")).toBe("English")
    expect(translationLanguageName("ar")).toBe("Arabic")
    expect(translationLanguageName("ru")).toBe("Russian")
    expect(translationLanguageName("ja")).toBe("Japanese")
    expect(translationLanguageName("zh-Hant")).toBe("Traditional Chinese")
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
    expect(resolveTarget(BROWSER_TARGET, "ru", "fil-PH")).toBe("fil")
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
    // A detected language the list does not offer still becomes the target.
    expect(swappedChoices(AUTO_SOURCE, "en", "fil")).toEqual({ source: "en", target: "fil" })
  })
})
