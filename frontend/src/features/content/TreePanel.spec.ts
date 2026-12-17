import { QueryClient, VueQueryPlugin } from "@tanstack/vue-query"
import { flushPromises, mount } from "@vue/test-utils"
import { Quasar } from "quasar"
import { defineComponent } from "vue"
import { beforeEach, describe, expect, it, vi } from "vitest"

import { ConnectorsService } from "@/client"
import { createReloadRegistry, provideReloadRegistry } from "@/features/workspace/reloadable"
import { workspaceActionsKey } from "@/features/workspace/state"

import TreePanel from "./TreePanel.vue"

const openRows = vi.fn()
const openRepresentation = vi.fn()
let registry = createReloadRegistry()

const Host = defineComponent({
  components: { TreePanel },
  props: { panel: { type: Object, required: true } },
  setup() {
    provideReloadRegistry(registry)
  },
  template: `<TreePanel v-bind="panel" />`,
})

function mountPanel(overrides: Record<string, unknown> = {}) {
  return mount(Host, {
    props: {
      panel: {
        panelId: "content:c1:container:tree",
        connectorId: "c1",
        nodeId: "container",
        title: "container",
        connectorName: "docker",
        adapterType: "docker",
        ...overrides,
      },
    },
    global: {
      plugins: [
        Quasar,
        [
          VueQueryPlugin,
          {
            queryClient: new QueryClient({
              defaultOptions: { queries: { retry: false, gcTime: 0 } },
            }),
          },
        ],
      ],
      provide: {
        [workspaceActionsKey as symbol]: { openRows, openRepresentation },
      },
    },
  })
}

function treeAnswer() {
  return {
    data: {
      kind: "json",
      value: {
        kind: "object",
        entries: [{ name: "Id", value: { kind: "string", value: "abc" } }],
      },
    },
  } as never
}

function line(wrapper: ReturnType<typeof mountPanel>) {
  return wrapper.get('[data-testid="tree-body"] .json-node__line').element as HTMLElement
}

beforeEach(() => {
  vi.restoreAllMocks()
  localStorage.clear()
  openRows.mockReset()
  openRepresentation.mockReset()
  registry = createReloadRegistry()
})

describe("a source's JSON tree", () => {
  it("draws its text larger and smaller from its head, at the shared editor size", async () => {
    const read = vi.spyOn(ConnectorsService, "readContent").mockResolvedValue(treeAnswer())

    const wrapper = mountPanel()
    await flushPromises()

    expect(read).toHaveBeenCalledWith(
      expect.objectContaining({
        body: { node_id: "container", representation: "tree" },
      })
    )
    expect(line(wrapper).style.fontSize).toBe("13px")
    // The text size leads the commands, behind it the panel's own, with a
    // rule drawn by the group on its right (D48).
    const order = wrapper.findAll("[data-testid]").map((node) => node.attributes("data-testid"))
    expect(order.indexOf("tree-text-smaller")).toBeLessThan(order.indexOf("tree-text-larger"))
    expect(wrapper.findAll(".app-toolbar-rule")).toHaveLength(1)

    await wrapper.get('[data-testid="tree-text-larger"]').trigger("click")
    expect(line(wrapper).style.fontSize).toBe("14px")
    await wrapper.get('[data-testid="tree-text-smaller"]').trigger("click")
    await wrapper.get('[data-testid="tree-text-smaller"]').trigger("click")
    expect(line(wrapper).style.fontSize).toBe("12px")
    expect(line(wrapper).style.lineHeight).toBe("18px")
    wrapper.unmount()

    const reopened = mountPanel()
    await flushPromises()
    expect(line(reopened).style.fontSize).toBe("12px")
    reopened.unmount()
  })

  it("puts another reading of the node after the text size, a rule before each group", async () => {
    vi.spyOn(ConnectorsService, "readContent").mockResolvedValue(treeAnswer())

    const wrapper = mountPanel({ sourceTitle: "View as text", tableTitle: "View as table" })
    await flushPromises()

    const order = wrapper.findAll("[data-testid]").map((node) => node.attributes("data-testid"))
    expect(order.indexOf("tree-text-larger")).toBeLessThan(order.indexOf("tree-view-source"))
    expect(order.indexOf("tree-view-source")).toBeLessThan(order.indexOf("tree-view-table"))
    expect(wrapper.findAll(".app-toolbar-rule")).toHaveLength(2)

    await wrapper.get('[data-testid="tree-view-source"]').trigger("click")
    expect(openRepresentation).toHaveBeenCalledWith(
      expect.objectContaining({
        nodeId: "container",
        representations: [
          { kind: "text", title: "View as text" },
          { kind: "table", title: "View as table" },
        ],
      })
    )
  })
})
