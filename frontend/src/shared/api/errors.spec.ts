import { AxiosError, AxiosHeaders } from "axios"
import { describe, expect, it } from "vitest"

import { applyLanguage } from "@/shared/i18n"

import { costQuestionOf, fieldErrorsFrom, messageOf } from "./errors"

function axiosError(status: number, data: unknown): AxiosError {
  const error = new AxiosError("Request failed")
  error.response = {
    status,
    statusText: "",
    headers: {},
    config: { headers: new AxiosHeaders() },
    data,
  }
  return error
}

describe("messageOf", () => {
  // D225: the code is worded here, in the reader's language.
  it("words a coded refusal in the language being read", async () => {
    const cause = axiosError(404, {
      detail: { code: "users.not_found", params: {}, message: "User not found" },
    })

    expect(messageOf(cause, "fallback")).toBe("User not found")
    await applyLanguage("ru")
    try {
      expect(messageOf(cause, "fallback")).toBe("Пользователь не найден")
    } finally {
      await applyLanguage("en")
      localStorage.clear()
    }
  })

  it("reads the message the backend put in detail", () => {
    const cause = axiosError(400, { detail: { kind: "conflict", message: "Name is taken" } })

    expect(messageOf(cause, "fallback")).toBe("Name is taken")
  })

  // FastAPI answers a validation failure with a list, not an object.
  it("reads the first message of a validation list", () => {
    const cause = axiosError(422, { detail: [{ loc: ["body"], msg: "too large", type: "value" }] })

    expect(messageOf(cause, "fallback")).toBe("too large")
  })

  // What a route refuses with when the reason is a sentence rather than a
  // field or an adapter failure, which is how the console says why a run was
  // not started.
  it("reads a detail that is a sentence on its own", () => {
    const cause = axiosError(409, { detail: "Writing is not unlocked on this connection" })

    expect(messageOf(cause, "fallback")).toBe("Writing is not unlocked on this connection")
  })

  it("falls back when the response carries no usable detail", () => {
    expect(messageOf(axiosError(500, {}), "fallback")).toBe("fallback")
    expect(messageOf(axiosError(500, { detail: "   " }), "fallback")).toBe("fallback")
  })

  it("falls back for anything that is not an axios error", () => {
    expect(messageOf(new Error("boom"), "fallback")).toBe("fallback")
    expect(messageOf(null, "fallback")).toBe("fallback")
  })
})

describe("fieldErrorsFrom", () => {
  it("returns the list from a 422", () => {
    const detail = [{ loc: ["body", "options", "host"], msg: "required", type: "missing" }]

    expect(fieldErrorsFrom(axiosError(422, { detail }))).toEqual(detail)
  })

  // A 400 carrying a list is not a field-level failure; treating it as one
  // would silently swallow the message instead of showing it.
  it("returns null for any other status", () => {
    expect(fieldErrorsFrom(axiosError(400, { detail: [] }))).toBeNull()
  })

  it("returns null when a 422 carries an object rather than a list", () => {
    expect(fieldErrorsFrom(axiosError(422, { detail: { message: "no" } }))).toBeNull()
  })
})

describe("costQuestionOf", () => {
  it("reads a source's question about money and the bytes to accept", () => {
    const asked = axiosError(409, {
      detail: { message: "Downloading every row would read 2 GB.", error_kind: "cost", spend_bytes: 2048 },
    })
    expect(costQuestionOf(asked)).toEqual({ message: "Downloading every row would read 2 GB.", bytes: 2048 })
  })

  it("is null for any other refusal", () => {
    expect(costQuestionOf(axiosError(409, { detail: { message: "taken", error_kind: "conflict" } }))).toBeNull()
    expect(costQuestionOf(axiosError(422, { detail: { error_kind: "cost", spend_bytes: 1 } }))).toBeNull()
    expect(costQuestionOf(new Error("offline"))).toBeNull()
  })
})
