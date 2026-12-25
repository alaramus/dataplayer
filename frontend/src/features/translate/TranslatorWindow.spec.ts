import { flushPromises, mount } from "@vue/test-utils"
import { Quasar } from "quasar"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { computed, ref } from "vue"

import { createOperations, operationsKey } from "@/shared/operations"
import { withWindowHost } from "@/shared/testing/windows"

import type { TranslationEngine } from "./engine"
import TranslatorWindow from "./TranslatorWindow.vue"
import { useTranslatorWindow } from "./windows"

const record = vi.hoisted(() => vi.fn(async (body: Record<string, unknown>) => ({
  id: "entry-1",
  preview: String(body.text),
  length: String(body.text).length,
  source_language: body.source_language,
  translated_at: new Date().toISOString(),
})))
const remove = vi.hoisted(() => vi.fn(async () => ({ deleted: 1 })))
const whole = vi.hoisted(() => vi.fn(async () => "Hallo Welt aus einem langen Test mit vielen Worten"))

vi.mock("./api", () => ({
  useTranslationItems: () => {
    const items = ref([{
      id: "entry-9",
      preview: "Hallo Welt aus einem langen Test mit vielen Worten und mehr",
      length: 60,
      source_language: "de",
      translated_at: "2026-12-23T10:00:00Z",
    }])
    return {
      data: ref({ items: items.value, total: items.value.length }),
      items: computed(() => items.value),
      isLoading: ref(false),
    }
  },
  useRecordTranslation: () => ({ mutateAsync: record, isPending: ref(false) }),
  useDeleteTranslations: () => ({ mutateAsync: remove, isPending: ref(false) }),
  wholeTranslation: whole,
}))

vi.mock("@/features/preferences/api", () => ({
  usePreferences: () => ({
    data: ref({ translation_source: "auto", translation_target: "interface" }),
  }),
}))

function fakeEngine(): TranslationEngine {
  return {
    supported: true,
    detectorSupported: true,
    translatorAvailability: async () => "available",
    detectorAvailability: async () => "available",
    createDetector: async () => ({ detect: async () => [{ language: "de", confidence: 0.99 }] }),
    createTranslator: async () => ({
      inputQuota: 100_000,
      translate: async (text: string) => `EN:${text}`,
    }),
    detect: async () => [{ language: "de", confidence: 0.99 }],
    translate: async (_translator, text) => `EN:${text}`,
  }
}

function mountWindow() {
  useTranslatorWindow().open.value = true
  return mount(withWindowHost(TranslatorWindow, { engine: fakeEngine() }), {
    global: {
      plugins: [Quasar],
      provide: { [operationsKey as symbol]: createOperations() },
    },
  })
}

function mountClosedWindow() {
  useTranslatorWindow().close()
  return mount(withWindowHost(TranslatorWindow, { engine: fakeEngine() }), {
    global: {
      plugins: [Quasar],
      provide: { [operationsKey as symbol]: createOperations() },
    },
  })
}

// WindowDialog's content is drawn by WindowHost, teleported to the body:
// the wrapper holds only the lifecycle anchor, so fields are read and
// pressed where they stand, as the other window specs do.
function field(testid: string): HTMLTextAreaElement {
  const found = document.body.querySelector<HTMLTextAreaElement>(`[data-testid="${testid}"]`)
  if (found === null) throw new Error(`The ${testid} field did not render`)
  return found
}

function click(testid: string): void {
  const found = document.body.querySelector<HTMLElement>(`[data-testid="${testid}"]`)
  if (found === null) throw new Error(`The ${testid} control did not render`)
  found.click()
}

async function typed(wrapper: ReturnType<typeof mountWindow>, testid: string, value: string) {
  const target = field(testid)
  target.value = value
  target.dispatchEvent(new Event("input", { bubbles: true }))
  // The window translates after a pause in typing (450ms), then settles.
  await new Promise((resolve) => setTimeout(resolve, 600))
  await flushPromises()
  await wrapper.vm.$nextTick()
}

beforeEach(() => {
  record.mockClear()
  remove.mockClear()
  whole.mockClear()
  useTranslatorWindow().close()
})

afterEach(() => {
  useTranslatorWindow().close()
  vi.unstubAllGlobals()
})

