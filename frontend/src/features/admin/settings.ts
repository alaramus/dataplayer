import type { SettingState } from "@/client"
import { i18n, t } from "@/shared/i18n"
import type { MessageKey } from "@/shared/i18n"

/** The groups in the order the section shows them (D548). */
export const SETTING_GROUPS = [
  "accounts",
  "mail",
  "storage",
  "work",
  "queries",
  "search",
  "connections",
  "agent",
] as const

export type SettingGroup = (typeof SETTING_GROUPS)[number]

/** The section's screens: a group each, then what only .env changes. */
export const SETTING_PARTS = [...SETTING_GROUPS, "fixed"] as const

export type SettingPart = (typeof SETTING_PARTS)[number]

/** The part an address names, read as one; the first when it is none of them. */
export function settingPartOf(id: string | undefined): SettingPart {
  return SETTING_PARTS.find((part) => part === id) ?? SETTING_PARTS[0]
}

export interface GroupOfSettings {
  group: SettingGroup
  settings: SettingState[]
}

/** The editable settings by group, in the server's order within each. */
export function editableGroups(states: readonly SettingState[]): GroupOfSettings[] {
  return SETTING_GROUPS.map((group) => ({
    group,
    settings: states.filter((state) => state.kind === "editable" && state.group === group),
  })).filter((entry) => entry.settings.length > 0)
}

/** What the server only shows: the compose-bound ones and the secrets. */
export function fixedSettings(states: readonly SettingState[]): SettingState[] {
  return states.filter((state) => state.kind !== "editable")
}

export type DraftProblem =
  | { kind: "number" }
  | { kind: "whole" }
  | { kind: "required" }
  | { kind: "minimum"; bound: number }
  | { kind: "maximum"; bound: number }

export type SettingValue = number | string | boolean | null

/** What a row holds while it is being changed: text, or a switch's position. */
export type Draft = string | boolean

export type DraftReading =
  | { ok: true; value: SettingValue }
  | { ok: false; problem: DraftProblem }

/**
 * What was typed, as the value the server is sent; the bounds it was given are
 * checked here only so the field can say so before a round trip.
 */
export function readDraft(state: SettingState, text: string): DraftReading {
  const trimmed = text.trim()
  if (state.type === "integer" || state.type === "number") {
    if (trimmed === "") return { ok: false, problem: { kind: "required" } }
    const value = Number(trimmed)
    if (!Number.isFinite(value)) return { ok: false, problem: { kind: "number" } }
    if (state.type === "integer" && !Number.isInteger(value)) {
      return { ok: false, problem: { kind: "whole" } }
    }
    if (state.minimum !== null && value < state.minimum) {
      return { ok: false, problem: { kind: "minimum", bound: state.minimum } }
    }
    if (state.maximum !== null && value > state.maximum) {
      return { ok: false, problem: { kind: "maximum", bound: state.maximum } }
    }
    return { ok: true, value }
  }
  if (trimmed === "") {
    return state.nullable ? { ok: true, value: null } : { ok: false, problem: { kind: "required" } }
  }
  return { ok: true, value: state.type === "secret" ? text : trimmed }
}

/** The value as the field starts out: a secret's field starts empty. */
export function draftOf(state: SettingState): string {
  if (state.type === "secret" || state.value === null) return ""
  return String(state.value)
}

/** Whether the field holds something other than what is saved. */
export function isChanged(state: SettingState, text: string): boolean {
  if (state.type === "secret") return text !== ""
  return text.trim() !== draftOf(state)
}

/**
 * A setting's title and hint. The server names the settings, so the key is
 * built from a string; one listed before its words are written shows its own
 * name rather than a dictionary path.
 */
export function settingWords(name: string): { title: string; hint: string } {
  const title = `admin.settings.names.${name}` as MessageKey
  const hint = `admin.settings.hints.${name}` as MessageKey
  return {
    title: i18n.global.te(title, "en") ? t(title) : name,
    hint: i18n.global.te(hint, "en") ? t(hint) : "",
  }
}

/** A row's draft read as the value to send; a switch's position is one already. */
export function readAny(state: SettingState, draft: Draft): DraftReading {
  return typeof draft === "boolean" ? { ok: true, value: draft } : readDraft(state, draft)
}

/** Whether a row's draft differs from what the server holds. */
export function draftChanged(state: SettingState, draft: Draft): boolean {
  return typeof draft === "boolean" ? draft !== (state.value === true) : isChanged(state, draft)
}

export interface Pending {
  /** What one Save sends: every changed row, by its setting's name. */
  values: Record<string, SettingValue>
  count: number
  /** False while any changed row holds what it cannot send. */
  valid: boolean
}

/** Every changed row across the section's screens, as one save. */
export function pendingOf(states: readonly SettingState[], drafts: Readonly<Record<string, Draft>>): Pending {
  const values: Record<string, SettingValue> = {}
  let count = 0
  let valid = true
  for (const state of states) {
    const draft = drafts[state.name]
    if (draft === undefined || !draftChanged(state, draft)) continue
    count += 1
    const reading = readAny(state, draft)
    if (reading.ok) values[state.name] = reading.value
    else valid = false
  }
  return { values, count, valid }
}
