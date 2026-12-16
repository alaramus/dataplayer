import { flushPromises, mount } from "@vue/test-utils"
import { Quasar } from "quasar"
import { beforeEach, describe, expect, it, vi } from "vitest"

import type { ColumnType } from "@/client"
import { saveEditorFontSize } from "@/features/content/editorFontSize"
import { withWindowHost } from "@/shared/testing/windows"

import CellValueDialog from "./CellValueDialog.vue"

// CodeMirror itself is a browser editor (the cell editor's spec stubs it the
// same way): what is under test here is which surface the value opened in,
// and what it was given.
const CodeEditorStub = {
  props: {
    modelValue: { type: String, required: true },
    filename: { type: String, required: true },
    languageHint: { type: String, default: null },
    validation: { type: String, default: null },
    readonly: { type: Boolean, default: false },
    wrap: { type: Boolean, default: false },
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

beforeEach(() => {
  localStorage.clear()
})

function mountViewer(columnType: ColumnType, value: string, columnName = "payload") {
  vi.spyOn(window, "scrollTo").mockImplementation(() => undefined)
  const writeText = vi.spyOn(navigator.clipboard, "writeText").mockResolvedValue()
  const wrapper = mount(
    withWindowHost(CellValueDialog, {
      modelValue: true,
      columnName,
      columnType,
      value,
    }),
    {
      global: {
        plugins: [Quasar],
        stubs: { CodeEditor: CodeEditorStub },
      },
      attachTo: document.body,
    }
  )
  return { wrapper, writeText }
}

async function copyShown(): Promise<void> {
  document.body.querySelector<HTMLElement>('[data-testid="grid-viewer-copy"]')?.click()
  await flushPromises()
}

describe("the full cell viewer", () => {
  it("shows a JSON value laid out in the read-only code editor, and copies it as shown", async () => {
    // The reader's saved editor size (D48) is the one this viewer opens at.
    saveEditorFontSize(20)
    const { wrapper, writeText } = mountViewer(
      { sql: "jsonb", category: "json" },
      '{"description":"the complete value"}'
    )
    await flushPromises()

    const editor = document.body.querySelector<HTMLTextAreaElement>(
      '[data-testid="grid-viewer-value"]'
    )
    expect(editor).not.toBeNull()
    expect(editor?.tagName).toBe("TEXTAREA")
    expect(editor?.getAttribute("data-filename")).toBe("payload.json")
    expect(editor?.getAttribute("data-language-hint")).toBe("json")
    expect(editor?.getAttribute("data-validation")).toBe("json")
    expect(editor?.getAttribute("data-font-size")).toBe("20")
    expect(editor?.readOnly).toBe(true)
    // A one-line value arrives laid out over lines, ready to read.
    expect(editor?.value).toBe('{\n  "description": "the complete value"\n}')

    document.body.querySelector<HTMLElement>('[data-testid="grid-viewer-text-smaller"]')?.click()
    await flushPromises()
    expect(editor?.getAttribute("data-font-size")).toBe("19")

    await copyShown()
    expect(writeText).toHaveBeenCalledWith('{\n  "description": "the complete value"\n}')
    wrapper.unmount()
  })

  it("lays out a Parquet list, which arrives as category json in one compact line", async () => {
    const { wrapper } = mountViewer(
      { sql: "list<element: string>", category: "json" },
      '["south","coast"]',
      "tags"
    )
    await flushPromises()

    const editor = document.body.querySelector<HTMLTextAreaElement>(
      '[data-testid="grid-viewer-value"]'
    )
    expect(editor?.value).toBe('[\n  "south",\n  "coast"\n]')
    expect(editor?.getAttribute("data-filename")).toBe("tags.json")
    wrapper.unmount()
  })

  it("keeps a value that is not JSON as plain preformatted text, copied as it stands", async () => {
    const value = "x".repeat(121)
    const { wrapper, writeText } = mountViewer({ sql: "text", category: "string" }, value)
    await flushPromises()

    // The same surface under the same testid, drawn as plain preformatted text.
    const shown = document.body.querySelector<HTMLElement>('[data-testid="grid-viewer-value"]')
    expect(shown?.tagName).toBe("PRE")
    expect(document.body.textContent).toContain(value)

    await copyShown()
    expect(writeText).toHaveBeenCalledWith(value)
    wrapper.unmount()
  })

  it("draws plain text, binary included, at the reader's size and steps it", async () => {
    const { wrapper } = mountViewer(
      { sql: "bytea", category: "binary" },
      "\\xdeadbeef",
      "blob"
    )
    await flushPromises()

    const shown = () =>
      document.body.querySelector<HTMLElement>('[data-testid="grid-viewer-value"]')
    expect(shown()?.tagName).toBe("PRE")
    expect(shown()?.style.fontSize).toBe("13px")
    expect(shown()?.style.lineHeight).toBe("20px")

    document.body.querySelector<HTMLElement>('[data-testid="grid-viewer-text-larger"]')?.click()
    await flushPromises()
    expect(shown()?.style.fontSize).toBe("14px")

    document.body.querySelector<HTMLElement>('[data-testid="grid-viewer-text-smaller"]')?.click()
    await flushPromises()
    expect(shown()?.style.fontSize).toBe("13px")
    wrapper.unmount()
  })
})
