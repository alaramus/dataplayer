import { QueryClient, VueQueryPlugin } from "@tanstack/vue-query"
import { flushPromises, mount } from "@vue/test-utils"
import { Quasar } from "quasar"
import { describe, expect, it, vi } from "vitest"

import { ConnectorsService } from "@/client"

import KeyspaceTree from "./KeyspaceTree.vue"

const KEY = {
  kind: "key",
  id: "k0:greeting",
  name: "greeting",
  data_type: "string",
  representations: [{ kind: "table", title: "View what it holds" }],
}

const FOLDER = {
  kind: "directory",
  id: "f0:cache:",
  name: "cache:",
  has_children: true,
  representations: [],
}

const SYSTEM = {
  kind: "report",
  id: "\\system",
  name: "System",
  has_children: true,
  representations: [],
}

const DATABASE = {
  kind: "database",
  id: "d0",
  name: "db0",
  preferred: true,
  has_children: true,
  representations: [],
}

function mountTree(readCatalog?: (nodeId: string | null) => unknown[], opened?: string[]) {
  vi.spyOn(ConnectorsService, "readCatalog").mockImplementation((async ({ query }: {
    query?: { node_id?: string | null }
  }) => ({
    data: readCatalog?.(query?.node_id ?? null) ?? [FOLDER, KEY],
  })) as never)
  return mount(KeyspaceTree, {
    props: { connectorId: "c1", rootId: "d0", ...(opened === undefined ? {} : { opened }) },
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
    },
  })
}

/**
 * The whole row is the target, not the arrow beside it.
 *
 * The menu of actions acts on the selection, so a tree where nothing looks
 * selected is a menu whose subject is invisible — and reaching for a
 * ten-pixel arrow to see what is in a namespace is what made this feel stiff.
 */
describe("clicking a row of the key space", () => {
  it("keeps root report sections visible above the selected database tree", async () => {
    const wrapper = mountTree((nodeId) =>
      nodeId === null ? [SYSTEM, DATABASE] : [FOLDER, KEY]
    )
    await flushPromises()

    const systemRow = wrapper
      .findAll('[data-testid^="keyspace-row-"]')
      .find((row) => row.attributes("data-testid") === "keyspace-row-\\system")

    expect(systemRow?.text()).toContain("System")
    expect(wrapper.find('[data-testid="keyspace-row-f0:cache:"]').exists()).toBe(true)
  })

  it("marks what the actions would be done to", async () => {
    const wrapper = mountTree()
    await flushPromises()

    const row = wrapper.get('[data-testid="keyspace-row-k0:greeting"]')
    expect(row.attributes("aria-selected")).toBe("false")

    await row.trigger("click")

    expect(
      wrapper.get('[data-testid="keyspace-row-k0:greeting"]').attributes("aria-selected")
    ).toBe("true")
  })

  it("opens a key rather than expanding it", async () => {
    const wrapper = mountTree()
    await flushPromises()

    await wrapper.get('[data-testid="keyspace-row-k0:greeting"]').trigger("click")

    expect(wrapper.emitted("open")?.length).toBe(1)
    expect(wrapper.emitted("select")?.at(-1)?.[0]).toMatchObject({ id: "k0:greeting" })
  })

  it("opens and closes a namespace by its name", async () => {
    const wrapper = mountTree()
    await flushPromises()

    const folder = '[data-testid="keyspace-row-f0:cache:"]'
    await wrapper.get(folder).trigger("click")
    await flushPromises()
    // Nothing is opened in a tab: a namespace is a place, and what it holds is
    // what a click on it asks for.
    expect(wrapper.emitted("open")).toBeUndefined()
    expect(wrapper.get(folder).attributes("aria-selected")).toBe("true")

    // And the same click again puts it back, which is what a tree does —
    // without letting go of the selection, which is what the menu of actions
    // is about.
    await wrapper.get(folder).trigger("click")
    await flushPromises()
    expect(wrapper.get(folder).attributes("aria-selected")).toBe("true")
  })

  it("asks the tree to open a branch rather than marking it open", async () => {
    // Setting the expanded keys from outside marks a branch open and asks for
    // nothing, so a branch that loads its children when it opens stayed shut
    // with its arrow pointing the wrong way.
    const wrapper = mountTree()
    await flushPromises()
    const listing = vi.spyOn(ConnectorsService, "readCatalog").mockResolvedValue({
      data: [{ ...KEY, id: "k0:cache:one", name: "one" }],
    } as never)

    await wrapper.get('[data-testid="keyspace-row-f0:cache:"]').trigger("click")
    await flushPromises()

    expect(listing).toHaveBeenCalledWith(
      expect.objectContaining({ query: expect.objectContaining({ node_id: "f0:cache:" }) })
    )
  })
})

describe("pointing the key space at a key", () => {
  it("opens the folders on the way to a key it is told to show, and selects the key", async () => {
    // Walking the catalog into the folder instead left the tree rooted in no
    // database, and it drew every database at once.
    Element.prototype.scrollIntoView = vi.fn()
    const wrapper = mountTree()
    await flushPromises()
    vi.spyOn(ConnectorsService, "readCatalog").mockImplementation((async ({ query }: { query?: { node_id?: string | null } }) => ({
      data: query?.node_id === "f0:cache:"
        ? [{ ...FOLDER, id: "f0:cache:user:", name: "user:" }]
        : [{ ...KEY, id: "k0:cache:user:1", name: "1" }],
    })) as never)

    await (wrapper.vm as unknown as { reveal: (branches: string[], id: string) => Promise<void> })
      .reveal(["f0:cache:", "f0:cache:user:"], "k0:cache:user:1")
    await flushPromises()

    expect(
      wrapper.get('[data-testid="keyspace-row-k0:cache:user:1"]').attributes("aria-selected")
    ).toBe("true")
    expect(wrapper.emitted("select")?.at(-1)?.[0]).toMatchObject({ id: "k0:cache:user:1" })
    expect(Element.prototype.scrollIntoView).toHaveBeenCalled()
  })
})

