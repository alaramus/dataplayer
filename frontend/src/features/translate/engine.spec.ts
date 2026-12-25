import { afterEach, describe, expect, it, vi } from "vitest"

import {
  chunkText,
  createChromeEngine,
  halveText,
  needsUserGesture,
  notSupported,
} from "./engine"
import type { TranslatorHandle } from "./engine"

/** A translator that says how much of its quota each call would spend. */
function measuring(calls: string[], quota = 10): TranslatorHandle {
  return {
    inputQuota: quota,
    measureInputUsage: async (text: string) => text.length,
    translate: async (text: string) => {
      calls.push(text)
      return `<${text}>`
    },
  }
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe("chunking a text for the translator", () => {
  it("cuts at boundaries and joins back to the whole text", () => {
    const text = "One sentence here. Another follows!\nAnd a third one? Yes, a fourth too."
    const chunks = chunkText(text, 25)
    expect(chunks.join("")).toBe(text)
    expect(chunks.length).toBeGreaterThan(1)
    for (const chunk of chunks) expect(chunk.length).toBeLessThanOrEqual(25)
  })

  it("cuts hard where no boundary is near, inside one long word", () => {
    const text = "x".repeat(100)
    const chunks = chunkText(text, 30)
    expect(chunks.join("")).toBe(text)
    for (const chunk of chunks) expect(chunk.length).toBeLessThanOrEqual(30)
  })

  it("halves at the boundary nearest the middle", () => {
    const [left, right] = halveText("aaaa bbbb cccc dddd")
    expect(left + right).toBe("aaaa bbbb cccc dddd")
    expect(left.length).toBeGreaterThan(0)
    expect(right.length).toBeGreaterThan(0)
  })

  it("splits a measured text until every piece fits the quota", async () => {
    const calls: string[] = []
    const engine = createChromeEngine()
    const text = "0123456789 abcdefghij klmnopqrst uvwxyz"
    await engine.translate(measuring(calls), text)
    expect(calls.length).toBeGreaterThan(1)
    for (const call of calls) expect(call.length).toBeLessThanOrEqual(10)
    // The pieces are the whole text in order: halving cuts hard where a
    // piece holds no boundary near its middle, so no piece is named here.
    expect(calls.join("")).toBe(text)
  })

  it("chunks plainly where the translator states no quota", async () => {
    const calls: string[] = []
    const engine = createChromeEngine()
    const handle: TranslatorHandle = {
      translate: async (text: string) => {
        calls.push(text)
        return text
      },
    }
    await engine.translate(handle, "word ".repeat(3_000))
    expect(calls.length).toBeGreaterThan(1)
    for (const call of calls) expect(call.length).toBeLessThanOrEqual(4_000)
  })
})

describe("the Chrome engine", () => {
  it("reports nothing where the APIs are absent", async () => {
    const engine = createChromeEngine()
    expect(engine.supported).toBe(false)
    expect(engine.detectorSupported).toBe(false)
    expect(await engine.translatorAvailability("en", "ru")).toBe("unavailable")
    expect(await engine.detectorAvailability()).toBe("unavailable")
  })

  it("asks availability, creates once per pair and hears progress", async () => {
    const progress = vi.fn()
    const created = vi.fn(async () => ({
      translate: async (text: string) => `ru:${text}`,
      inputQuota: 1_000,
    }))
    vi.stubGlobal("Translator", {
      availability: async () => "downloadable",
      create: async (options: {
        monitor?: (m: { addEventListener(t: string, fn: (e: { loaded: number }) => void): void }) => void
      }) => {
        options.monitor?.({
          addEventListener: (_type: string, fn: (e: { loaded: number }) => void) => fn({ loaded: 0.5 }),
        })
        return created()
      },
    })
    const engine = createChromeEngine()
    expect(await engine.translatorAvailability("en", "ru")).toBe("downloadable")
    const first = await engine.createTranslator("en", "ru", progress)
    const second = await engine.createTranslator("en", "ru", progress)
    expect(first).toBe(second)
    expect(created).toHaveBeenCalledTimes(1)
    expect(progress).toHaveBeenCalledWith(0.5)
  })

  it("does not keep a creation that failed, so asking again can succeed", async () => {
    let attempts = 0
    vi.stubGlobal("Translator", {
      availability: async () => "downloadable",
      create: async () => {
        attempts += 1
        if (attempts === 1) {
          const error = new Error("needs a gesture")
          error.name = "NotAllowedError"
          throw error
        }
        return { translate: async (text: string) => text }
      },
    })
    const engine = createChromeEngine()
    await expect(engine.createTranslator("en", "ru", null)).rejects.toMatchObject({
      name: "NotAllowedError",
    })
    await expect(engine.createTranslator("en", "ru", null)).resolves.toBeDefined()
    expect(attempts).toBe(2)
  })

  it("maps Chrome's detectedLanguage onto the engine's language", async () => {
    vi.stubGlobal("LanguageDetector", {
      availability: async () => "available",
      create: async () => ({
        detect: async () => [{ detectedLanguage: "fr", confidence: 0.7 }],
      }),
    })
    const engine = createChromeEngine()
    expect(engine.detectorSupported).toBe(true)
    expect(await engine.detectorAvailability()).toBe("available")
    const detector = await engine.createDetector(null)
    expect(await engine.detect(detector, "Bonjour le monde")).toEqual([
      { language: "fr", confidence: 0.7 },
    ])
  })

  it("names the errors Chrome throws", () => {
    const gesture = new Error("x")
    gesture.name = "NotAllowedError"
    const unsupported = new Error("x")
    unsupported.name = "NotSupportedError"
    expect(needsUserGesture(gesture)).toBe(true)
    expect(needsUserGesture(unsupported)).toBe(false)
    expect(notSupported(unsupported)).toBe(true)
    expect(notSupported(new Error("x"))).toBe(false)
  })
})
