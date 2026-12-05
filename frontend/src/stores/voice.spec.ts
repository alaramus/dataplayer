import { createPinia, setActivePinia } from "pinia"
import { beforeEach, describe, expect, it } from "vitest"

import { useVoiceStore, VOICE_KEY, VOICES_KEY } from "./voice"

beforeEach(() => {
  setActivePinia(createPinia())
  localStorage.removeItem(VOICES_KEY)
  localStorage.removeItem(VOICE_KEY)
})

describe("the reading voice of each language", () => {
  it("starts with none chosen and keeps a choice per language", () => {
    const voice = useVoiceStore()
    expect(voice.voiceFor("ru")).toBe("")

    voice.setVoice("ru", "svetlana")
    voice.setVoice("de", "katja")
    expect(voice.voiceFor("ru")).toBe("svetlana")
    expect(voice.voiceFor("de")).toBe("katja")
    expect(JSON.parse(localStorage.getItem(VOICES_KEY) ?? "{}")).toEqual({ ru: "svetlana", de: "katja" })
  })

  it("reads back what was chosen before", () => {
    localStorage.setItem(VOICES_KEY, JSON.stringify({ ru: "svetlana", broken: 1 }))
    expect(useVoiceStore().voiceFor("ru")).toBe("svetlana")
    expect(useVoiceStore().choices).toEqual({ ru: "svetlana" })
  })

  it("survives a damaged entry", () => {
    localStorage.setItem(VOICES_KEY, "not json")
    expect(useVoiceStore().voiceFor("ru")).toBe("")
  })

  it("lets the one earlier voice stand in until a language is given its own", () => {
    localStorage.setItem(VOICE_KEY, "Google русский")
    const voice = useVoiceStore()
    expect(voice.voiceFor("ru")).toBe("Google русский")

    voice.setVoice("ru", "")
    expect(voice.voiceFor("ru")).toBe("")
  })
})
