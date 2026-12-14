import { describe, expect, it } from "vitest"

import type { UpdateState } from "@/client"

import { UPDATE_COMMAND, canStartUpdate, targetOf } from "./update"

function state(overrides: Partial<UpdateState> = {}): UpdateState {
  return {
    current_version: "1.2.3",
    place: "local",
    can_update: true,
    blocked_reason: null,
    latest_version: null,
    update_available: null,
    check_unavailable: false,
    ...overrides,
  }
}

describe("what the update screen may offer", () => {
  it("offers a press only where this installation may update and a newer version is known", () => {
    expect(canStartUpdate(state({ latest_version: "1.3.0", update_available: true }))).toBe(true)
    expect(targetOf(state({ latest_version: "1.3.0", update_available: true }))).toBe("1.3.0")
    // Not asked yet, up to date, and blocked places offer no press.
    expect(canStartUpdate(state())).toBe(false)
    expect(canStartUpdate(state({ latest_version: "1.2.3", update_available: false }))).toBe(false)
    expect(canStartUpdate(state({
      place: "internet", can_update: false, blocked_reason: "internet",
      latest_version: "1.3.0", update_available: true,
    }))).toBe(false)
    expect(canStartUpdate(state({
      place: "checkout", can_update: false, blocked_reason: "checkout",
      latest_version: "1.3.0", update_available: true,
    }))).toBe(false)
  })

  it("names the command an internet installation runs by hand", () => {
    expect(UPDATE_COMMAND).toBe("docker compose pull && docker compose up -d")
  })
})
