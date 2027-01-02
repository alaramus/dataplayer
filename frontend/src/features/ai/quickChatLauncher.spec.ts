import { describe, expect, it } from "vitest"

import {
  agentHandoffText,
  explainRequest,
  explainTitle,
  filterQuickChats,
  openQuickChat,
  quickChatIntent,
  quoteSelection,
} from "./quickChatLauncher"

describe("quick chat opening", () => {
  it("delivers a fresh intent on every opening", () => {
    openQuickChat()
    const first = quickChatIntent.value?.id
    openQuickChat({ kind: "explain", text: "selected text" })
    expect(quickChatIntent.value?.id).not.toBe(first)
    expect(quickChatIntent.value?.request).toEqual({ kind: "explain", text: "selected text" })
    openQuickChat({ kind: "chat", id: "saved-chat" })
    expect(quickChatIntent.value?.request).toEqual({ kind: "chat", id: "saved-chat" })
  })

  it("quotes selected lines in the immediate explanation request, once", () => {
    expect(quoteSelection("one\ntwo")).toBe("> one\n> two")
    expect(explainRequest("one\ntwo")).toBe("Explain in more detail:\n\n> one\n> two")
    // A short selection was the whole first line and the quote again.
    expect(explainRequest("MVCC").match(/MVCC/g)).toHaveLength(1)
  })

  it("names the chat by the selection, on one line and cut short", () => {
    expect(explainTitle("  one\n two ")).toBe("one two")
    const long = "x".repeat(100)
    expect(explainTitle(long)).toHaveLength(60)
    expect(explainTitle(long).endsWith("…")).toBe(true)
  })

  it("narrows the window's history by title, and keeps every chat for a blank filter", () => {
    const chats = [{ title: "Postgres backup" }, { title: "MVCC, again" }, { title: "postgres tuning" }]
    expect(filterQuickChats(chats, "  POSTGRES ")).toEqual([chats[0], chats[2]])
    expect(filterQuickChats(chats, "")).toEqual(chats)
    expect(filterQuickChats(chats, "sqlite")).toEqual([])
  })

  it("hands a quick conversation to the agent as its recent turns under an introduction", () => {
    const text = agentHandoffText([
      { role: "user", content: "What is MVCC?" },
      { role: "assistant", content: "A concurrency scheme." },
      { role: "user", content: "And its snapshots?" },
    ])
    expect(text).toBe([
      "Continue this conversation with the agent. Here is the conversation so far:",
      "",
      "You: What is MVCC?",
      "",
      "Assistant: A concurrency scheme.",
      "",
      "You: And its snapshots?",
    ].join("\n"))
    expect(agentHandoffText([])).toBe("Continue this conversation with the agent. Here is the conversation so far:")
  })

  it("bounds the handoff to the newest turns that fit, dropping the oldest first", () => {
    const many = Array.from({ length: 25 }, (_, index) => ({ role: "user", content: `turn ${index}` }))
    const text = agentHandoffText(many)
    expect(text).not.toContain("turn 4")
    expect(text).toContain("turn 24")
    expect(text).toContain("turn 5")

    const huge = agentHandoffText([
      { role: "user", content: "first" },
      { role: "assistant", content: "x".repeat(100_000) },
    ])
    expect(huge.length).toBeLessThanOrEqual(16_000)
    expect(huge).not.toContain("first")
    expect(huge).toContain("x".repeat(100))
  })

})
