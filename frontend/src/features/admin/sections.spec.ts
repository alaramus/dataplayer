import { describe, expect, it } from "vitest"

import { partOf, sectionOf } from "@/shared/ui"
import type { PageSection } from "@/shared/ui"

import { ADMIN_SECTIONS } from "./sections"

describe("what administering this installation is made of", () => {
  it("offers accounts first", () => {
    // The order is the order of the list, and accounts are where an
    // installation starts being administered.
    expect(ADMIN_SECTIONS[0]?.id).toBe("users")
  })

  it("names each section once, and each one says what it is for", () => {
    const ids = ADMIN_SECTIONS.map((section) => section.id)

    expect(new Set(ids).size).toBe(ids.length)
    expect(ADMIN_SECTIONS.every((section) => section.summary.length > 0)).toBe(true)
  })

  it("opens the first section for an address that names none", () => {
    // `/admin` is what the header button goes to, and an empty screen would be
    // a page that says nothing until something else is clicked.
    expect(sectionOf(ADMIN_SECTIONS, undefined).id).toBe("users")
    expect(sectionOf(ADMIN_SECTIONS, "").id).toBe("users")
    expect(sectionOf(ADMIN_SECTIONS, "nothing-of-ours").id).toBe("users")
  })

  it("opens the section an address names", () => {
    expect(sectionOf(ADMIN_SECTIONS, "users").id).toBe("users")
    expect(sectionOf(ADMIN_SECTIONS, "settings").id).toBe("settings")
    expect(sectionOf(ADMIN_SECTIONS, "update").id).toBe("update")
  })

  it("puts the update beside the settings, at the same level", () => {
    const ids = ADMIN_SECTIONS.map((section) => section.id)

    expect(ids).toEqual(["users", "settings", "update"])
  })

  it("splits settings into a screen per group and opens the first for an address that names none", () => {
    const settings: PageSection = sectionOf(ADMIN_SECTIONS, "settings")
    const parts = (settings.children ?? []).map((part) => part.id)

    expect(parts[0]).toBe("accounts")
    expect(parts.at(-1)).toBe("fixed")
    // The update is its own section (D553), not a screen among the settings.
    expect(parts).not.toContain("update")
    expect(partOf(settings, undefined)).toBe("accounts")
    expect(partOf(settings, "mail")).toBe("mail")
    expect(partOf(settings, "nothing-of-ours")).toBe("accounts")
  })

  it("gives a section without parts none", () => {
    expect(partOf(sectionOf(ADMIN_SECTIONS, "users"), "mail")).toBeUndefined()
  })
})
