import { ref } from "vue"

import { t } from "@/shared/i18n"

export type QuickChatIntent =
  | { kind: "open" }
  | { kind: "chat"; id: string }
  | { kind: "explain"; text: string }

// An entry point any application space can use without owning the window.
export const quickChatIntent = ref<{ id: number; request: QuickChatIntent } | null>(null)
export const deletedQuickChat = ref<string | null>(null)
let nextId = 0

export function openQuickChat(request: QuickChatIntent = { kind: "open" }) {
  quickChatIntent.value = { id: ++nextId, request }
}

export function forgetQuickChat(id: string) {
  deletedQuickChat.value = id
}

/**
 * The question asked about a selection: the ask, then the selection quoted.
 * The selection is not repeated on the first line — a short one read twice —
 * so the chat is named by `explainTitle` rather than by that line.
 */
export function explainRequest(text: string): string {
  return `${t("ai.quick.explain")}\n\n${quoteSelection(text)}`
}

const TITLE_CHARS = 60

/** What a chat opened on a selection is called in the history: the selection. */
export function explainTitle(text: string): string {
  const line = text.trim().replace(/\s+/g, " ")
  return line.length > TITLE_CHARS ? `${line.slice(0, TITLE_CHARS - 1).trimEnd()}…` : line
}

export function quoteSelection(text: string): string {
  return text.trim().slice(0, 8000).split("\n").map((line) => `> ${line}`).join("\n")
}

/** The quick window's own history, narrowed by its title filter (D557). */
export function filterQuickChats<T extends { title: string }>(chats: readonly T[], query: string): T[] {
  const wanted = query.trim().toLowerCase()
  return wanted ? chats.filter((chat) => chat.title.toLowerCase().includes(wanted)) : [...chats]
}

const HANDOFF_MESSAGES = 20
const HANDOFF_CHARS = 16_000

/**
 * A quick conversation as the first message of a new agent chat (D557): the
 * recent turns under an introduction, bounded as a quick request is (D158) —
 * the newest messages first, the oldest dropped until it fits.
 */
export function agentHandoffText(messages: readonly { role: string; content: string }[]): string {
  const lines = messages.slice(-HANDOFF_MESSAGES).map((message) =>
    `${message.role === "user" ? t("ai.quick.you") : t("ai.quick.assistant")}: ${message.content}`)
  while (lines.length > 1 && lines.join("\n\n").length > HANDOFF_CHARS) lines.shift()
  const intro = t("ai.quick.agent_intro")
  if (lines.length === 0) return intro
  const last = lines[lines.length - 1]
  if (last.length + intro.length + 2 > HANDOFF_CHARS) {
    lines[lines.length - 1] = last.slice(0, Math.max(0, HANDOFF_CHARS - intro.length - 2))
  }
  return `${intro}\n\n${lines.join("\n\n")}`
}
