import { describe, expect, it } from "vitest"

import type { SettingState } from "@/client"

import {
  draftOf,
  editableGroups,
  fixedSettings,
  isChanged,
  pendingOf,
  readDraft,
  settingWords,
} from "./settings"

function setting(overrides: Partial<SettingState>): SettingState {
  return {
    name: "TRANSFER_MAX_ACTIVE",
    kind: "editable",
    group: "work",
    type: "integer",
    nullable: false,
    value: 3,
    is_set: true,
    source: "default",
    base_value: 3,
    applies: "now",
    waiting_for_restart: false,
    minimum: 1,
    maximum: 50,
    updated_at: null,
    updated_by: null,
    ...overrides,
  }
}

describe("the installation's settings as Administration lists them", () => {
  it("groups the editable ones in the section's order and leaves out empty groups", () => {
    const groups = editableGroups([
      setting({ name: "SMTP_HOST", group: "mail", type: "string" }),
      setting({ name: "TRANSFER_MAX_ACTIVE", group: "work" }),
      setting({ name: "ACCESS_TOKEN_EXPIRE_MINUTES", group: "accounts" }),
      setting({ name: "DOCKER_SOCKET", kind: "shown", group: null }),
    ])

    expect(groups.map((entry) => entry.group)).toEqual(["accounts", "mail", "work"])
    expect(groups.flatMap((entry) => entry.settings).map((state) => state.name)).not.toContain(
      "DOCKER_SOCKET"
    )
  })

  it("keeps what only .env changes apart", () => {
    const fixed = fixedSettings([
      setting({}),
      setting({ name: "DOCKER_SOCKET", kind: "shown", group: null }),
      setting({ name: "SECRET_KEY", kind: "hidden", group: null }),
    ])

    expect(fixed.map((state) => state.name)).toEqual(["DOCKER_SOCKET", "SECRET_KEY"])
  })
})

describe("what is typed into a setting's field", () => {
  it("reads a number within the bounds the server sent", () => {
    expect(readDraft(setting({}), " 7 ")).toEqual({ ok: true, value: 7 })
    expect(readDraft(setting({}), "0")).toEqual({ ok: false, problem: { kind: "minimum", bound: 1 } })
    expect(readDraft(setting({}), "51")).toEqual({ ok: false, problem: { kind: "maximum", bound: 50 } })
  })

  it("refuses words, fractions of a whole number and an empty number", () => {
    expect(readDraft(setting({}), "many")).toEqual({ ok: false, problem: { kind: "number" } })
    expect(readDraft(setting({}), "2.5")).toEqual({ ok: false, problem: { kind: "whole" } })
    expect(readDraft(setting({}), "")).toEqual({ ok: false, problem: { kind: "required" } })
    expect(readDraft(setting({ type: "number" }), "2.5")).toEqual({ ok: true, value: 2.5 })
  })

  it("sends an emptied text field as nothing when the setting may be empty", () => {
    const host = setting({ name: "SMTP_HOST", type: "string", nullable: true, value: "mail.example.com" })

    expect(readDraft(host, "  ")).toEqual({ ok: true, value: null })
    expect(readDraft(setting({ type: "string", nullable: false }), "")).toEqual({
      ok: false,
      problem: { kind: "required" },
    })
  })

  it("starts a secret's field empty and counts only a typed one as a change", () => {
    const password = setting({ name: "SMTP_PASSWORD", type: "secret", value: null, is_set: true })

    expect(draftOf(password)).toBe("")
    expect(isChanged(password, "")).toBe(false)
    expect(isChanged(password, "x")).toBe(true)
  })

  it("does not count spaces around the saved value as a change", () => {
    expect(isChanged(setting({}), " 3 ")).toBe(false)
    expect(isChanged(setting({}), "4")).toBe(true)
  })
})

describe("a setting's words", () => {
  it("are the dictionary's for a setting it knows", () => {
    expect(settingWords("SMTP_HOST").title).toBe("Mail server")
    expect(settingWords("SMTP_HOST").hint).not.toBe("")
  })

  it("are the setting's own name for one the dictionary does not know yet", () => {
    expect(settingWords("SOMETHING_NEW")).toEqual({ title: "SOMETHING_NEW", hint: "" })
  })
})

describe("what one Save sends", () => {
  const states = [
    setting({}),
    setting({ name: "MCP_CLIENT_ALLOW_PRIVATE", type: "boolean", value: false, minimum: null, maximum: null }),
    setting({ name: "SMTP_HOST", type: "string", nullable: true, value: "mail.example.com" }),
  ]

  it("is every changed row across the screens, and nothing a row only touched", () => {
    const pending = pendingOf(states, {
      TRANSFER_MAX_ACTIVE: "3",
      MCP_CLIENT_ALLOW_PRIVATE: true,
      SMTP_HOST: "",
    })

    expect(pending).toEqual({
      values: { MCP_CLIENT_ALLOW_PRIVATE: true, SMTP_HOST: null },
      count: 2,
      valid: true,
    })
  })

  it("cannot be sent while a changed row holds what the setting refuses", () => {
    const pending = pendingOf(states, { TRANSFER_MAX_ACTIVE: "0", MCP_CLIENT_ALLOW_PRIVATE: true })

    expect(pending.count).toBe(2)
    expect(pending.valid).toBe(false)
  })

  it("is nothing for a switch turned and turned back", () => {
    expect(pendingOf(states, { MCP_CLIENT_ALLOW_PRIVATE: false }).count).toBe(0)
  })
})
