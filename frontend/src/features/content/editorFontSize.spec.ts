import { beforeEach, describe, expect, it } from "vitest"

import {
  DEFAULT_EDITOR_FONT_SIZE,
  MAX_EDITOR_FONT_SIZE,
  MIN_EDITOR_FONT_SIZE,
  clampEditorFontSize,
  editorLineHeight,
  largerEditorFontSize,
  loadEditorFontSize,
  saveEditorFontSize,
  smallerEditorFontSize,
} from "./editorFontSize"

describe("the file editor's text size", () => {
  beforeEach(() => localStorage.clear())

  it("steps by one and stops at both bounds", () => {
    expect(largerEditorFontSize(DEFAULT_EDITOR_FONT_SIZE)).toBe(DEFAULT_EDITOR_FONT_SIZE + 1)
    expect(smallerEditorFontSize(DEFAULT_EDITOR_FONT_SIZE)).toBe(DEFAULT_EDITOR_FONT_SIZE - 1)
    expect(largerEditorFontSize(MAX_EDITOR_FONT_SIZE)).toBe(MAX_EDITOR_FONT_SIZE)
    expect(smallerEditorFontSize(MIN_EDITOR_FONT_SIZE)).toBe(MIN_EDITOR_FONT_SIZE)
  })

  it("keeps a stored size inside the bounds and a line that fits it", () => {
    expect(clampEditorFontSize(4)).toBe(MIN_EDITOR_FONT_SIZE)
    expect(clampEditorFontSize(90)).toBe(MAX_EDITOR_FONT_SIZE)
    expect(clampEditorFontSize(Number.NaN)).toBe(DEFAULT_EDITOR_FONT_SIZE)
    expect(editorLineHeight(DEFAULT_EDITOR_FONT_SIZE)).toBe(20)
    expect(editorLineHeight(MAX_EDITOR_FONT_SIZE)).toBeGreaterThan(MAX_EDITOR_FONT_SIZE)
    expect(editorLineHeight(MIN_EDITOR_FONT_SIZE)).toBeGreaterThan(MIN_EDITOR_FONT_SIZE)
  })

  it("is the default until chosen, and survives what it cannot read", () => {
    expect(loadEditorFontSize()).toBe(DEFAULT_EDITOR_FONT_SIZE)
    saveEditorFontSize(17)
    expect(loadEditorFontSize()).toBe(17)
    saveEditorFontSize(500)
    expect(loadEditorFontSize()).toBe(MAX_EDITOR_FONT_SIZE)
    for (const key of Object.keys(localStorage)) localStorage.setItem(key, "{not json")
    expect(loadEditorFontSize()).toBe(DEFAULT_EDITOR_FONT_SIZE)
  })
})
