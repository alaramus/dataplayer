import { flushPromises, mount } from "@vue/test-utils"
import { Quasar } from "quasar"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { ref } from "vue"

import { createOperations, operationsKey } from "@/shared/operations"
import { withWindowHost } from "@/shared/testing/windows"

import type { TranslationEngine } from "./engine"
import SelectionTranslateWindow from "./SelectionTranslateWindow.vue"
import { useSelectionTranslation } from "./windows"

vi.mock("@/features/preferences/api", () => ({
  usePreferences: () => ({
    data: ref({ translation_source: "auto", translation_target: "interface" }),
  }),
}))

function fakeEngine(supported = true): TranslationEngine {
  return {
    supported,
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

function mountWindow(engine: TranslationEngine) {
  return mount(withWindowHost(SelectionTranslateWindow, { engine }), {
    global: {
      plugins: [Quasar],
      provide: { [operationsKey as symbol]: createOperations() },
    },
  })
}

// WindowDialog's content is drawn by WindowHost, teleported to the body:
// the wrapper holds only the lifecycle anchor, so fields are read where
// they stand, as the other window specs read them.
function field(testid: string): string {
  const found = document.body.querySelector<HTMLTextAreaElement>(`[data-testid="${testid}"]`)
  return found?.value ?? found?.textContent ?? ""
}

beforeEach(() => {
  useSelectionTranslation().close()
})

afterEach(() => {
  useSelectionTranslation().close()
})

describe("the selection translation window", () => {
  it("translates the offered selection and keeps the original beside it", async () => {
    useSelectionTranslation().offer("Hallo Welt, wie geht es dir?")
    const wrapper = mountWindow(fakeEngine())
    await flushPromises()
    await wrapper.vm.$nextTick()
    await flushPromises()

    expect(field("selection-original")).toBe("Hallo Welt, wie geht es dir?")
    expect(field("selection-translation")).toBe("EN:Hallo Welt, wie geht es dir?")
    wrapper.unmount()
  })

  it("says so where the browser cannot translate, rather than waiting", async () => {
    useSelectionTranslation().offer("Hallo Welt")
    const wrapper = mountWindow(fakeEngine(false))
    await flushPromises()
    await wrapper.vm.$nextTick()
    await flushPromises()

    expect(document.body.querySelector('[data-testid="translation-unsupported"]')).not.toBeNull()
    expect(field("selection-translation")).toBe("")
    wrapper.unmount()
  })
})
