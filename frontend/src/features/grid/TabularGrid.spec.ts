import { flushPromises, mount } from "@vue/test-utils"
import { h } from "vue"
import { Quasar } from "quasar"
import { beforeEach, describe, expect, it, vi } from "vitest"

import { first } from "@/shared/testing/collections"
import { pointerAt, stubDrawnRects } from "@/shared/testing/rects"
import { withWindowHost } from "@/shared/testing/windows"
import { AppTooltip } from "@/shared/ui"

import TabularGrid from "./TabularGrid.vue"
import { defaultColumnLayout } from "./columnLayout"
import type { TabularColumn } from "./tabular"

const COLUMNS: TabularColumn[] = [
  {
    id: "0",
    label: "value",
    type: { sql: "text", category: "string" },
    sortable: true,
    filter_operators: ["eq"],
    editable: true,
  },
  {
    id: "1",
    label: "value",
    type: { sql: "text", category: "string" },
    sortable: true,
    filter_operators: ["eq"],
  },
]

function mountGrid(overrides: Record<string, unknown> = {}) {
  return mount(TabularGrid, {
    props: {
      columns: COLUMNS,
      rows: [{ id: "row-a", values: ["left", "right"] }],
      page: 0,
      pageSize: 100,
      filters: [],
      sort: [],
      layout: defaultColumnLayout(COLUMNS),
      ...overrides,
    },
    global: { plugins: [Quasar] },
  })
}

beforeEach(() => {
  Object.defineProperty(navigator, "clipboard", {
    configurable: true,
    value: {
      writeText: vi.fn().mockResolvedValue(undefined),
      readText: vi.fn().mockResolvedValue(""),
    },
  })
  vi.spyOn(window, "scrollTo").mockImplementation(() => undefined)
})

