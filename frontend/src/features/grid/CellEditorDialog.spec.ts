import { flushPromises, mount } from "@vue/test-utils"
import { Quasar } from "quasar"
import { beforeEach, describe, expect, it, vi } from "vitest"

import type { FetchColumn } from "@/client"
import { saveEditorFontSize } from "@/features/content/editorFontSize"
import { withWindowHost } from "@/shared/testing/windows"

import CellEditorDialog from "./CellEditorDialog.vue"

// CodeMirror itself is a browser editor (the file screens stub it the same
// way): what is under test here is which surface the cell opened in, and
// what it was given.
const CodeEditorStub = {
  props: {
    modelValue: { type: String, required: true },
    filename: { type: String, required: true },
    languageHint: { type: String, default: null },
    validation: { type: String, default: null },
    readonly: { type: Boolean, default: false },
    fontSize: { type: Number, default: undefined },
  },
  emits: ["update:modelValue"],
  template: `
    <textarea
      :value="modelValue"
      :readonly="readonly"
      :data-font-size="fontSize"
      :data-filename="filename"
      :data-language-hint="languageHint"
      :data-validation="validation"
      @input="$emit('update:modelValue', $event.target.value)"
    />
  `,
}

function columnOf(overrides: Partial<FetchColumn> = {}): FetchColumn {
  return {
    name: "payload",
    type: { sql: "jsonb", category: "json" },
    nullable: true,
    editable: true,
    ...overrides,
  }
}

function mountEditor(
  column: FetchColumn,
  value: string | null,
  detectedDateTimeKind?: "date" | "time" | "timestamp" | null
) {
  return mount(
    withWindowHost(CellEditorDialog, {
      modelValue: true,
      column,
      value,
      detectedDateTimeKind,
      saving: false,
      error: "",
    }),
    {
      global: {
        plugins: [Quasar],
        stubs: { CodeEditor: CodeEditorStub },
      },
      attachTo: document.body,
    }
  )
}

function editorElement(): HTMLTextAreaElement | HTMLInputElement {
  const found = document.body.querySelector<HTMLElement>('[data-testid="grid-edit-value"]')
  if (found === null) throw new Error("the cell editor shows no value field")
  return found as HTMLTextAreaElement | HTMLInputElement
}

beforeEach(() => {
  localStorage.clear()
  vi.spyOn(window, "scrollTo").mockImplementation(() => undefined)
})

function press(testid: string): void {
  document.body.querySelector<HTMLElement>(`[data-testid="${testid}"]`)?.click()
}

