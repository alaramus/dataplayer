import { describe, expect, it } from "vitest"

import { partOf, sectionOf } from "@/shared/ui"
import type { PageSection } from "@/shared/ui"

import { PREFERENCE_SECTIONS } from "./sections"

describe("what Preferences is made of", () => {
  it("names each section once, and each one says what it is for", () => {
    const ids = PREFERENCE_SECTIONS.map((section) => section.id)

    expect(new Set(ids).size).toBe(ids.length)
    expect(PREFERENCE_SECTIONS.every((section) => section.summary.length > 0)).toBe(true)
  })

  it("opens the first section for an address that names none, and the one it names", () => {
    expect(sectionOf(PREFERENCE_SECTIONS, undefined).id).toBe("general")
    expect(sectionOf(PREFERENCE_SECTIONS, "nothing-of-ours").id).toBe("general")
    expect(sectionOf(PREFERENCE_SECTIONS, "ssh-keys").id).toBe("ssh-keys")
    expect(sectionOf(PREFERENCE_SECTIONS, "ai").id).toBe("ai")
  })

  it("makes the AI agent one section whose parts are its settings, MCP access included", () => {
    const ai: PageSection = sectionOf(PREFERENCE_SECTIONS, "ai")

    expect(ai.children?.map((part) => part.id)).toEqual([
      "models",
      "confirmations",
      "mcp-access",
      "mcp-servers",
      "archive",
    ])
    expect(ai.children?.every((part) => part.title.length > 0)).toBe(true)
    // The reading voice stays in General, so no part offers it again.
    expect(ai.children?.some((part) => part.id === "voice")).toBe(false)
    expect(partOf(ai, undefined)).toBe("models")
    expect(partOf(ai, "mcp-access")).toBe("mcp-access")
    expect(partOf(ai, "nothing-of-ours")).toBe("models")
  })
})