describe("the controlled tabular grid", () => {
  it("fits unsized columns to their contents and preserves an explicit width", () => {
    const wrapper = mountGrid({
      rows: [{ id: "row-a", values: ["short", "A".repeat(100)] }],
    })
    const grid = wrapper.get('[data-testid="row-grid"]').element as HTMLElement
    expect(Number.parseFloat(grid.style.getPropertyValue("--grid-column-0"))).toBeLessThan(160)
    expect(grid.style.getPropertyValue("--grid-column-1")).toBe("480px")

    const restored = mountGrid({
      layout: { ...defaultColumnLayout(COLUMNS), columnSizing: { "0": 220 } },
    })
    expect(restored.get('[data-testid="row-grid"]').attributes("style")).toContain(
      "--grid-column-0: 220px"
    )

    // 480 caps the fit, not the column: a width dragged or restored past it
    // is the width drawn, so a clipped long value can be widened into view.
    const widened = mountGrid({
      layout: { ...defaultColumnLayout(COLUMNS), columnSizing: { "1": 900 } },
    })
    expect(widened.get('[data-testid="row-grid"]').attributes("style")).toContain(
      "--grid-column-1: 900px"
    )
  })

  it("keeps positional identity separate from duplicate display labels", () => {
    const wrapper = mountGrid()

    expect(wrapper.findAll('button[aria-label="Select column value"]')).toHaveLength(2)
    expect(wrapper.get('[data-testid="grid-cell-row-a-0"]').text()).toBe("left")
    expect(wrapper.get('[data-testid="grid-cell-row-a-1"]').text()).toBe("right")
  })

  it("owns selection while giving controller commands the selected rows and paste request", async () => {
    const wrapper = mount(TabularGrid, {
      props: {
        columns: COLUMNS,
        rows: [{ id: "row-a", values: ["left", "right"] }],
        page: 0,
        pageSize: 100,
        filters: [],
        sort: [],
        layout: defaultColumnLayout(COLUMNS),
      },
      slots: {
        // The writing group, because a paste is a write: what the row offers
        // is handed out a group at a time now.
        "commands-write": ({ selectedRowIndexes, requestPaste }) =>
          h(
            "button",
            {
              "data-testid": "controller-command",
              onClick: requestPaste,
            },
            selectedRowIndexes.join(",")
          ),
      },
      global: { plugins: [Quasar] },
    })

    await wrapper.get('[data-testid="grid-row-row-a"]').get("td").trigger("click")
    expect(wrapper.get('[data-testid="controller-command"]').text()).toBe("0")

    await wrapper.get('[data-testid="controller-command"]').trigger("click")
    expect(first(wrapper.emitted("paste") ?? [])[0]).toMatchObject({
      columns: [
        { id: "0", valueIndex: 0 },
        { id: "1", valueIndex: 1 },
      ],
    })
  })

  it("pastes what the browser's paste event carries, without reading the clipboard", async () => {
    const wrapper = mountGrid()
    await wrapper.get('[data-testid="grid-select-row-row-a"]').trigger("click")

    const event = new Event("paste", { bubbles: true, cancelable: true })
    Object.defineProperty(event, "clipboardData", {
      value: { getData: (type: string) => (type === "text/plain" ? "x\ty" : "") },
    })
    wrapper.get('[data-testid="grid-focus"]').element.dispatchEvent(event)

    expect(event.defaultPrevented).toBe(true)
    expect(first(wrapper.emitted("paste") ?? [])[0]).toMatchObject({ text: "x\ty" })
    expect(navigator.clipboard.readText).not.toHaveBeenCalled()
  })

  it("adds and removes whole rows with Ctrl+click on their selectors", async () => {
    const wrapper = mount(TabularGrid, {
      props: {
        columns: COLUMNS,
        rows: [
          { id: "row-a", values: ["a1", "a2"] },
          { id: "row-b", values: ["b1", "b2"] },
          { id: "row-c", values: ["c1", "c2"] },
        ],
        page: 0,
        pageSize: 100,
        filters: [],
        sort: [],
        layout: defaultColumnLayout(COLUMNS),
      },
      slots: {
        "commands-write": ({ selectedRowIndexes }) =>
          h("button", { "data-testid": "controller-command" }, selectedRowIndexes.join(",")),
      },
      global: { plugins: [Quasar] },
    })

    await wrapper.get('[data-testid="grid-select-row-row-a"]').trigger("click")
    expect(wrapper.get('[data-testid="controller-command"]').text()).toBe("0")

    await wrapper.get('[data-testid="grid-select-row-row-c"]').trigger("click", { ctrlKey: true })
    expect(wrapper.get('[data-testid="controller-command"]').text()).toBe("0,2")

    await wrapper.get('[data-testid="grid-select-row-row-a"]').trigger("click", { ctrlKey: true })
    expect(wrapper.get('[data-testid="controller-command"]').text()).toBe("2")
  })

  it("extends whole rows from the anchor with Shift+click on their selectors", async () => {
    const wrapper = mount(TabularGrid, {
      props: {
        columns: COLUMNS,
        rows: [
          { id: "row-a", values: ["a1", "a2"] },
          { id: "row-b", values: ["b1", "b2"] },
          { id: "row-c", values: ["c1", "c2"] },
        ],
        page: 0,
        pageSize: 100,
        filters: [],
        sort: [],
        layout: defaultColumnLayout(COLUMNS),
      },
      slots: {
        "commands-write": ({ selectedRowIndexes }) =>
          h("button", { "data-testid": "controller-command" }, selectedRowIndexes.join(",")),
      },
      global: { plugins: [Quasar] },
    })

    await wrapper.get('[data-testid="grid-select-row-row-a"]').trigger("click")
    await wrapper.get('[data-testid="grid-select-row-row-c"]').trigger("click", { shiftKey: true })
    expect(wrapper.get('[data-testid="controller-command"]').text()).toBe("0,1,2")

    // A cell pressed since replaces the selection, and the anchor with it.
    await wrapper.get('[data-testid="grid-cell-row-c-0"]').trigger("mousedown")
    await wrapper.get('[data-testid="grid-select-row-row-b"]').trigger("click", { shiftKey: true })
    expect(wrapper.get('[data-testid="controller-command"]').text()).toBe("1")
  })

  it("emits controlled sort, layout and paging changes", async () => {
    const wrapper = mountGrid({ hasMore: true })

    await wrapper.get('[data-testid="grid-sort-direction-0"]').trigger("click")
    expect(first(wrapper.emitted("update:sort") ?? [])[0]).toEqual([
      { column: "0", descending: false },
    ])

    await wrapper.get('[data-testid="grid-hide-1"]').trigger("click")
    expect(first(wrapper.emitted("update:layout") ?? [])[0]).toMatchObject({
      columnVisibility: { 1: false },
    })

    await wrapper.get('[data-testid="grid-next"]').trigger("click")
    expect(first(wrapper.emitted("turn-page") ?? [])[0]).toBe(1)
  })

  it("draws pinned rows in the heading and not again in the body", () => {
    const wrapper = mountGrid({
      pinRows: true,
      rows: [
        { id: "row-a", values: ["a1", "a2"] },
        { id: "row-b", values: ["b1", "b2"] },
        { id: "row-c", values: ["c1", "c2"] },
      ],
      layout: { ...defaultColumnLayout(COLUMNS), pinnedRows: ["row-c", "row-a"] },
    })

    // In the page's order, whatever order they were pinned in.
    expect(
      wrapper.get("thead").findAll('[data-testid^="grid-pinned-row-"]').map((row) =>
        row.attributes("data-testid"),
      ),
    ).toEqual(["grid-pinned-row-row-a", "grid-pinned-row-row-c"])
    expect(wrapper.find('[data-testid="grid-row-row-a"]').exists()).toBe(false)
    expect(wrapper.find('[data-testid="grid-row-row-b"]').exists()).toBe(true)
    expect(wrapper.get('[data-testid="grid-cell-row-c-1"]').text()).toBe("c2")
  })

  it("offers the pinned row's unpin command in its bubble", async () => {
    const wrapper = mount(TabularGrid, {
      props: {
        columns: COLUMNS,
        rows: [
          { id: "row-a", values: ["a1", "a2"] },
          { id: "row-b", values: ["b1", "b2"] },
        ],
        page: 0,
        pageSize: 100,
        filters: [],
        sort: [],
        layout: { ...defaultColumnLayout(COLUMNS), pinnedRows: ["row-a"] },
        pinRows: true,
      },
      slots: {
        "row-actions": ({ row }: { row: { id: string } }) =>
          h("button", { "data-testid": `row-record-${row.id}` }, "record"),
      },
      global: { plugins: [Quasar] },
    })

    const pinned = wrapper.get('[data-testid="grid-pinned-row-row-a"]')
    expect(pinned.find('[data-testid="grid-pin-row-row-a"]').exists()).toBe(false)
    await pinned.trigger("mouseenter")
    const pin = pinned.get('[data-testid="grid-pin-row-row-a"]')
    expect(pin.attributes("aria-label")).toBe("Unpin row")
    expect(
      pinned.get('[data-testid="grid-row-actions-row-a"]').element.contains(pin.element)
    ).toBe(true)
    expect(pinned.get('[data-testid="grid-row-number-row-a"]').text()).toBe("1")
    expect(
      pinned
        .get('[data-testid="grid-row-actions-row-a"]')
        .element.contains(pinned.get('[data-testid="row-record-row-a"]').element)
    ).toBe(true)
    expect(
      pinned.findAll("button").map((button) => button.attributes("data-testid")),
    ).toEqual(["grid-select-row-row-a", "row-record-row-a", "grid-pin-row-row-a"])
    await pin.trigger("click")
    expect(wrapper.emitted("update:layout")?.at(-1)?.[0]).toMatchObject({ pinnedRows: [] })

    await wrapper.get('[data-testid="grid-row-row-b"]').trigger("mouseenter")
    expect(wrapper.get('[data-testid="grid-row-number-row-b"]').text()).toBe("2")
    expect(
      wrapper
        .get('[data-testid="grid-row-actions-row-b"]')
        .element.contains(wrapper.get('[data-testid="row-record-row-b"]').element)
    ).toBe(true)
    expect(wrapper.get('[data-testid="grid-pin-row-row-b"]').attributes("aria-label")).toBe(
      "Pin row",
    )
    expect(
      wrapper
        .get('[data-testid="grid-row-row-b"]')
        .findAll("button")
        .map((button) => button.attributes("data-testid")),
    ).toEqual(["grid-select-row-row-b", "row-record-row-b", "grid-pin-row-row-b"])
  })

  it("pins a row from its row commands and clears the pins on a re-read", async () => {
    const rows = [
      { id: "row-a", values: ["a1", "a2"] },
      { id: "row-b", values: ["b1", "b2"] },
    ]
    const wrapper = mountGrid({ pinRows: true, rows })

    await wrapper.get('[data-testid="grid-row-row-a"]').trigger("mouseenter")
    const pin = wrapper.get('[data-testid="grid-pin-row-row-a"]')
    expect(pin.attributes("aria-pressed")).toBe("false")

    await pin.trigger("click")
    expect(first(wrapper.emitted("update:layout") ?? [])[0]).toMatchObject({
      pinnedRows: ["row-a"],
    })

    // The page is re-read under the pin: a pin names a position, and the new
    // answer puts another row there, so the pin goes rather than following it.
    await wrapper.setProps({
      layout: { ...defaultColumnLayout(COLUMNS), pinnedRows: ["row-a"] },
      rows: rows.map((row) => ({ ...row, values: [...row.values] })),
    })
    expect(wrapper.emitted("update:layout")?.at(-1)?.[0]).toMatchObject({ pinnedRows: [] })
  })

  it("draws no row pin where rows cannot be pinned", async () => {
    const wrapper = mountGrid()

    await wrapper.get('[data-testid="grid-row-row-a"]').trigger("mouseenter")

    // Not greyed with a reason: a pin the next re-read would clear takes
    // room among the row's commands for nothing, so it is not drawn.
    expect(wrapper.find('[data-testid="grid-pin-row-row-a"]').exists()).toBe(false)
    expect(wrapper.emitted("update:layout")).toBeUndefined()
  })

  it("emits a column move for a heading dragged past the next column", async () => {
    const wrapper = mountGrid({ moveColumns: true })
    const restore = stubDrawnRects(wrapper.element)
    try {
      const header = wrapper.get('[data-testid="grid-column-0"]').element
      header.dispatchEvent(pointerAt("pointerdown", 10, 5))
      window.dispatchEvent(pointerAt("pointermove", 160, 5))
      window.dispatchEvent(pointerAt("pointerup", 160, 5))

      expect(first(wrapper.emitted("move-column") ?? [])[0]).toEqual({
        columnId: "0",
        toIndex: 1,
      })
    } finally {
      restore()
    }
  })

  it("emits one row's move for its selector cell dragged down the page", async () => {
    const wrapper = mountGrid({
      moveRows: true,
      rows: [
        { id: "row-a", values: ["a1", "a2"] },
        { id: "row-b", values: ["b1", "b2"] },
        { id: "row-c", values: ["c1", "c2"] },
      ],
    })
    const restore = stubDrawnRects(wrapper.element)
    try {
      const selector = wrapper.get('[data-testid="grid-row-row-b"]').get("td").element
      selector.dispatchEvent(pointerAt("pointerdown", 10, 25))
      window.dispatchEvent(pointerAt("pointermove", 10, 55))
      window.dispatchEvent(pointerAt("pointerup", 10, 55))

      expect(first(wrapper.emitted("move-rows") ?? [])[0]).toEqual({
        rowIndexes: [1],
        toIndex: 3,
      })
    } finally {
      restore()
    }
  })

  it("drags every ticked row together when one of them is dragged", async () => {
    const wrapper = mountGrid({
      moveRows: true,
      rows: [
        { id: "row-a", values: ["a1", "a2"] },
        { id: "row-b", values: ["b1", "b2"] },
        { id: "row-c", values: ["c1", "c2"] },
      ],
    })
    await wrapper.get('[data-testid="grid-select-row-row-a"]').trigger("click")
    await wrapper.get('[data-testid="grid-select-row-row-c"]').trigger("click", {
      ctrlKey: true,
    })
    const restore = stubDrawnRects(wrapper.element)
    try {
      const selector = wrapper.get('[data-testid="grid-select-row-row-a"]').element
      selector.dispatchEvent(pointerAt("pointerdown", 10, 5))
      window.dispatchEvent(pointerAt("pointermove", 10, 55))
      window.dispatchEvent(pointerAt("pointerup", 10, 55))

      expect(first(wrapper.emitted("move-rows") ?? [])[0]).toEqual({
        rowIndexes: [0, 2],
        toIndex: 3,
      })
    } finally {
      restore()
    }
  })

  it("draws one insertion edge while rows are dragged, not one per neighbour", async () => {
    const wrapper = mountGrid({
      moveRows: true,
      rows: [
        { id: "row-a", values: ["a1", "a2"] },
        { id: "row-b", values: ["b1", "b2"] },
        { id: "row-c", values: ["c1", "c2"] },
      ],
    })
    const restore = stubDrawnRects(wrapper.element)
    try {
      const selector = wrapper.get('[data-testid="grid-select-row-row-a"]').element
      selector.dispatchEvent(pointerAt("pointerdown", 10, 5))

      // Between the first two rows: the edge belongs to the second row's
      // top alone, not also to the first row's bottom.
      window.dispatchEvent(pointerAt("pointermove", 10, 25))
      await flushPromises()
      expect(wrapper.findAll(".data-grid__row--drop-before")).toHaveLength(1)
      expect(wrapper.findAll(".data-grid__row--drop-after")).toHaveLength(0)

      // Past the last row the edge is the last row's bottom alone.
      window.dispatchEvent(pointerAt("pointermove", 10, 55))
      await flushPromises()
      expect(wrapper.findAll(".data-grid__row--drop-before")).toHaveLength(0)
      expect(wrapper.findAll(".data-grid__row--drop-after")).toHaveLength(1)

      window.dispatchEvent(pointerAt("pointerup", 10, 55))
    } finally {
      restore()
    }
  })

  it("does not keep row commands open after a pointer selection", async () => {
    const wrapper = mountGrid({ pinRows: true })
    const row = wrapper.get('[data-testid="grid-row-row-a"]')
    await row.trigger("mouseenter")
    await wrapper.get('[data-testid="grid-select-row-row-a"]').trigger("pointerdown")
    await row.trigger("focusin")
    expect(wrapper.find('[data-testid="grid-row-actions-row-a"]').exists()).toBe(true)

    await wrapper.get("tbody").trigger("mouseleave")
    expect(wrapper.find('[data-testid="grid-row-actions-row-a"]').exists()).toBe(false)
  })

  it("lets go of the focused row's commands when the page is re-read", async () => {
    const wrapper = mountGrid({
      rows: [
        { id: "row-a", values: ["a1", "a2"] },
        { id: "row-b", values: ["b1", "b2"] },
      ],
    })

    await wrapper.get('[data-testid="grid-row-row-a"]').trigger("focusin")
    expect(
      wrapper.get('[data-testid="grid-row-row-a"]').find(".data-grid__row-extra").exists()
    ).toBe(true)

    // A re-read page: the same positions, different rows under them.
    await wrapper.setProps({
      rows: [
        { id: "row-a", values: ["x1", "x2"] },
        { id: "row-b", values: ["y1", "y2"] },
      ],
    })

    expect(
      wrapper.get('[data-testid="grid-row-row-a"]').find(".data-grid__row-extra").exists()
    ).toBe(false)
  })

  it("does not drag rows under a filter, nor columns the source will not move", async () => {
    const wrapper = mountGrid({
      moveRows: true,
      filters: [{ column: "0", op: "eq", value: "a1" }],
      rows: [
        { id: "row-a", values: ["a1", "a2"] },
        { id: "row-b", values: ["b1", "b2"] },
      ],
    })
    const restore = stubDrawnRects(wrapper.element)
    try {
      const selector = wrapper.get('[data-testid="grid-select-row-row-a"]').element
      selector.dispatchEvent(pointerAt("pointerdown", 10, 5))
      window.dispatchEvent(pointerAt("pointermove", 10, 35))
      window.dispatchEvent(pointerAt("pointerup", 10, 35))

      const header = wrapper.get('[data-testid="grid-column-0"]').element
      header.dispatchEvent(pointerAt("pointerdown", 10, 5))
      window.dispatchEvent(pointerAt("pointermove", 160, 5))
      window.dispatchEvent(pointerAt("pointerup", 160, 5))

      expect(wrapper.emitted("move-rows")).toBeUndefined()
      expect(wrapper.emitted("move-column")).toBeUndefined()
    } finally {
      restore()
    }
  })

  it("presents loading and error states without a controller-specific branch", async () => {
    const wrapper = mountGrid({ loading: true, rows: [] })
    expect(wrapper.find('[data-testid="grid-skeleton"]').exists()).toBe(true)

    await wrapper.setProps({ loading: false, error: "Source unavailable" })
    expect(wrapper.get('[data-testid="grid-error"]').text()).toContain("Source unavailable")

    await wrapper.get('[data-testid="grid-retry"]').trigger("click")
    await flushPromises()
    expect(wrapper.emitted("retry")).toHaveLength(1)
  })

  it("hints with the kit tooltip rather than the browser's own", async () => {
    vi.useFakeTimers()
    try {
      const wrapper = mount(TabularGrid, {
        props: {
          columns: COLUMNS,
          rows: [
            { id: "row-a", values: ["left", "right"] },
            { id: "row-b", values: ["left", "right"] },
          ],
          page: 0,
          pageSize: 100,
          filters: [],
          sort: [],
          layout: defaultColumnLayout(COLUMNS),
          editableRowIds: ["row-a", "row-b"],
          pinRows: true,
        },
        attachTo: document.body,
        global: { plugins: [Quasar] },
      })

      // No native hint anywhere: an ordinary cell draws no tooltip at all.
      const editable = wrapper.get('[data-testid="grid-cell-row-a-0"]')
      expect(editable.attributes("title")).toBeUndefined()
      const plain = wrapper.get('[data-testid="grid-cell-row-a-1"]')
      expect(plain.attributes("title")).toBeUndefined()
      expect(plain.findComponent(AppTooltip).exists()).toBe(false)
      expect(
        wrapper.get('[data-testid="grid-select-row-row-a"]').attributes("title")
      ).toBeUndefined()

      // A tooltip a cell would be thousands on a full page: only the row
      // under the pointer has them — one per cell, plus its row pin's.
      expect(wrapper.get("tbody").findAllComponents(AppTooltip)).toHaveLength(0)
      await wrapper.get('[data-testid="grid-row-row-a"]').trigger("mouseenter")
      expect(wrapper.get('[data-testid="grid-row-row-a"]').findAllComponents(AppTooltip)).toHaveLength(3)
      expect(wrapper.get('[data-testid="grid-row-row-b"]').findAllComponents(AppTooltip)).toHaveLength(0)

      editable.element.dispatchEvent(new PointerEvent("pointerenter"))
      await vi.advanceTimersByTimeAsync(500)
      await flushPromises()
      expect(
        Array.from(document.body.querySelectorAll(".q-tooltip"), (tip) => tip.textContent)
      ).toContain("Double-click to edit")
      wrapper.unmount()
    } finally {
      document.body.innerHTML = ""
      vi.useRealTimers()
    }
  })

  it("opens the editor on a plain double-click of a complex editable value", async () => {
    const columns: TabularColumn[] = [
      {
        id: "payload",
        label: "payload",
        type: { sql: "jsonb", category: "json" },
        sortable: false,
        filter_operators: [],
        editable: true,
      },
    ]
    const wrapper = mountGrid({
      columns,
      rows: [{ id: "row-a", values: ['{"full":"value"}'] }],
      layout: defaultColumnLayout(columns),
      editableRowIds: ["row-a"],
    })

    // No modifier: a complex value is edited by the same gesture as a simple
    // one, and Shift no longer means anything else beside it.
    await wrapper.get('[data-testid="grid-cell-row-a-payload"]').trigger("dblclick")
    expect(first(wrapper.emitted("edit") ?? [])[0]).toMatchObject({
      rowIndex: 0,
      column: { id: "payload" },
      value: '{"full":"value"}',
    })

    await wrapper
      .get('[data-testid="grid-cell-row-a-payload"]')
      .trigger("dblclick", { shiftKey: true })
    expect(wrapper.emitted("edit")).toHaveLength(2)
  })

  it("opens the viewer on a clipped value it cannot edit, and not on one that fits", async () => {
    // The bug this names: a relation nothing may write (Docker's processes
    // and logs) whose long text was shortened by its column and whose
    // double-click did nothing, because the value was under the length that
    // used to decide for the viewer on its own.
    const value =
      "/app/.venv/bin/python -c from multiprocessing.resource_tracker import main;main(7)"
    const wrapper = mount(
      withWindowHost(TabularGrid, {
        columns: COLUMNS,
        rows: [{ id: "row-a", values: ["left", value] }],
        page: 0,
        pageSize: 100,
        filters: [],
        sort: [],
        // The second column, which nothing here may edit, held at the
        // narrowest width: the command cannot fit in it.
        layout: { ...defaultColumnLayout(COLUMNS), columnSizing: { "1": 72 } },
        updateReason: "What the server says is read here, not changed",
      }),
      { global: { plugins: [Quasar] }, attachTo: document.body }
    )
    try {
      // A short value that fits at its width owes no viewer.
      await wrapper.get('[data-testid="grid-cell-row-a-0"]').trigger("dblclick")
      await flushPromises()
      expect(document.body.querySelector('[data-testid="grid-viewer-value"]')).toBeNull()

      await wrapper.get('[data-testid="grid-cell-row-a-1"]').trigger("dblclick")
      await flushPromises()
      expect(
        document.body.querySelector('[data-testid="grid-viewer-value"]')?.textContent
      ).toContain(value)
    } finally {
      wrapper.unmount()
      document.body.innerHTML = ""
    }
  })

  it("opens a clipped text moment's viewer with the date-time picker in its head", async () => {
    const value = "2026-12-19T07:47:11.365916+00:00"
    const columns: TabularColumn[] = [
      {
        id: "0",
        label: "time",
        type: { sql: "text", category: "string" },
        sortable: true,
        filter_operators: ["eq"],
      },
    ]
    const wrapper = mount(
      withWindowHost(TabularGrid, {
        columns,
        rows: [{ id: "row-a", values: [value] }],
        page: 0,
        pageSize: 100,
        filters: [],
        sort: [],
        layout: { ...defaultColumnLayout(columns), columnSizing: { "0": 72 } },
      }),
      { global: { plugins: [Quasar] }, attachTo: document.body }
    )
    try {
      await wrapper.get('[data-testid="grid-cell-row-a-0"]').trigger("dblclick")
      await flushPromises()
      expect(
        document.body.querySelector('[data-testid="grid-viewer-value"]')?.textContent
      ).toContain(value)
      expect(
        document.body.querySelector('[data-testid="grid-viewer-date-time-picker"]')
      ).not.toBeNull()
    } finally {
      wrapper.unmount()
      document.body.innerHTML = ""
    }
  })

  it("leaves a mark in the cell its own tooltip", async () => {
    const wrapper = mount(TabularGrid, {
      props: {
        columns: COLUMNS,
        rows: [{ id: "row-a", values: ["left", "right"] }],
        page: 0,
        pageSize: 100,
        filters: [],
        sort: [],
        layout: defaultColumnLayout(COLUMNS),
        editableRowIds: ["row-a"],
      },
      slots: {
        "cell-overlay": () => h("button", { "data-testid": "mark" }),
      },
      global: { plugins: [Quasar] },
    })
    const cell = wrapper.get('[data-testid="grid-cell-row-a-0"]')
    await wrapper.get('[data-testid="grid-row-row-a"]').trigger("mouseenter")
    await cell.trigger("mouseover")
    expect(cell.findComponent(AppTooltip).exists()).toBe(true)

    await cell.get('[data-testid="mark"]').trigger("mouseover")
    expect(cell.findComponent(AppTooltip).exists()).toBe(false)

    await cell.get(".data-grid__value").trigger("mouseover")
    expect(cell.findComponent(AppTooltip).exists()).toBe(true)
  })

  describe("on a page too large to draw whole", () => {
    const WIDE: TabularColumn[] = Array.from({ length: 300 }, (_, index) => ({
      id: `c${index}`,
      label: `column ${index}`,
      type: { sql: "text", category: "string" },
      sortable: false,
      filter_operators: [],
    }))
    const LONG = Array.from({ length: 500 }, (_, row) => ({
      id: String(row),
      values: WIDE.map((_, column) => `${row}:${column}`),
    }))

    function mountWide(layout = defaultColumnLayout(WIDE)) {
      return mountGrid({ columns: WIDE, rows: LONG, pageSize: 500, layout })
    }

    it("draws the rows and columns in view and stands room in for the rest", () => {
      const wrapper = mountWide()

      const rows = wrapper.findAll("tbody > tr.data-grid__row")
      expect(rows.length).toBeGreaterThan(0)
      expect(rows.length).toBeLessThan(100)
      const headings = wrapper.findAll('thead th[data-testid^="grid-column-"]')
      expect(headings.length).toBeGreaterThan(0)
      expect(headings.length).toBeLessThan(60)
      // Every line has the heading's cells, so the fixed table keeps its columns.
      const headCells = wrapper.findAll("thead > tr > th").length
      for (const row of rows) expect(row.findAll(":scope > td").length).toBe(headCells)
      // The rows not drawn still take their room, so the scrollbar spans the page.
      const after = wrapper.get("tbody > tr.data-grid__spacer > td")
      expect(after.attributes("colspan")).toBe(String(headCells))
      expect(after.attributes("style")).toContain(`${(500 - rows.length) * 25}px`)
      expect(wrapper.findAll("thead .data-grid__gap")).toHaveLength(1)
    })

    it("follows the scroll and keeps a pinned column drawn", async () => {
      const wrapper = mountWide({ ...defaultColumnLayout(WIDE), pinnedLeft: ["c5"] })
      const scroll = wrapper.get('[data-testid="grid-focus"]')
      scroll.element.scrollTop = 25 * 300
      scroll.element.scrollLeft = 150 * 200
      await scroll.trigger("scroll")

      expect(wrapper.find('[data-testid="grid-row-0"]').exists()).toBe(false)
      expect(wrapper.find('[data-testid="grid-row-300"]').exists()).toBe(true)
      expect(wrapper.find('[data-testid="grid-column-c0"]').exists()).toBe(false)
      expect(wrapper.find('[data-testid="grid-column-c5"]').exists()).toBe(true)
      expect(wrapper.find('[data-testid="grid-cell-300-c5"]').exists()).toBe(true)
      // Room on both sides of what is drawn: the columns scrolled past, and the rest.
      expect(wrapper.findAll("thead .data-grid__gap")).toHaveLength(2)
      expect(wrapper.findAll("tbody > tr.data-grid__spacer")).toHaveLength(2)
    })

    it("selects and copies what is not drawn as well", async () => {
      const wrapper = mountWide()
      await wrapper.get('[data-testid="grid-select-page"]').trigger("click")

      const selections = wrapper.emitted("selection") ?? []
      expect(selections.at(-1)?.[0]).toHaveLength(500)
      await wrapper.get('[data-testid="grid-focus"]').trigger("keydown", { key: "c", ctrlKey: true })
      await flushPromises()
      const copied = vi.mocked(navigator.clipboard.writeText).mock.calls[0]?.[0] ?? ""
      const lines = copied.split("\n")
      expect(lines).toHaveLength(500)
      expect(lines.at(-1)?.split("\t").at(-1)).toBe("499:299")
    })

    it("draws the commands of a row only on the row pointed at", async () => {
      const wrapper = mount(TabularGrid, {
        props: {
          columns: COLUMNS,
          rows: [
            { id: "row-a", values: ["a", "b"] },
            { id: "row-b", values: ["c", "d"] },
          ],
          page: 0,
          pageSize: 100,
          filters: [],
          sort: [],
          layout: defaultColumnLayout(COLUMNS),
        },
        slots: {
          "row-actions": ({ row }: { row: { id: string } }) =>
            h("button", { "data-testid": `act-${row.id}` }),
        },
        global: { plugins: [Quasar] },
      })
      expect(wrapper.find('[data-testid="act-row-a"]').exists()).toBe(false)
      await wrapper.get('[data-testid="grid-row-row-a"]').trigger("mouseenter")
      expect(wrapper.find('[data-testid="act-row-a"]').exists()).toBe(true)
      expect(wrapper.find('[data-testid="act-row-b"]').exists()).toBe(false)
      // The keyboard reaches them too: the row it is in has them drawn.
      await wrapper.get('[data-testid="grid-select-row-row-b"]').trigger("focusin")
      expect(wrapper.find('[data-testid="act-row-b"]').exists()).toBe(true)
    })
  })
})
