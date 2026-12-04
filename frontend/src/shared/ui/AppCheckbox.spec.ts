import { mount } from "@vue/test-utils"
import { QCheckbox, Quasar } from "quasar"
import { describe, expect, it, vi } from "vitest"

import AppCheckbox from "./AppCheckbox.vue"
import { formLayoutKey } from "./formLayout"

describe("form checkbox", () => {
  it("keeps its label, keyboard state and boolean value contract in a form", async () => {
    const changed = vi.fn()
    const wrapper = mount(AppCheckbox, {
      global: { plugins: [Quasar], provide: { [formLayoutKey as symbol]: true } },
      props: { modelValue: false, label: "Unique", indeterminate: true, "onUpdate:modelValue": changed },
    })
    expect(wrapper.get('[role="checkbox"]').attributes("aria-checked")).toBe("mixed")
    expect(wrapper.text()).toContain("Unique")
    expect(wrapper.getComponent(QCheckbox).props("dense")).toBe(true)
    expect(wrapper.getComponent(QCheckbox).props("color")).toBe("dp-control-selected")
    await wrapper.get('[role="checkbox"]').trigger("click")
    expect(changed.mock.calls).toEqual([[true]])
    const refused = vi.fn()
    const disabled = mount(AppCheckbox, {
      global: { plugins: [Quasar] },
      props: { modelValue: false, "onUpdate:modelValue": refused }, attrs: { disable: true },
    })
    await disabled.get('[role="checkbox"]').trigger("click")
    expect(refused).not.toHaveBeenCalled()
  })

  // One look in or out of a form (D186): outside one the box used to come out
  // in Quasar's brand blue next to a form's neutral one.
  it("keeps the default density but marks neutrally outside forms", () => {
    const wrapper = mount(AppCheckbox, {
      global: { plugins: [Quasar] }, props: { modelValue: true },
    })
    expect(wrapper.getComponent(QCheckbox).props("dense")).toBe(false)
    expect(wrapper.getComponent(QCheckbox).props("color")).toBe("dp-control-selected")
  })
})
