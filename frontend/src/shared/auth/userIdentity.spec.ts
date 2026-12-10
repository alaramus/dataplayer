import { describe, expect, it } from "vitest"

import type { UserPublic } from "@/client"
import { t } from "@/shared/i18n"

import { displayNameOf, roleWordOf } from "./userIdentity"

const user: UserPublic = {
  id: "0a1b2c3d-0000-0000-0000-000000000001",
  email: "ada@example.com",
  full_name: "Ada Lovelace",
  is_active: true,
  is_superuser: false,
}

describe("displayNameOf", () => {
  it("trims the name the account carries", () => {
    expect(displayNameOf(user)).toBe("Ada Lovelace")
    expect(displayNameOf({ ...user, full_name: "  Ada Lovelace  " })).toBe("Ada Lovelace")
  })

  it("says nothing where the account carries no name", () => {
    expect(displayNameOf({ ...user, full_name: null })).toBeUndefined()
    expect(displayNameOf({ ...user, full_name: "   " })).toBeUndefined()
    expect(displayNameOf({ ...user, full_name: undefined })).toBeUndefined()
    expect(displayNameOf(undefined)).toBeUndefined()
  })
})

describe("roleWordOf", () => {
  it("names the administrator before the superuser they also are", () => {
    expect(roleWordOf({ ...user, is_admin: true, is_superuser: true })).toBe(
      t("kit.layout.role_administrator")
    )
  })

  it("names the superuser, and plainly the user", () => {
    expect(roleWordOf({ ...user, is_superuser: true })).toBe(t("kit.layout.role_superuser"))
    expect(roleWordOf(user)).toBe(t("kit.layout.role_user"))
    expect(roleWordOf({ ...user, is_admin: undefined, is_superuser: undefined })).toBe(
      t("kit.layout.role_user")
    )
  })
})