describe("what an action made in the key space (D536)", () => {
  type Marks = { mark: (made: string[]) => Promise<void> }

  it("outlines the made keys it draws, and only those", async () => {
    const wrapper = mountTree()
    await flushPromises()

    // A key under a branch nobody opened is not drawn, so it is not marked.
    await (wrapper.vm as unknown as Marks).mark(["k0:greeting", "k0:cache:hidden"])
    await flushPromises()

    expect(wrapper.findAll('[data-revealed="true"]').map((row) => row.attributes("data-testid"))).toEqual([
      "keyspace-row-k0:greeting",
    ])
  })

  it("marks nothing when none of what was made is drawn", async () => {
    const wrapper = mountTree()
    await flushPromises()

    await (wrapper.vm as unknown as Marks).mark(["k0:cache:hidden"])
    await flushPromises()

    expect(wrapper.findAll("[data-revealed]")).toHaveLength(0)
  })
})

describe("what the tree tells the menu", () => {
  it("says the source describes its nodes before anything is selected (D75)", async () => {
    const znode = {
      kind: "znode",
      id: "/app",
      name: "app",
      has_children: false,
      summarizable: true,
      representations: [{ kind: "text", title: "Edit the data" }],
    }
    const described = mountTree(() => [znode])
    await flushPromises()
    expect(described.emitted("describes")?.at(-1)).toEqual([true])

    const keys = mountTree()
    await flushPromises()
    expect(keys.emitted("describes")?.at(-1)).toEqual([false])
  })
})

describe("levels read again when the source says they changed (D303)", () => {
  type Live = {
    refreshLevels: (ids: (string | null)[]) => Promise<void>
    expandedIds: () => string[]
  }
  const ZNODE = { kind: "znode", has_children: true, representations: [] }
  const child = (id: string) => ({ ...ZNODE, id, name: id.split("/").at(-1), has_children: false })

  it("takes what is new at the top and under an open branch, keeping that branch open", async () => {
    const holds: Record<string, unknown[]> = {
      "": [{ ...ZNODE, id: "/app", name: "app" }],
      "/app": [child("/app/config")],
    }
    vi.spyOn(ConnectorsService, "readCatalog").mockImplementation((async ({ query }: {
      query?: { node_id?: string | null }
    }) => ({ data: holds[query?.node_id ?? ""] ?? [] })) as never)
    const wrapper = mount(KeyspaceTree, {
      props: { connectorId: "c1", rootId: null },
      global: { plugins: [Quasar, [VueQueryPlugin, { queryClient: new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } }) }]] },
    })
    await flushPromises()
    await wrapper.get('[data-testid="keyspace-row-/app"]').trigger("click")
    await flushPromises()
    expect(wrapper.find('[data-testid="keyspace-row-/app/config"]').exists()).toBe(true)

    holds[""] = [{ ...ZNODE, id: "/app", name: "app" }, child("/lab")]
    holds["/app"] = [child("/app/config"), child("/app/fresh")]
    const live = wrapper.vm as unknown as Live
    await live.refreshLevels([null, "/app"])
    await flushPromises()

    expect(wrapper.find('[data-testid="keyspace-row-/lab"]').exists()).toBe(true)
    expect(wrapper.find('[data-testid="keyspace-row-/app/fresh"]').exists()).toBe(true)
    expect(live.expandedIds()).toEqual(["/app"])
  })

  it("passes over a level never opened, which is read when somebody opens it", async () => {
    const wrapper = mountTree()
    await flushPromises()
    const listing = vi.spyOn(ConnectorsService, "readCatalog")
    listing.mockClear()

    await (wrapper.vm as unknown as Live).refreshLevels(["f0:cache:"])

    expect(listing).not.toHaveBeenCalled()
  })
})

describe("the branches a tab kept open", () => {
  const USER = { ...FOLDER, id: "f0:cache:user:", name: "user:" }
  const ONE = { ...KEY, id: "k0:cache:user:1", name: "1" }
  const read = (nodeId: string | null) =>
    nodeId === "f0:cache:" ? [USER] : nodeId === "f0:cache:user:" ? [ONE] : [FOLDER, KEY]

  it("opens them again on the first reading, a branch once the one above it is read", async () => {
    // Kept child first: a branch opened again later lands at the end of the list.
    const wrapper = mountTree(read, ["f0:cache:user:", "f0:cache:"])
    await flushPromises()

    expect(wrapper.find('[data-testid="keyspace-row-k0:cache:user:1"]').exists()).toBe(true)
    expect(wrapper.emitted("opened")?.at(-1)?.[0]).toEqual(["f0:cache:", "f0:cache:user:"])
  })

  it("forgets a branch that is gone", async () => {
    const wrapper = mountTree(read, ["f0:gone:"])
    await flushPromises()

    expect(wrapper.find('[data-testid="keyspace-row-f0:cache:"]').exists()).toBe(true)
    expect(wrapper.emitted("opened")?.some(([ids]) => (ids as string[]).length > 0) ?? false).toBe(false)
  })

  it("reports a branch the person opens", async () => {
    const wrapper = mountTree(read)
    await flushPromises()

    await wrapper.get('[data-testid="keyspace-row-f0:cache:"]').trigger("click")
    await flushPromises()

    expect(wrapper.emitted("opened")?.at(-1)?.[0]).toEqual(["f0:cache:"])
  })
})
