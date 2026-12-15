import { describe, expect, it, vi } from "vitest"

import type { HostRestarts, StoreRequestPublic } from "@/client"
import { restartItem, storeRequestItem } from "./attention"

const crashing: HostRestarts = {
  agent_id: "agent-1",
  agent_name: "office",
  host: "crash-probe",
  count: 27,
  first_at: "2026-09-13T11:25:00Z",
  last_at: "2026-09-13T11:40:00Z",
  cause: "agent",
}

describe("a host that keeps restarting", () => {
  it("is named by its host and counted over the server's window", () => {
    const item = restartItem(crashing, 900, () => {})

    expect(item.title).toBe("crash-probe keeps restarting")
    expect(item.detail).toBe("The agent office started again 27 times in the last 15 minutes; its log says why.")
    expect(item.at).toBe(Date.parse("2026-09-13T11:40:00Z"))
  })

  it("says the host itself booted when its boot changed with the agent", () => {
    const detail = restartItem({ ...crashing, cause: "host" }, 900, () => {}).detail

    expect(detail).toBe("The host booted 27 times in the last 15 minutes, by what office reports.")
  })

  it("opens the dashboards and cannot be waved away while it goes on", () => {
    const open = vi.fn()
    const item = restartItem(crashing, 900, open)

    item.action?.run()

    expect(open).toHaveBeenCalled()
    expect(item.dismiss).toBeNull()
    expect(item.tone).toBe("warning")
  })
})

const waiting: StoreRequestPublic = {
  id: "request-1",
  requester_id: "user-1",
  requester_email: "ivan@example.com",
  requester_name: null,
  state: "pending",
  created_at: "2026-12-15T10:00:00Z",
  answered_at: null,
}

describe("somebody waiting for the metrics store", () => {
  it("names who asked and what is missing", () => {
    const item = storeRequestItem(waiting, () => {})

    expect(item.title).toBe("ivan@example.com asks for the metrics store to be set up")
    expect(item.detail).toBe("Dashboards have no metrics store yet")
    expect(item.at).toBe(Date.parse("2026-12-15T10:00:00Z"))
  })

  it("names the person by their name when they have one", () => {
    const item = storeRequestItem({ ...waiting, requester_name: "Ivan" }, () => {})

    expect(item.title).toBe("Ivan asks for the metrics store to be set up")
  })

  it("opens the dashboards and cannot be waved away while it waits", () => {
    const open = vi.fn()
    const item = storeRequestItem(waiting, open)

    item.action?.run()

    expect(open).toHaveBeenCalled()
    expect(item.dismiss).toBeNull()
    expect(item.id).toBe("store-request:request-1")
  })
})
