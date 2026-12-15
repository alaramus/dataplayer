import { effectScope } from "vue"
import { describe, expect, it, vi } from "vitest"

import { isStoreRequestEvent, useStoreRequestEvents, wordingOf } from "./storeRequestEvents"
import type { StoreRequestEvent } from "./storeRequestEvents"

const stopListening = vi.fn()
const subscribe = vi.fn(() => stopListening)

vi.mock("@/shared/realtime/client", () => ({ realtime: () => ({ subscribe }) }))
vi.mock("@tanstack/vue-query", () => ({
  useQueryClient: () => ({ invalidateQueries: () => Promise.resolve() }),
}))

const asked: StoreRequestEvent = {
  kind: "asked",
  request_id: "r1",
  person: "ivan@example.com",
}

describe("what an event says", () => {
  it("names who is waiting for the store", () => {
    expect(wordingOf(asked)).toBe("ivan@example.com asks for the metrics store to be set up")
  })

  it("says a refusal without a reason", () => {
    // D61: the reason is a conversation between people, not a field in a form,
    // so there is none to word.
    expect(wordingOf({ ...asked, kind: "answered", outcome: "declined" })).toBe(
      "ivan@example.com declined to set up the metrics store"
    )
  })
})

describe("what arrives on the socket", () => {
  it("is taken only when it has the shape of an event", () => {
    expect(isStoreRequestEvent(asked)).toBe(true)
    expect(isStoreRequestEvent({ kind: "asked" })).toBe(false)
    expect(isStoreRequestEvent(null)).toBe(false)
    expect(isStoreRequestEvent("asked")).toBe(false)
  })
})

describe("listening for one", () => {
  it("stops with the screen that asked", () => {
    const scope = effectScope()
    scope.run(() => {
      useStoreRequestEvents({ onAsked: () => {}, onAnswered: () => {} })
    })
    expect(stopListening).not.toHaveBeenCalled()

    scope.stop()

    expect(stopListening).toHaveBeenCalledTimes(1)
  })
})
