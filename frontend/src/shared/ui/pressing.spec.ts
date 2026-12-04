import { flushPromises, mount } from "@vue/test-utils"
import { Quasar } from "quasar"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { defineComponent, h, nextTick, ref } from "vue"

import AppButton from "./AppButton.vue"
import AppIconButton from "./AppIconButton.vue"
import AppSpinner from "./AppSpinner.vue"
import AppToggle from "./AppToggle.vue"
import { BUSY_DELAY_MS, holdPressWhileAsking, useDelayedFlag } from "./pressing"

/** A promise the test settles itself, standing for a request in flight. */
function deferred() {
  let resolve: (value?: unknown) => void = () => {}
  let reject: (cause: unknown) => void = () => {}
  const promise = new Promise((done, fail) => {
    resolve = done
    reject = fail
  })
  return { promise, resolve, reject }
}

function spinnerOf(wrapper: ReturnType<typeof mount>): boolean {
  return wrapper.find(".q-btn__content .q-spinner, .q-spinner").exists()
}

beforeEach(() => {
  vi.useFakeTimers()
})
afterEach(() => {
  vi.useRealTimers()
})

/** A flag read through a component, so its watcher and timer live as they do in one. */
function flagOf(source: () => boolean): ReturnType<typeof useDelayedFlag> {
  let flag: ReturnType<typeof useDelayedFlag> | undefined
  mount(
    defineComponent({
      setup() {
        flag = useDelayedFlag(source)
        return () => h("div")
      },
    })
  )
  if (flag === undefined) throw new Error("not mounted")
  return flag
}

describe("useDelayedFlag", () => {
  it("turns on only after the threshold, and off at once", async () => {
    const source = ref(false)
    const flag = flagOf(() => source.value)
    source.value = true
    await nextTick()
    vi.advanceTimersByTime(BUSY_DELAY_MS - 1)
    expect(flag.value).toBe(false)
    vi.advanceTimersByTime(1)
    expect(flag.value).toBe(true)
    source.value = false
    await nextTick()
    expect(flag.value).toBe(false)
  })

  it("never turns on for work shorter than the threshold", async () => {
    const source = ref(false)
    const flag = flagOf(() => source.value)
    source.value = true
    await nextTick()
    vi.advanceTimersByTime(BUSY_DELAY_MS / 2)
    source.value = false
    await nextTick()
    vi.advanceTimersByTime(BUSY_DELAY_MS * 2)
    expect(flag.value).toBe(false)
  })
})

