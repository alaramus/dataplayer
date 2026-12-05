import { afterEach, describe, expect, it, vi } from "vitest"
import { nextTick } from "vue"

import { pickVoice, speechSupported, useVoices, voiceLabel, voiceLanguages } from "./voices"

const IRINA = { name: "Irina", lang: "ru-RU", voiceURI: "irina" }

afterEach(() => {
  vi.unstubAllGlobals()
})

describe("the browser voices", () => {
  it("names a voice by who it is and which language it reads", () => {
    expect(voiceLabel(IRINA)).toBe("Irina · ru-RU")
    expect(voiceLabel({ name: "Default", lang: "" })).toBe("Default")
  })

  it("is absent where there is no synthesis", () => {
    vi.stubGlobal("speechSynthesis", undefined as never)
    expect(speechSupported()).toBe(false)
    expect(useVoices().voices.value).toEqual([])
  })

  it("reads the list once it arrives", async () => {
    // Chrome's first read is usually empty; the list lands later.
    let list: unknown[] = []
    const heard: Array<() => void> = []
    vi.stubGlobal("speechSynthesis", {
      getVoices: () => list,
      addEventListener: (_: string, refresh: () => void) => heard.push(refresh),
      removeEventListener: vi.fn(),
    })
    const { voices } = useVoices()
    expect(voices.value).toEqual([])
    list = [IRINA]
    heard[0]?.()
    await nextTick()
    expect(voices.value).toEqual([IRINA])
  })

  it("knows which languages it can read, whatever the region", () => {
    expect(voiceLanguages([{ lang: "en-US" }, { lang: "en-GB" }, { lang: "tl-PH" }, { lang: "" }])).toEqual([
      "en",
      "fil",
    ])
  })
})

describe("the voice of a language", () => {
  const ARIA = { voiceURI: "aria", lang: "en-US", default: false }
  const RYAN = { voiceURI: "ryan", lang: "en-GB", default: true }
  const SVETLANA = { voiceURI: "svetlana", lang: "ru-RU", default: false }
  const voices = [SVETLANA, ARIA, RYAN]

  it("is the one chosen for it", () => {
    expect(pickVoice(voices, "en", "aria")).toBe(ARIA)
  })

  it("is the browser's default, or the first, when nothing is chosen", () => {
    expect(pickVoice(voices, "en", "")).toBe(RYAN)
    expect(pickVoice(voices, "ru", "")).toBe(SVETLANA)
  })

  it("never reads a language in a voice of another one", () => {
    expect(pickVoice(voices, "ru", "aria")).toBe(SVETLANA)
    expect(pickVoice(voices, "de", "")).toBeUndefined()
  })
})
