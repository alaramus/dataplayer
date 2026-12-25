import { mount } from "@vue/test-utils"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { defineComponent, h, ref } from "vue"
import type { Ref } from "vue"

import { createOperations } from "@/shared/operations"
import type { Operations } from "@/shared/operations"

import type {
  Availability,
  DetectedLanguage,
  TranslatorHandle,
  TranslationEngine,
} from "./engine"
import { useTranslationSession } from "./session"
import type { TranslationOutcome, TranslationSession } from "./session"

interface FakeControl {
  availability: Availability
  detectorAvailability: Availability
  detected: DetectedLanguage[]
  /** Throw from the next translator creation, once. */
  failCreateWith: Error | null
  /** Progress to report while creating, if any. */
  createProgress: number | null
  /** Throw from detection, where set. */
  failDetectWith: Error | null
  /** Throw from translating, where set. */
  failTranslateWith: Error | null
  /** Hold a translation until released, keyed by its text. */
  hold: Map<string, { promise: Promise<string>; release: (v: string) => void }>
  translated: string[]
  detectedTexts: string[]
}

function fakeEngine(control: FakeControl): TranslationEngine {
  const handle: TranslatorHandle = {
    inputQuota: 1_000_000,
    translate: async (text: string) => {
      control.translated.push(text)
      if (control.failTranslateWith !== null) throw control.failTranslateWith
      const held = control.hold.get(text)
      return held === undefined ? `T:${text}` : held.promise
    },
  }
  return {
    supported: true,
    detectorSupported: true,
    translatorAvailability: async () => control.availability,
    detectorAvailability: async () => control.detectorAvailability,
    createDetector: async () => ({ detect: async () => control.detected }),
    createTranslator: async (_source, _target, onProgress) => {
      if (control.failCreateWith !== null) {
        const error = control.failCreateWith
        control.failCreateWith = null
        throw error
      }
      if (control.createProgress !== null) onProgress?.(control.createProgress)
      return handle
    },
    detect: async (_detector, text) => {
      control.detectedTexts.push(text)
      if (control.failDetectWith !== null) throw control.failDetectWith
      return control.detected
    },
    translate: async (_translator, text) => handle.translate(text) as Promise<string>,
  }
}

function named(name: string): Error {
  const error = new Error(name)
  error.name = name
  return error
}

interface Harness {
  text: Ref<string>
  source: Ref<string>
  target: Ref<string>
  session: TranslationSession
  operations: Operations
  outcomes: TranslationOutcome[]
}

function mountSession(
  engine: TranslationEngine,
  initial: { text?: string; source?: string; target?: string; debounceMs?: number } = {}
): Harness {
  const text = ref(initial.text ?? "Hello world")
  const source = ref(initial.source ?? "en")
  const target = ref(initial.target ?? "ru")
  const operations = createOperations()
  const outcomes: TranslationOutcome[] = []
  let session: TranslationSession | null = null
  const Root = defineComponent({
    setup() {
      session = useTranslationSession({
        text,
        source,
        target,
        engine,
        operations,
        debounceMs: initial.debounceMs ?? 0,
        onTranslated: (outcome) => outcomes.push(outcome),
      })
      return () => h("div")
    },
  })
  mount(Root)
  if (session === null) throw new Error("no session")
  return { text, source, target, session, operations, outcomes }
}

function control(overrides: Partial<FakeControl> = {}): FakeControl {
  return {
    availability: "available",
    detectorAvailability: "available",
    detected: [{ language: "de", confidence: 0.99 }],
    failCreateWith: null,
    createProgress: null,
    failDetectWith: null,
    failTranslateWith: null,
    hold: new Map(),
    translated: [],
    detectedTexts: [],
    ...overrides,
  }
}

async function settle(): Promise<void> {
  for (let index = 0; index < 10; index++) await Promise.resolve()
}

beforeEach(() => {
  vi.useRealTimers()
})

afterEach(() => {
  vi.useRealTimers()
})

