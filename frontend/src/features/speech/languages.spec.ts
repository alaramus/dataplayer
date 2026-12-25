import { describe, expect, it } from "vitest"

import { detectLanguage, voiceLanguage } from "./languages"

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
    expect(await detectLanguage("Die Stimme für jede Sprache wird in den Einstellungen gewählt.")).toBe("de")
    expect(await detectLanguage("La voix de chaque langue se choisit dans les préférences du navigateur.")).toBe("fr")
    expect(await detectLanguage("La voz de cada idioma se elige en las preferencias del navegador.")).toBe("es")
    expect(await detectLanguage("The voice for each language is chosen in the preferences.")).toBe("en")
  })

  it("reads other alphabets", async () => {
    expect(await detectLanguage("Голос для каждого языка выбирается в настройках.")).toBe("ru")
    expect(await detectLanguage("每种语言的语音可在偏好设置中选择，每段文本都用其自身语言朗读。")).toBe("zh")
    expect(await detectLanguage("يُختار صوت كل لغة من التفضيلات في هذا المتصفح.")).toBe("ar")
  })

  it("is not guessed from too little text", async () => {
    expect(await detectLanguage("OK")).toBeNull()
  })
})
