import { EditorState } from "@codemirror/state"
import { describe, expect, it } from "vitest"

import { lineBreakOf } from "./lineBreaks"

function edited(text: string, at: number, insert: string): string {
  const lineBreak = lineBreakOf(text)
  const state = EditorState.create({
    doc: text,
    extensions: lineBreak === undefined ? [] : EditorState.lineSeparator.of(lineBreak),
  })
  return state.update({ changes: { from: at, insert } }).state.sliceDoc()
}

describe("a text's own line break", () => {
  it("is named only where it is Windows'", () => {
    expect(lineBreakOf('{\r\n  "a": 1\r\n}\r\n')).toBe("\r\n")
    expect(lineBreakOf('{\n  "a": 1\n}\n')).toBeUndefined()
    expect(lineBreakOf("one line")).toBeUndefined()
  })

  it("keeps a Windows file as it was read through an edit taken back", () => {
    const text = '{\r\n  "name": "Ann"\r\n}\r\n'
    const typed = edited(text, 3, " ")
    expect(typed).toBe('{\r\n   "name": "Ann"\r\n}\r\n')
    const lineBreak = lineBreakOf(typed)
    const back = EditorState.create({
      doc: typed,
      extensions: lineBreak === undefined ? [] : EditorState.lineSeparator.of(lineBreak),
    }).update({ changes: { from: 3, to: 4 } }).state.sliceDoc()
    expect(back).toBe(text)
  })
})
