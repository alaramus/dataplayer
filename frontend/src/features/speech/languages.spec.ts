import { describe, expect, it } from "vitest"

import { detectLanguage, voiceLanguage } from "./languages"

const BROWSER = ["en", "de", "fr", "es", "ru", "zh", "ar", "hi"]

describe("the language of a voice", () => {
  it("is its primary subtag, spelt one way", () => {
    expect(voiceLanguage("ru-RU")).toBe("ru")
    expect(voiceLanguage("EN_us")).toBe("en")
    expect(voiceLanguage("tl-PH")).toBe("fil")
    expect(voiceLanguage("cmn-CN")).toBe("zh")
  })
})

describe("the language of a text", () => {
  it("tells languages of one alphabet apart", async () => {
    expect(await detectLanguage("Die Stimme für jede Sprache wird in den Einstellungen gewählt.", BROWSER)).toBe("de")
    expect(await detectLanguage("La voix de chaque langue se choisit dans les préférences du navigateur.", BROWSER)).toBe("fr")
    expect(await detectLanguage("La voz de cada idioma se elige en las preferencias del navegador.", BROWSER)).toBe("es")
    expect(await detectLanguage("The voice for each language is chosen in the preferences.", BROWSER)).toBe("en")
  })

  it("reads other alphabets", async () => {
    expect(await detectLanguage("Голос для каждого языка выбирается в настройках.", BROWSER)).toBe("ru")
    expect(await detectLanguage("每种语言的语音可在偏好设置中选择，每段文本都用其自身语言朗读。", BROWSER)).toBe("zh")
    expect(await detectLanguage("يُختار صوت كل لغة من التفضيلات في هذا المتصفح.", BROWSER)).toBe("ar")
  })

  it("lands only where the browser has a voice", async () => {
    // Ukrainian with only Russian and English voices is read as Russian.
    expect(await detectLanguage("Голос для кожної мови обирається в налаштуваннях.", ["en", "ru"])).toBe("ru")
    expect(await detectLanguage("Голос для каждого языка выбирается в настройках.", ["en", "de"])).toBeNull()
  })

  it("is not guessed from too little, nor without a voice at all", async () => {
    expect(await detectLanguage("OK", BROWSER)).toBeNull()
    expect(await detectLanguage("The voice for each language is chosen here.", [])).toBeNull()
  })
})
