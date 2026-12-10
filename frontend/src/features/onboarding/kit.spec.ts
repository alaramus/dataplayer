import { QueryClient } from "@tanstack/vue-query"
import { afterEach, describe, expect, it, vi } from "vitest"

import { ConnectorsService } from "@/client"

import { tourKit } from "./kit"

/** One listed connection, as the few fields the tour reads it by. */
function listed(name: string, enabled: boolean) {
  return {
    id: name,
    name,
    adapter_type: "file",
    access: "own",
    enabled,
    config: { path: "/" },
  }
}

function given(rows: ReturnType<typeof listed>[]) {
  vi.spyOn(ConnectorsService, "readConnectors").mockResolvedValue({
    data: { data: rows, count: rows.length },
  } as never)
  return vi.spyOn(ConnectorsService, "createConnector").mockImplementation(async ({ body }) => ({
    data: { id: "made", name: body.name },
  }) as never)
}

describe("the folder the pipeline tour writes into", () => {
  afterEach(() => vi.restoreAllMocks())

  it("is the person's switched-on folder, not a switched-off one listed first", async () => {
    const creating = given([listed("off", false), listed("on", true)])
    await expect(tourKit(new QueryClient()).ensureFolder()).resolves.toEqual({ id: "on", name: "on" })
    expect(creating).not.toHaveBeenCalled()
  })

  it("is made where the only folder there is switched off", async () => {
    const creating = given([listed("off", false)])
    const made = await tourKit(new QueryClient()).ensureFolder()
    expect(creating).toHaveBeenCalledOnce()
    expect(made.id).toBe("made")
    expect(made.name).not.toBe("off")
  })
})
