import { enableAutoUnmount, mount } from "@vue/test-utils"
import { createPinia, setActivePinia } from "pinia"
import { Quasar } from "quasar"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { nextTick } from "vue"

import { AppSelect } from "@/shared/ui"
import { useVoiceStore } from "@/stores/voice"

import VoiceSelect from "./VoiceSelect.vue"

const IRINA = { name: "Irina", lang: "ru-RU", voiceURI: "irina" }
const ARIA = { name: "Aria", lang: "en-US", voiceURI: "aria" }
const RYAN = { name: "Ryan", lang: "en-GB", voiceURI: "ryan" }

beforeEach(() => {
  setActivePinia(createPinia())
  document.body.innerHTML = ""
  vi.stubGlobal("speechSynthesis", {
    getVoices: () => [IRINA, ARIA, RYAN],
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
  })
})

// Hooks run last-registered first: the control is unmounted, and lets go of
// the synthesis, before the synthesis is taken away.
afterEach(() => {
  vi.unstubAllGlobals()
})
enableAutoUnmount(afterEach)

type Option = { label: string; value: string }

describe("the reading-voice control", () => {
  it("opens on the interface's language and offers its voices", async () => {
    const wrapper = mount(VoiceSelect, { global: { plugins: [Quasar] } })
    await nextTick()
    const [language, voice] = wrapper.findAllComponents(AppSelect)
    expect(language?.props("modelValue")).toBe("en")
    expect((language?.props("options") as Option[]).map((one) => one.label)).toEqual(["English", "Russian"])
    expect((voice?.props("options") as Option[]).map((one) => one.label)).toEqual([
      "Automatic",
      "Aria · en-US",
      "Ryan · en-GB",
    ])
    expect(voice?.props("modelValue")).toBe("")
  })

  it("keeps a voice for the language it is chosen under", async () => {
    const wrapper = mount(VoiceSelect, { global: { plugins: [Quasar] } })
    await nextTick()
    const [language, voice] = wrapper.findAllComponents(AppSelect)
    language?.vm.$emit("update:modelValue", "ru")
    await nextTick()
    expect((voice?.props("options") as Option[]).map((one) => one.value)).toEqual(["", "irina"])

    voice?.vm.$emit("update:modelValue", "irina")
    await nextTick()
    expect(useVoiceStore().voiceFor("ru")).toBe("irina")
    expect(useVoiceStore().voiceFor("en")).toBe("")
    expect(voice?.props("modelValue")).toBe("irina")
  })
})
