import { flushPromises, mount } from "@vue/test-utils"
import { createPinia, setActivePinia } from "pinia"
import { Quasar } from "quasar"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import { AppIconButton } from "@/shared/ui"

import { useReadAloud } from "./readAloud"
import ReadAloudButton from "./ReadAloudButton.vue"

class FakeUtterance {
  onend: (() => void) | null = null
  onerror: (() => void) | null = null
  voice: unknown = null
  constructor(public text: string) {}
}

const spoken: FakeUtterance[] = []

function stubSpeech() {
  vi.stubGlobal("SpeechSynthesisUtterance", FakeUtterance)
  vi.stubGlobal("speechSynthesis", {
    speak: (utterance: FakeUtterance) => spoken.push(utterance),
    cancel: vi.fn(),
    getVoices: () => [{ name: "English", lang: "en-US", voiceURI: "english", default: true }],
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
  })
}

beforeEach(() => {
  spoken.length = 0
  setActivePinia(createPinia())
  stubSpeech()
})

afterEach(() => {
  useReadAloud().stop()
  vi.unstubAllGlobals()
})

function listenButton(wrapper: ReturnType<typeof mount>) {
  return wrapper.get('[data-testid="file-listen"]')
}

describe("the read-aloud button", () => {
  it("reads plain text as it is, keeping code marks", async () => {
    const wrapper = mount(ReadAloudButton, {
      props: { text: "SELECT * FROM orders", language: "en", testid: "file-listen" },
      global: { plugins: [Quasar] },
    })

    await flushPromises()
    await listenButton(wrapper).trigger("click")
    await flushPromises()

    expect(spoken.map((one) => one.text)).toEqual(["SELECT * FROM orders"])
  })

  it("strips Markdown only where the caller says so", async () => {
    const wrapper = mount(ReadAloudButton, {
      props: {
        text: "**Hello** [there](https://example.test)",
        language: "en",
        stripMarkdown: true,
        testid: "file-listen",
      },
      global: { plugins: [Quasar] },
    })

    await flushPromises()
    await listenButton(wrapper).trigger("click")
    await flushPromises()

    expect(spoken.map((one) => one.text)).toEqual(["Hello there"])
  })

  it("says where the voice of each language is chosen", () => {
    const wrapper = mount(ReadAloudButton, {
      props: { text: "A file", language: "en", listenLabel: "Listen to the file", testid: "file-listen" },
      global: { plugins: [Quasar] },
    })
    expect(listenButton(wrapper).attributes("aria-label")).toBe("Listen to the file")
    expect(wrapper.findComponent(AppIconButton).props("tooltip")).toBe("Listen to the file. The voice for each language is chosen in Preferences")
  })

  it("reads the stop in red while its own text is being read", async () => {
    const wrapper = mount(ReadAloudButton, {
      props: { text: "A file", language: "en", testid: "file-listen" },
      global: { plugins: [Quasar] },
    })

    await flushPromises()
    await listenButton(wrapper).trigger("click")
    expect(listenButton(wrapper).attributes("aria-label")).toBe("Stop reading aloud")
    expect(listenButton(wrapper).classes()).toContain("app-icon-button--live")

    await listenButton(wrapper).trigger("click")
    expect(useReadAloud().speaking.value).toBeNull()
  })

  it("keeps saying stop when its text changes while it is read", async () => {
    const wrapper = mount(ReadAloudButton, {
      props: { text: "A file", language: "en", testid: "file-listen" },
      global: { plugins: [Quasar] },
    })

    await flushPromises()
    await listenButton(wrapper).trigger("click")
    await wrapper.setProps({ text: "A file, edited" })
    expect(listenButton(wrapper).attributes("aria-label")).toBe("Stop reading aloud")

    await listenButton(wrapper).trigger("click")
    expect(useReadAloud().speaking.value).toBeNull()
    expect(spoken).toHaveLength(1)
  })

  it("disables reading when the browser has no voice for the text's language", async () => {
    const wrapper = mount(ReadAloudButton, {
      props: { text: "يُختار صوت كل لغة من التفضيلات في هذا المتصفح.", testid: "file-listen" },
      global: { plugins: [Quasar] },
    })
    await flushPromises()
    await vi.waitFor(() => {
      expect(wrapper.findComponent(AppIconButton).props("tooltip")).toBe(
        "No voice is available for this language in your browser"
      )
    })
    expect(wrapper.find('[role="button"][aria-disabled="true"]').exists()).toBe(true)
    await listenButton(wrapper).trigger("click")
    expect(spoken).toHaveLength(0)
    wrapper.unmount()
  })

  it("explains when the language cannot be determined", async () => {
    const wrapper = mount(ReadAloudButton, {
      props: { text: "OK", testid: "file-listen" },
      global: { plugins: [Quasar] },
    })
    await flushPromises()
    await vi.waitFor(() => {
      expect(wrapper.findComponent(AppIconButton).props("tooltip")).toBe(
        "The language of this text could not be determined"
      )
    })
    expect(wrapper.find('[role="button"][aria-disabled="true"]').exists()).toBe(true)
    wrapper.unmount()
  })

  it("enables reading when a matching voice arrives later", async () => {
    let voices: Array<{ name: string; lang: string; voiceURI: string; default: boolean }> = []
    const events: { refresh?: () => void } = {}
    vi.stubGlobal("speechSynthesis", {
      getVoices: () => voices,
      addEventListener: (_event: string, listener: () => void) => { events.refresh = listener },
      removeEventListener: vi.fn(),
      speak: (utterance: FakeUtterance) => spoken.push(utterance),
      cancel: vi.fn(),
    })
    const wrapper = mount(ReadAloudButton, {
      props: { text: "مرحبا بالعالم", language: "ar", testid: "file-listen" },
      global: { plugins: [Quasar] },
    })
    await flushPromises()
    expect(wrapper.find('[aria-disabled="true"]').exists()).toBe(true)

    voices = [{ name: "Arabic", lang: "ar-EG", voiceURI: "arabic", default: false }]
    events.refresh?.()
    await flushPromises()
    expect(wrapper.find('[aria-disabled="true"]').exists()).toBe(false)
    await listenButton(wrapper).trigger("click")
    await flushPromises()
    expect(spoken.map((one) => one.text)).toEqual(["مرحبا بالعالم"])
    wrapper.unmount()
  })
})
