import { describe, expect, it } from "vitest"

import { firstAdminErrors, newPasswordErrors, requiredCredentialErrors } from "./validation"

describe("required sign-in credentials", () => {
  it("identifies both missing fields", () => {
    expect(requiredCredentialErrors("", "")).toEqual({
      username: "Email is required", password: "Password is required",
    })
  })

  it("rejects whitespace-only email without trimming a password", () => {
    expect(requiredCredentialErrors("  ", " ")).toEqual({
      username: "Email is required", password: "",
    })
  })

  it("leaves credential validity to sign-in once both fields are present", () => {
    expect(requiredCredentialErrors("person@example.com", "password")).toEqual({
      username: "", password: "",
    })
  })
})

describe("a password being chosen", () => {
  it("wants it long enough and typed the same twice", () => {
    expect(newPasswordErrors("short", "short").password).toBeTruthy()
    expect(newPasswordErrors("long-enough", "long-enougH").repeat).toBeTruthy()
    expect(newPasswordErrors("long-enough", "long-enough")).toEqual({ password: "", repeat: "" })
  })
})

describe("the first administrator's form", () => {
  it("wants the code, an email and a password typed twice", () => {
    expect(firstAdminErrors(" ", "", "short", "other")).toEqual({
      code: "Enter the setup code from the server's log",
      email: "Email is required",
      password: "At least 8 characters",
      repeat: "The two passwords differ",
    })
  })

  it("has nothing to say once all of them are there", () => {
    expect(firstAdminErrors("ABCD-EFGH-JKLM", "a@example.com", "long-enough", "long-enough")).toEqual({
      code: "", email: "", password: "", repeat: "",
    })
  })
})