describe("the cell editor", () => {
  it("opens a JSON column in the code editor as JSON, and saves what was typed there", async () => {
    const wrapper = mountEditor(columnOf(), '{"a":1}')
    await flushPromises()

    const editor = editorElement()
    expect(editor.tagName).toBe("TEXTAREA")
    expect(editor.getAttribute("data-filename")).toBe("payload.json")
    expect(editor.getAttribute("data-language-hint")).toBe("json")
    expect(editor.getAttribute("data-validation")).toBe("json")
    // A one-line value arrives laid out over lines, ready to read.
    expect(editor).toHaveProperty("value", '{\n  "a": 1\n}')

    editor.value = '{"a":2}'
    editor.dispatchEvent(new Event("input", { bubbles: true }))
    document.body.querySelector<HTMLElement>('[data-testid="grid-edit-save"]')?.click()
    await flushPromises()

    expect(wrapper.findComponent(CellEditorDialog).emitted("save")).toEqual([['{"a":2}']])
    wrapper.unmount()
  })

  it("recognises JSON in a text column by its text", async () => {
    const wrapper = mountEditor(
      columnOf({ type: { sql: "text", category: "string" } }),
      '{"a":1}'
    )
    await flushPromises()

    const editor = editorElement()
    expect(editor.tagName).toBe("TEXTAREA")
    expect(editor.getAttribute("data-validation")).toBe("json")
    expect(editor).toHaveProperty("value", '{\n  "a": 1\n}')
    wrapper.unmount()
  })

  it("opens a multi-line value in the code editor without a language", async () => {
    const wrapper = mountEditor(
      columnOf({ type: { sql: "text", category: "string" } }),
      "one\ntwo"
    )
    await flushPromises()

    const editor = editorElement()
    expect(editor.tagName).toBe("TEXTAREA")
    expect(editor.getAttribute("data-filename")).toBe("payload.txt")
    expect(editor.getAttribute("data-language-hint")).toBeNull()
    expect(editor.getAttribute("data-validation")).toBeNull()
    wrapper.unmount()
  })

  it("draws a JSON cell at the reader's saved editor size, and steps and keeps it", async () => {
    // A size chosen in an ordinary editor (D48) is the one this editor opens at.
    saveEditorFontSize(20)
    const wrapper = mountEditor(columnOf(), '{"a":1}')
    await flushPromises()

    const size = () => editorElement().getAttribute("data-font-size")
    expect(size()).toBe("20")
    const order = [...document.body.querySelectorAll("[data-testid]")].map(
      (node) => node.getAttribute("data-testid")
    )
    expect(order.indexOf("grid-edit-text-smaller")).toBeLessThan(order.indexOf("grid-edit-text-larger"))
    expect(order.indexOf("grid-edit-text-larger")).toBeLessThan(order.indexOf("grid-edit-copy"))

    press("grid-edit-text-larger")
    await flushPromises()
    expect(size()).toBe("21")
    press("grid-edit-text-smaller")
    press("grid-edit-text-smaller")
    await flushPromises()
    expect(size()).toBe("19")
    wrapper.unmount()

    const reopened = mountEditor(columnOf(), '{"a":1}')
    await flushPromises()
    expect(editorElement().getAttribute("data-font-size")).toBe("19")
    reopened.unmount()
  })

  it("opens a binary cell in the code editor at that size, buttons and all", async () => {
    const wrapper = mountEditor(
      columnOf({ name: "blob", type: { sql: "bytea", category: "binary" } }),
      "\\xdeadbeef"
    )
    await flushPromises()

    const editor = editorElement()
    expect(editor.tagName).toBe("TEXTAREA")
    expect(editor.getAttribute("data-filename")).toBe("blob.txt")
    expect(editor.getAttribute("data-font-size")).toBe("13")

    press("grid-edit-text-larger")
    await flushPromises()
    expect(editor.getAttribute("data-font-size")).toBe("14")
    wrapper.unmount()
  })

  it("copies the value as it stands in the editor, edited or not", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined)
    Object.defineProperty(navigator, "clipboard", {
      configurable: true,
      value: { writeText },
    })
    const wrapper = mountEditor(columnOf(), '{"a":1}')
    await flushPromises()

    const editor = editorElement()
    editor.value = '{"a":2}'
    editor.dispatchEvent(new Event("input", { bubbles: true }))
    document.body.querySelector<HTMLElement>('[data-testid="grid-edit-copy"]')?.click()
    await flushPromises()

    expect(writeText).toHaveBeenCalledWith('{"a":2}')
    wrapper.unmount()
  })

  it("keeps a short scalar in its one-line field", async () => {
    const wrapper = mountEditor(
      columnOf({ name: "name", type: { sql: "text", category: "string" } }),
      "Ada"
    )
    await flushPromises()

    const editor = editorElement()
    expect(editor.tagName).toBe("INPUT")
    expect(editor).toHaveProperty("value", "Ada")
    expect(document.body.querySelector('[data-testid="date-time-picker"]')).toBeNull()
    // A one-line field has no code text to draw larger: no size buttons here.
    expect(document.body.querySelector('[data-testid="grid-edit-text-smaller"]')).toBeNull()
    expect(document.body.querySelector('[data-testid="grid-edit-text-larger"]')).toBeNull()
    wrapper.unmount()
  })

  it("puts the date-time picker beside a timestamp, and saves the typed text as it stands", async () => {
    const wrapper = mountEditor(
      columnOf({
        name: "deadline",
        type: { sql: "timestamp with time zone", category: "datetime" },
      }),
      "2026-12-20T00:00:00+00:00"
    )
    await flushPromises()

    const editor = editorElement()
    expect(editor.tagName).toBe("INPUT")
    expect(editor).toHaveProperty("value", "2026-12-20T00:00:00+00:00")
    expect(document.body.querySelector('[data-testid="date-time-picker"]')).not.toBeNull()

    editor.value = "2026-12-25T00:00:00+00:00"
    editor.dispatchEvent(new Event("input", { bubbles: true }))
    document.body.querySelector<HTMLElement>('[data-testid="grid-edit-save"]')?.click()
    await flushPromises()

    expect(wrapper.findComponent(CellEditorDialog).emitted("save")).toEqual([
      ["2026-12-25T00:00:00+00:00"],
    ])
    wrapper.unmount()
  })

  it("puts the picker beside an empty text cell the page judged a moment", async () => {
    const wrapper = mountEditor(
      columnOf({ name: "seen_on", type: { sql: "text", category: "string" } }),
      null,
      "date"
    )
    await flushPromises()

    expect(document.body.querySelector('[data-testid="date-time-picker"]')).not.toBeNull()
    wrapper.unmount()
  })

  it("puts the picker beside a date and a time, and none beside an interval", async () => {
    for (const [sql, value] of [
      ["date", "2026-01-15"],
      ["time without time zone", "03:00:00"],
      ["timestamp without time zone", null],
    ] as const) {
      const wrapper = mountEditor(
        columnOf({ name: "moment", type: { sql, category: "datetime" } }),
        value
      )
      await flushPromises()
      expect(document.body.querySelector('[data-testid="date-time-picker"]')).not.toBeNull()
      wrapper.unmount()
      await flushPromises()
    }

    const wrapper = mountEditor(
      columnOf({ name: "duration", type: { sql: "interval", category: "datetime" } }),
      "11 months"
    )
    await flushPromises()
    expect(document.body.querySelector('[data-testid="date-time-picker"]')).toBeNull()
    wrapper.unmount()
  })
})
