import { beforeEach, describe, expect, it } from "vitest"

import { DEFAULT_EDITOR_FONT_SIZE, loadEditorFontSize, saveEditorFontSize } from "./editorFontSize"
import { useEditorFontSize } from "./useEditorFontSize"

beforeEach(() => {
  localStorage.clear()
})

describe("the shared editor text size", () => {
  it("is one size for every editor that asks, and keeps the choice", () => {
    const first = useEditorFontSize()
    const second = useEditorFontSize()

    expect(first.editorFontSize.value).toBe(DEFAULT_EDITOR_FONT_SIZE)
    first.largerText()
    expect(second.editorFontSize.value).toBe(DEFAULT_EDITOR_FONT_SIZE + 1)
    expect(loadEditorFontSize()).toBe(DEFAULT_EDITOR_FONT_SIZE + 1)

    second.smallerText()
    second.smallerText()
    expect(first.editorFontSize.value).toBe(DEFAULT_EDITOR_FONT_SIZE - 1)
    expect(loadEditorFontSize()).toBe(DEFAULT_EDITOR_FONT_SIZE - 1)
  })

  it("starts from the saved size when an editor is opened after it was saved", () => {
    saveEditorFontSize(20)

    const opened = useEditorFontSize()
    expect(opened.editorFontSize.value).toBe(20)
  })
})
