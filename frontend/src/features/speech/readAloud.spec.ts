import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { createPinia, setActivePinia } from "pinia"

import { useVoiceStore } from "@/stores/voice"

import { useReadAloud } from "./readAloud"

class FakeUtterance {
  onend: (() => void) | null = null
  onerror: (() => void) | null = null
  voice: unknown = null
  lang = ""
  constructor(public text: string) {}
}

const spoken: FakeUtterance[] = []
const IRINA = { name: "Irina", lang: "ru-RU", voiceURI: "irina", default: false }
const SVETLANA = { name: "Svetlana", lang: "ru-RU", voiceURI: "svetlana", default: false }
const ARIA = { name: "Aria", lang: "en-US", voiceURI: "aria", default: true }
const KATJA = { name: "Katja", lang: "de-DE", voiceURI: "katja", default: false }

const RUSSIAN = "Голос для каждого языка выбирается в настройках."
const GERMAN = "Die Stimme für jede Sprache wird in den Einstellungen gewählt."

beforeEach(() => {
  spoken.length = 0
  setActivePinia(createPinia())
  vi.stubGlobal("SpeechSynthesisUtterance", FakeUtterance)
  vi.stubGlobal("speechSynthesis", {
    speak: (utterance: FakeUtterance) => spoken.push(utterance),
    cancel: vi.fn(),
    getVoices: () => [ARIA, IRINA, SVETLANA, KATJA],
  })
})

afterEach(() => {
  useReadAloud().stop()
  vi.unstubAllGlobals()
})

describe("reading aloud", () => {
  it("is one voice for every reader: another takes over, the same one stops", async () => {
    const quick = useReadAloud()
    const agent = useReadAloud()

    await quick.listen("quick", "First answer", { language: "en" })
    expect(agent.speaking.value).toBe("quick")
    await agent.listen("agent", "Second answer", { language: "en" })
    expect(quick.speaking.value).toBe("agent")
    await agent.listen("agent", "Second answer", { language: "en" })
    expect(quick.speaking.value).toBeNull()
    expect(spoken.map((one) => one.text)).toEqual(["First answer", "Second answer"])
  })

  it("is keyed by its reader, not by its text", async () => {
    const voice = useReadAloud()
    await voice.listen("file", "Same text", { language: "en" })
    await voice.listen("document", "Same text", { language: "en" })
    expect(voice.speaking.value).toBe("document")
    expect(spoken).toHaveLength(2)
  })

  it("stops saying stop when the voice ends on its own", async () => {
    const voice = useReadAloud()
    await voice.listen("chat", "An answer", { language: "en" })
    spoken[0]?.onend?.()
    expect(voice.speaking.value).toBeNull()
  })

  it("says nothing when stopped while the language is still being found", async () => {
    const voice = useReadAloud()
    const started = voice.listen("file", RUSSIAN)
    expect(voice.speaking.value).toBe("file")
    voice.stop()
    await started
    expect(spoken).toHaveLength(0)
  })

  it("reads each text in a voice of its own language", async () => {
    await useReadAloud().listen("first", RUSSIAN)
    await useReadAloud().listen("second", GERMAN)
    expect(spoken[0]?.voice).toEqual(IRINA)
    expect(spoken[0]?.lang).toBe("ru-RU")
    expect(spoken[1]?.voice).toEqual(KATJA)
  })

  it("takes the voice chosen for the language, and not one of another machine", async () => {
    useVoiceStore().setVoice("ru", "svetlana")
    await useReadAloud().listen("first", RUSSIAN)
    expect(spoken[0]?.voice).toEqual(SVETLANA)

    useVoiceStore().setVoice("ru", "a voice of another machine")
    await useReadAloud().listen("second", RUSSIAN)
    expect(spoken[1]?.voice).toEqual(IRINA)
  })

  it("reads in a language the caller knows, rather than guessing it again", async () => {
    await useReadAloud().listen("first", "Hello world, this is plain English text", { language: "de" })
    expect(spoken[0]?.voice).toEqual(KATJA)
    expect(spoken[0]?.lang).toBe("de-DE")
  })

  it("stops and listens quietly where the browser has no synthesis", async () => {
    vi.stubGlobal("speechSynthesis", undefined as never)
    const voice = useReadAloud()
    expect(() => voice.stop()).not.toThrow()
    await voice.listen("silent", "Hello")
    expect(voice.speaking.value).toBeNull()
    expect(spoken).toHaveLength(0)
  })

  it("does not guess a voice for a text too short to identify", async () => {
    await useReadAloud().listen("chat", "OK")
    expect(spoken).toHaveLength(0)
  })

  it("does not substitute another voice for an unsupported language", async () => {
    await useReadAloud().listen("chat", "مرحبا بالعالم", { language: "ar" })
    expect(spoken).toHaveLength(0)
    expect(useReadAloud().speaking.value).toBeNull()
  })
})