describe("a translation session", () => {
  it("translates a concrete pair and reports the outcome", async () => {
    const fake = control()
    const { session, outcomes } = mountSession(fakeEngine(fake))
    await settle()
    expect(session.result.value).toBe("T:Hello world")
    expect(session.status.value).toBe("done")
    expect(session.effectiveSource.value).toBe("en")
    expect(outcomes).toEqual([
      { text: "Hello world", sourceLanguage: "en", targetLanguage: "ru", detected: null },
    ])
  })

  it("detects the source language where it is automatic", async () => {
    const fake = control()
    const { session } = mountSession(fakeEngine(fake), { source: "auto" })
    await settle()
    expect(session.status.value).toBe("done")
    expect(session.effectiveSource.value).toBe("de")
    expect(session.detected.value?.language).toBe("de")
    expect(fake.translated).toEqual(["Hello world"])
  })

  it("asks for the language itself where detection is unsure", async () => {
    const fake = control({ detected: [{ language: "de", confidence: 0.2 }] })
    const { session } = mountSession(fakeEngine(fake), { source: "auto" })
    await settle()
    expect(session.status.value).toBe("low-confidence")
    expect(session.result.value).toBe("")
    expect(fake.translated).toEqual([])
  })

  it("asks for the language itself where the browser has no detector", async () => {
    const fake = control()
    const engine = fakeEngine(fake)
    Object.defineProperty(engine, "detectorSupported", { value: false })
    const { session } = mountSession(engine, { source: "auto" })
    await settle()
    expect(session.status.value).toBe("low-confidence")
    expect(session.detectorUnsupported.value).toBe(true)
  })

  it("says the pair is unsupported where the browser says so", async () => {
    const fake = control({ availability: "unavailable" })
    const { session } = mountSession(fakeEngine(fake))
    await settle()
    expect(session.status.value).toBe("unsupported")
  })

  it("names a detection failure as a detection failure", async () => {
    const fake = control({ failDetectWith: new Error("detector boom") })
    const { session } = mountSession(fakeEngine(fake), { source: "auto" })
    await settle()
    expect(session.status.value).toBe("error")
    expect(session.failure.value).toBe("detection")
    expect(fake.translated).toEqual([])
  })

  it("names an unsupported pair as a pair failure", async () => {
    const fake = control({ failCreateWith: named("NotSupportedError") })
    const { session } = mountSession(fakeEngine(fake))
    await settle()
    expect(session.status.value).toBe("unsupported")
    expect(session.failure.value).toBe("pair")
  })

  it("names a translation failure as a translation failure", async () => {
    const fake = control({ failTranslateWith: new Error("translate boom") })
    const { session } = mountSession(fakeEngine(fake))
    await settle()
    expect(session.status.value).toBe("error")
    expect(session.failure.value).toBe("translation")
  })

  it("waits for a download press where Chrome needs a gesture, then goes on", async () => {
    const fake = control({ failCreateWith: named("NotAllowedError") })
    const { session } = mountSession(fakeEngine(fake))
    await settle()
    expect(session.status.value).toBe("needs-download")
    expect(session.downloadNeeded.value).toEqual({ source: "en", target: "ru" })

    await session.run()
    expect(session.status.value).toBe("done")
    expect(session.result.value).toBe("T:Hello world")
  })

  it("leaves the text standing where both languages are one", async () => {
    const fake = control()
    const { session, outcomes } = mountSession(fakeEngine(fake), { source: "en", target: "en-GB" })
    await settle()
    expect(session.status.value).toBe("same-language")
    expect(session.result.value).toBe("Hello world")
    expect(fake.translated).toEqual([])
    expect(outcomes).toHaveLength(1)
  })

  it("drops a result that finishes after the text moved on", async () => {
    const fake = control()
    let releaseFirst!: (v: string) => void
    const held = new Promise<string>((resolve) => {
      releaseFirst = resolve
    })
    fake.hold.set("First text", { promise: held, release: () => releaseFirst("T:first") })
    const { text, session } = mountSession(fakeEngine(fake), { text: "First text" })
    await settle()
    expect(session.busy.value).toBe(true)

    text.value = "Second text"
    await settle()
    expect(session.result.value).toBe("T:Second text")

    releaseFirst("T:first")
    await settle()
    expect(session.result.value).toBe("T:Second text")
  })

  it("waits for typing to settle before translating again", async () => {
    vi.useFakeTimers()
    const fake = control()
    const { text, session } = mountSession(fakeEngine(fake), { debounceMs: 450 })
    await vi.advanceTimersByTimeAsync(450)
    await settle()
    expect(session.result.value).toBe("T:Hello world")
    fake.translated.length = 0

    text.value = "Hello again"
    await vi.advanceTimersByTimeAsync(200)
    expect(fake.translated).toEqual([])
    await vi.advanceTimersByTimeAsync(300)
    await settle()
    expect(fake.translated).toEqual(["Hello again"])
    expect(session.result.value).toBe("T:Hello again")
  })

  it("shows a download in Activity with its pair and progress", async () => {
    const fake = control({ createProgress: 0.4 })
    const { session, operations } = mountSession(fakeEngine(fake))
    await settle()
    expect(session.status.value).toBe("done")
    const item = operations.items.value[0]
    expect(item?.label).toContain("English")
    expect(item?.label).toContain("Русский")
    expect(item?.state).toBe("succeeded")
  })

  it("does not translate an empty text", async () => {
    const fake = control()
    const { session } = mountSession(fakeEngine(fake), { text: "   " })
    await settle()
    expect(session.status.value).toBe("idle")
    expect(fake.translated).toEqual([])
  })
})
