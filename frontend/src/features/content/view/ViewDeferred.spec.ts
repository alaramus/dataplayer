import { QueryClient, VueQueryPlugin } from "@tanstack/vue-query"
import { flushPromises, mount } from "@vue/test-utils"
import { Quasar } from "quasar"
import { ref } from "vue"
import { afterEach, describe, expect, it, vi } from "vitest"

import { ConnectorsService } from "@/client"

import ViewBlock from "./ViewBlock.vue"
import { VIEW_CONNECTOR } from "./view"
import type { ViewBlock as Block } from "./view"

vi.mock("@/shared/clipboard", () => ({ copyText: vi.fn().mockResolvedValue(undefined) }))

const definition: Block = {
  kind: "section",
  title: "Definition",
  collapsed: true,
  blocks: [],
  deferred: { node_id: "pg_dataplayer.routines.870", representation: "sql" },
}

function draw(block: Block, connectorId = "c1") {
  return mount(ViewBlock, {
    props: { block },
    global: {
      plugins: [
        Quasar,
        [VueQueryPlugin, { queryClient: new QueryClient({ defaultOptions: { queries: { retry: false } } }) }],
      ],
      provide: { [VIEW_CONNECTOR as symbol]: ref(connectorId) },
    },
  })
}

afterEach(() => {
  vi.restoreAllMocks()
})

describe("a section read when it is opened (D543)", () => {
  it("asks for nothing while shut and draws what it read once opened", async () => {
    const read = vi.spyOn(ConnectorsService, "readContent").mockResolvedValue({
      data: { kind: "sql", text: "CREATE OR REPLACE FUNCTION lower(text)", truncated: false },
    } as never)
    const wrapper = draw(definition)
    await flushPromises()
    expect(read).not.toHaveBeenCalled()

    const details = wrapper.get("details")
    ;(details.element as HTMLDetailsElement).open = true
    await details.trigger("toggle")
    await flushPromises()

    expect(read).toHaveBeenCalledTimes(1)
    expect(read.mock.calls[0]![0].body).toEqual({
      node_id: "pg_dataplayer.routines.870",
      representation: "sql",
    })
    expect(wrapper.get('[data-testid="view-deferred"]').text()).toContain("CREATE OR REPLACE FUNCTION lower(text)")
  })

  it("says what the source said when there is nothing to show", async () => {
    vi.spyOn(ConnectorsService, "readContent").mockResolvedValue({
      data: { kind: "sql", text: "", truncated: false, notice: "No definition for an aggregate." },
    } as never)
    const wrapper = draw({ ...definition, collapsed: false })
    await flushPromises()

    expect(wrapper.get('[data-testid="view-deferred"]').text()).toContain("No definition for an aggregate.")
  })

  it("says it failed rather than staying empty", async () => {
    vi.spyOn(ConnectorsService, "readContent").mockRejectedValue(new Error("gone"))
    const wrapper = draw({ ...definition, collapsed: false })
    await flushPromises()

    expect(wrapper.find('[data-testid="view-deferred-error"]').exists()).toBe(true)
  })
})