describe.each([
  ["AppButton", AppButton, { label: "Save" }],
  ["AppIconButton", AppIconButton, { icon: "save", tooltip: "Save" }],
] as const)("%s pressed", (_name, component, props) => {
  it("refuses a second press while its work is under way, and takes one after", async () => {
    const work = deferred()
    const handler = vi.fn(() => work.promise)
    const wrapper = mount(component, {
      global: { plugins: [Quasar] },
      props: { ...props, onClick: handler },
    })
    const button = wrapper.get("button")

    await button.trigger("click")
    await button.trigger("click")
    expect(handler).toHaveBeenCalledTimes(1)
    expect(button.attributes("aria-busy")).toBe("true")

    work.resolve()
    await flushPromises()
    await button.trigger("click")
    expect(handler).toHaveBeenCalledTimes(2)
  })

  it("draws the spinner only once the work outlasts the threshold", async () => {
    const work = deferred()
    const wrapper = mount(component, {
      global: { plugins: [Quasar] },
      props: { ...props, onClick: () => work.promise },
    })

    await wrapper.get("button").trigger("click")
    vi.advanceTimersByTime(BUSY_DELAY_MS - 1)
    await nextTick()
    expect(spinnerOf(wrapper)).toBe(false)
    vi.advanceTimersByTime(1)
    await nextTick()
    expect(spinnerOf(wrapper)).toBe(true)

    work.resolve()
    await flushPromises()
    expect(spinnerOf(wrapper)).toBe(false)
  })

  it("is free again after its work fails", async () => {
    const work = deferred()
    const handler = vi.fn(() => work.promise.catch(() => undefined))
    const wrapper = mount(component, {
      global: { plugins: [Quasar] },
      props: { ...props, onClick: handler },
    })
    await wrapper.get("button").trigger("click")
    work.reject(new Error("refused"))
    await flushPromises()
    await wrapper.get("button").trigger("click")
    expect(handler).toHaveBeenCalledTimes(2)
  })

  it("refuses a press while the caller says it is loading, before any spinner", async () => {
    const handler = vi.fn()
    const wrapper = mount(component, {
      global: { plugins: [Quasar] },
      props: { ...props, loading: true, onClick: handler },
    })
    await wrapper.get("button").trigger("click")
    expect(handler).not.toHaveBeenCalled()
    expect(spinnerOf(wrapper)).toBe(false)
  })

  it("leaves a handler that returns nothing free at once", async () => {
    const handler = vi.fn()
    const wrapper = mount(component, {
      global: { plugins: [Quasar] },
      props: { ...props, onClick: handler },
    })
    await wrapper.get("button").trigger("click")
    await wrapper.get("button").trigger("click")
    expect(handler).toHaveBeenCalledTimes(2)
  })

  it("draws no spinner while the press waits for a person's answer", async () => {
    let answer: () => void = () => {}
    const question = deferred()
    const wrapper = mount(component, {
      global: { plugins: [Quasar] },
      props: {
        ...props,
        onClick: async () => {
          answer = holdPressWhileAsking()
          await question.promise
        },
      },
    })
    await wrapper.get("button").trigger("click")
    vi.advanceTimersByTime(BUSY_DELAY_MS * 3)
    await nextTick()
    expect(spinnerOf(wrapper)).toBe(false)
    expect(wrapper.get("button").attributes("aria-busy")).toBe("true")

    answer()
    await nextTick()
    vi.advanceTimersByTime(BUSY_DELAY_MS)
    await nextTick()
    expect(spinnerOf(wrapper)).toBe(true)
    question.resolve()
  })
})

describe("AppSpinner", () => {
  it("keeps its room but stays invisible until the threshold", async () => {
    const wrapper = mount(AppSpinner, { global: { plugins: [Quasar] } })
    expect(wrapper.find(".app-spinner--waiting").exists()).toBe(true)
    vi.advanceTimersByTime(BUSY_DELAY_MS)
    await nextTick()
    expect(wrapper.find(".app-spinner--waiting").exists()).toBe(false)
  })
})

describe("a choice the server keeps", () => {
  it("shows the toggle turned at once, holds it while saving, and turns back on refusal", async () => {
    const work = deferred()
    const wrapper = mount(AppToggle, {
      global: { plugins: [Quasar] },
      props: { modelValue: false, "onUpdate:modelValue": () => work.promise },
    })
    await wrapper.get('[role="switch"]').trigger("click")
    expect(wrapper.get('[role="switch"]').attributes("aria-checked")).toBe("true")
    expect(wrapper.get('[role="switch"]').attributes("aria-busy")).toBe("true")

    work.reject(new Error("refused"))
    await flushPromises()
    expect(wrapper.get('[role="switch"]').attributes("aria-checked")).toBe("false")
  })

  it("lets the model take over once the server has answered", async () => {
    const work = deferred()
    const wrapper = mount(AppToggle, {
      global: { plugins: [Quasar] },
      props: { modelValue: false, "onUpdate:modelValue": () => work.promise },
    })
    await wrapper.get('[role="switch"]').trigger("click")
    work.resolve()
    await flushPromises()
    await wrapper.setProps({ modelValue: true })
    expect(wrapper.get('[role="switch"]').attributes("aria-checked")).toBe("true")
    expect(wrapper.get('[role="switch"]').attributes("aria-busy")).toBeUndefined()
  })

  it("leaves a plain v-model alone", async () => {
    const wrapper = mount(AppToggle, {
      global: { plugins: [Quasar] },
      props: { modelValue: false, "onUpdate:modelValue": () => undefined },
    })
    await wrapper.get('[role="switch"]').trigger("click")
    expect(wrapper.get('[role="switch"]').attributes("aria-checked")).toBe("false")
  })
})
