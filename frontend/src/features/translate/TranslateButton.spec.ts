import { mount } from "@vue/test-utils"
import { Quasar } from "quasar"
import { afterEach, beforeEach, describe, expect, it } from "vitest"

import TranslateButton from "./TranslateButton.vue"
import { useSelectionTranslation } from "./windows"

function mountButton(props: Record<string, unknown>) {
  return mount(TranslateButton, { props, global: { plugins: [Quasar] } })
}

function enabled(wrapper: ReturnType<typeof mountButton>): boolean {
  // The kit's disabled shape is a wrapper marked aria-disabled (U14).
  return !wrapper.html().includes('aria-disabled="true"')
}

beforeEach(() => {
  useSelectionTranslation().close()
})

afterEach(() => {
  document.dispatchEvent(new Event("selectionchange"))
})

describe("the translate button", () => {
  it("is off until the surface behind it holds a selection", async () => {
    let selected = ""
    const wrapper = mountButton({ getSelection: () => selected, testid: "translate-selection" })
    expect(enabled(wrapper)).toBe(false)

    selected = "Hallo Welt"
    document.dispatchEvent(new Event("selectionchange"))
    await wrapper.vm.$nextTick()
    expect(enabled(wrapper)).toBe(true)
  })

  it("catches a selection an editor settles after the pointer comes up", async () => {
    // An editor syncs its state from the DOM in its own selectionchange
    // listener, which may run after this button's: the event alone can
    // read the selection before it existed. The frame after pointerup
    // reads the settled one.
    let selected = ""
    const wrapper = mountButton({ getSelection: () => selected, testid: "translate-selection" })
    expect(enabled(wrapper)).toBe(false)

    selected = "Settled by now"
    document.dispatchEvent(new Event("pointerup"))
    await new Promise<void>((resolve) => requestAnimationFrame(() => resolve()))
    await wrapper.vm.$nextTick()
    expect(enabled(wrapper)).toBe(true)
  })

  it("opens the compact window on the selection it was pressed with", async () => {
    const wrapper = mountButton({ selection: "Hallo brave Welt", testid: "translate-selection" })
    expect(wrapper.get('[data-testid="translate-selection"]').attributes("aria-label")).toBe(
      "Translate selection"
    )
    await wrapper.get('[data-testid="translate-selection"]').trigger("click")
    expect(useSelectionTranslation().open.value).toBe(true)
    expect(useSelectionTranslation().text.value).toBe("Hallo brave Welt")
  })

  it("asks the surface again at the press, as an editor is asked", async () => {
    let selected = "first"
    const wrapper = mountButton({ getSelection: () => selected, testid: "translate-selection" })
    document.dispatchEvent(new Event("selectionchange"))
    await wrapper.vm.$nextTick()

    selected = "second, still selected"
    await wrapper.get('[data-testid="translate-selection"]').trigger("click")
    expect(useSelectionTranslation().text.value).toBe("second, still selected")
  })

  it("stays off for whitespace, and while the caller disables it", async () => {
    const wrapper = mountButton({ selection: "   ", testid: "translate-selection" })
    expect(enabled(wrapper)).toBe(false)
    await wrapper.setProps({ selection: "Real text", disable: true })
    expect(enabled(wrapper)).toBe(false)
  })
})
