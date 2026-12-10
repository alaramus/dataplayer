import { mount } from "@vue/test-utils"
import { Quasar } from "quasar"
import { describe, expect, it } from "vitest"

import type { RunPublic } from "@/client"
import { AppIconButton } from "@/shared/ui"

import RunOutcome from "./RunOutcome.vue"

// The table itself is another spec's subject; here only the commands it
// carries into its own row matter, pin first among them.
const ResultTableStub = {
  template: `<div><slot name="commands-end" /></div>`,
}

const run = {
  id: "r1",
  connector_id: "c1",
  document_id: "d1",
  document_revision: 1,
  status: "succeeded",
  mode: "read",
  scope: "statement",
  timeout_seconds: 30,
  statement_count: 1,
  started_at: "2026-09-27T10:00:00Z",
  error: null,
  statements: [
    {
      ordinal: 0,
      kind: "read",
      status: "succeeded",
      duration_ms: 1,
      result_id: "res1",
      diagnostic: null,
      notices: [],
      command_tag: "SELECT",
    },
  ],
} as unknown as RunPublic

function mountOutcome(pinned: boolean) {
  return mount(RunOutcome, {
    props: { run, pinned },
    global: {
      plugins: [Quasar],
      stubs: { ResultTable: ResultTableStub },
    },
  })
}

function pinButton(wrapper: ReturnType<typeof mountOutcome>) {
  const button = wrapper
    .findAllComponents(AppIconButton)
    .find((candidate) => String(candidate.props("tooltip")).includes("result"))
  if (button === undefined) throw new Error("the pin button is not there")
  return button
}

describe("keeping a result past the next run", () => {
  it("starts unpinned, and says so", async () => {
    const wrapper = mountOutcome(false)
    const pin = pinButton(wrapper)

    expect(pin.props("tooltip")).toBe("Keep this result when the next run finishes")
    expect(wrapper.get('[data-testid="run-pin"]').classes()).not.toContain("run-outcome__pin--active")
    expect(wrapper.get('[data-testid="run-pin"]').attributes("aria-pressed")).toBe("false")

    await wrapper.get('[data-testid="run-pin"]').trigger("click")
    expect(wrapper.emitted("toggle-pin")).toEqual([[]])
    wrapper.unmount()
  })

  it("is drawn pinned when the result is the one kept, and says how to undo it", () => {
    const wrapper = mountOutcome(true)
    const pin = pinButton(wrapper)

    expect(pin.props("tooltip")).toBe("Unpin this result and show the latest one")
    expect(wrapper.get('[data-testid="run-pin"]').classes()).toContain("run-outcome__pin--active")
    expect(wrapper.get('[data-testid="run-pin"]').attributes("aria-pressed")).toBe("true")
    wrapper.unmount()
  })
})