describe("the translator window", () => {
  it("closes from the same Close command the selection window ends with", async () => {
    const wrapper = mountWindow()
    await flushPromises()
    expect(useTranslatorWindow().open.value).toBe(true)
    click("translator-close")
    await flushPromises()
    expect(useTranslatorWindow().open.value).toBe(false)
    wrapper.unmount()
  })

  it("mounts closed as the app mounts it, and opens from there", async () => {
    // Mounted shut, the immediate watch runs its closed branch during setup:
    // whatever it stops has to exist by then.
    const wrapper = mountClosedWindow()
    await flushPromises()
    useTranslatorWindow().open.value = true
    await flushPromises()
    await wrapper.vm.$nextTick()
    expect(field("translator-source")).toBeTruthy()
    wrapper.unmount()
  })

  it("starts empty after being closed and reopened", async () => {
    const wrapper = mountWindow()
    await flushPromises()
    await typed(wrapper, "translator-source", "Hallo Welt")
    expect(field("translator-result").value).toBe("EN:Hallo Welt")

    click("translator-close")
    await flushPromises()
    expect(useTranslatorWindow().open.value).toBe(false)

    useTranslatorWindow().open.value = true
    await flushPromises()
    await wrapper.vm.$nextTick()
    expect(field("translator-source").value).toBe("")
    expect(field("translator-result").value).toBe("")
    wrapper.unmount()
  })

  it("translates after a pause and keeps the source text as one entry", async () => {
    const wrapper = mountWindow()
    await flushPromises()
    await typed(wrapper, "translator-source", "Hallo Welt")
    expect(field("translator-result").value).toBe("EN:Hallo Welt")
    expect(record).toHaveBeenCalledWith({ id: null, text: "Hallo Welt", source_language: "de" })
    wrapper.unmount()
  })

  it("starts a new entry after the text is cleared", async () => {
    const wrapper = mountWindow()
    await flushPromises()
    await typed(wrapper, "translator-source", "Hallo Welt")
    expect(record).toHaveBeenCalledTimes(1)

    click("translator-clear")
    await flushPromises()
    await typed(wrapper, "translator-source", "Guten Morgen")
    expect(record).toHaveBeenLastCalledWith({ id: null, text: "Guten Morgen", source_language: "de" })
    wrapper.unmount()
  })

  it("restores a history entry whole, without keeping it again", async () => {
    const wrapper = mountWindow()
    await flushPromises()
    click("translator-history-button")
    await wrapper.vm.$nextTick()
    await flushPromises()

    const item = document.body.querySelector<HTMLButtonElement>(
      '[data-testid="translator-history-item"]'
    )
    expect(item?.textContent).toContain("Hallo Welt aus einem langen")
    item?.click()
    await new Promise((resolve) => setTimeout(resolve, 600))
    await flushPromises()
    await wrapper.vm.$nextTick()

    expect(field("translator-source").value).toBe(
      "Hallo Welt aus einem langen Test mit vielen Worten"
    )
    // Restoring and retranslating the same text is not a second entry.
    expect(record).not.toHaveBeenCalledWith(
      expect.objectContaining({ text: "Hallo Welt aus einem langen Test mit vielen Worten" })
    )
    wrapper.unmount()
  })

  it("dictates into the source and translates what was heard", async () => {
    const engines: Array<{
      lang: string
      start: ReturnType<typeof vi.fn>
      onresult: ((event: {
        resultIndex: number
        results: { length: number; 0: { transcript: string; isFinal: boolean } }
      }) => void) | null
    }> = []
    class FakeRecognition {
      lang = ""
      continuous = false
      interimResults = false
      onresult: (typeof engines)[number]["onresult"] = null
      onerror: ((event: { error: string }) => void) | null = null
      onend: (() => void) | null = null
      start = vi.fn()
      stop = vi.fn()
      constructor() {
        engines.push(this)
      }
    }
    vi.stubGlobal("SpeechRecognition", FakeRecognition)

    const wrapper = mountWindow()
    await flushPromises()

    click("translator-dictate")
    expect(engines[0]?.start).toHaveBeenCalled()
    expect(engines[0]?.lang).toBe(navigator.language)

    engines[0]?.onresult?.({
      resultIndex: 0,
      results: { length: 1, 0: { length: 1, isFinal: false, 0: { transcript: "Hallo Welt" } } },
    })
    await new Promise((resolve) => setTimeout(resolve, 600))
    await flushPromises()
    await wrapper.vm.$nextTick()

    expect(field("translator-source").value).toBe("Hallo Welt")
    expect(field("translator-result").value).toBe("EN:Hallo Welt")
    wrapper.unmount()
  })

  it("deletes an entry from the history list", async () => {
    const wrapper = mountWindow()
    click("translator-history-button")
    await wrapper.vm.$nextTick()
    await flushPromises()

    click("translator-history-delete")
    await flushPromises()
    expect(remove).toHaveBeenCalledWith(["entry-9"])
    wrapper.unmount()
  })
})
