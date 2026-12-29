import { QueryClient, VueQueryPlugin } from "@tanstack/vue-query"
import { flushPromises, mount } from "@vue/test-utils"
import { AxiosError } from "axios"
import { Notify, Quasar } from "quasar"
import { defineComponent } from "vue"
import { beforeEach, describe, expect, it, vi } from "vitest"

import { ConnectorsService } from "@/client"
import { createReloadRegistry, provideReloadRegistry } from "@/features/workspace/reloadable"
import { workspaceActionsKey } from "@/features/workspace/state"
import { createCloseRegistry, provideCloseRegistry } from "@/features/workspace/closable"
import { notices } from "@/shared/notifications/notices"
import { withWindowHost } from "@/shared/testing/windows"

import ContentPanel from "./ContentPanel.vue"
import { MAX_EDITOR_FONT_SIZE, saveEditorFontSize } from "./editorFontSize"

const openRows = vi.fn()
const openRepresentation = vi.fn()
let registry = createReloadRegistry()
let closings = createCloseRegistry()

// A plain options object rather than defineComponent: two defineComponent
// calls in one file trip vue/one-component-per-file, and only the mounted
// host needs its props typed.
const CodeEditorStub = {
  props: {
    modelValue: { type: String, required: true },
    filename: { type: String, required: true },
    readonly: { type: Boolean, default: false },
    fontSize: { type: Number, default: undefined },
  },
  emits: ["update:modelValue"],
  template: `
    <textarea
      :value="modelValue"
      :readonly="readonly"
      :data-font-size="fontSize"
      :aria-label="filename + ' source'"
      @input="$emit('update:modelValue', $event.target.value)"
    />
  `,
}

const panelId = "content:c1:worker.py:text"

const Host = defineComponent({
  components: { ContentPanel },
  props: { panel: { type: Object, required: true } },
  setup() {
    provideReloadRegistry(registry)
    provideCloseRegistry(closings)
  },
  template: `<ContentPanel v-bind="panel" />`,
})

function mountPanel(overrides: Record<string, unknown> = {}) {
  return mount(withWindowHost(Host, {
    panel: {
      panelId,
      connectorId: "c1",
      nodeId: "worker.py",
      title: "worker.py",
      connectorName: "my files",
      adapterType: "file",
      representation: "text",
      ...overrides,
    },
  }), {
    global: {
      plugins: [
        [Quasar, { plugins: { Notify } }],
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
      stubs: { CodeEditor: CodeEditorStub },
    },
  })
}

function editorAnswer(overrides: Record<string, unknown> = {}) {
  return {
    data: {
      text: "print('before')\n",
      filename: "worker.py",
      language_hint: null,
      validation: null,
      version: "version-one",
      writable: true,
      truncated: false,
      reason: null,
      ...overrides,
    },
  } as never
}

function failure(status: number, message: string): AxiosError {
  const cause = new AxiosError("request failed")
  cause.response = { status, data: { detail: { message } } } as never
  return cause
}

beforeEach(() => {
  vi.restoreAllMocks()
  localStorage.clear()
  openRows.mockReset()
  openRepresentation.mockReset()
  registry = createReloadRegistry()
  closings = createCloseRegistry()
})

describe("the file content editor", () => {
  it("asks before discarding dirty content when leaving its server", async () => {
    vi.spyOn(ConnectorsService, "readEditorContent").mockResolvedValue(editorAnswer())
    const wrapper = mountPanel()
    await flushPromises()
    expect(await closings.mayClose(panelId)).toBe(true)
    await wrapper.get('[data-testid="content-editor"]').setValue("unsaved work")
    const leaving = closings.mayClose(panelId)
    await flushPromises()
    // The prompt is a floating window, so it lands in the body, not in the panel.
    expect(document.body.textContent).toContain("Discard file changes?")
    document.body.querySelector<HTMLElement>('[data-testid="confirm-cancel"]')?.click()
    await flushPromises()
    expect(await leaving).toBe(false)
    expect(wrapper.get('[data-testid="content-editor"]').element).toHaveProperty("value", "unsaved work")
    wrapper.unmount()
  })
  it("opens the source itself, without asking for a separate viewer", async () => {
    const open = vi.spyOn(ConnectorsService, "readEditorContent").mockResolvedValue(editorAnswer())
    const viewer = vi.spyOn(ConnectorsService, "readContent")

    const wrapper = mountPanel()
    await flushPromises()

    expect(open).toHaveBeenCalledTimes(1)
    expect(viewer).not.toHaveBeenCalled()
    expect(wrapper.get('[data-testid="content-editor"]').element).toHaveProperty(
      "value",
      "print('before')\n"
    )
  })

  it("draws the text larger and smaller from its head, and keeps the choice for the next file", async () => {
    vi.spyOn(ConnectorsService, "readEditorContent").mockResolvedValue(editorAnswer())

    const wrapper = mountPanel()
    await flushPromises()
    const size = () => wrapper.get('[data-testid="content-editor"]').attributes("data-font-size")

    expect(size()).toBe("13")
    // Save leads the row, then the sound commands, then the text size (D48).
    const order = wrapper.findAll("[data-testid]").map((node) => node.attributes("data-testid"))
    expect(order.indexOf("content-save")).toBeLessThan(order.indexOf("content-dictate"))
    expect(order.indexOf("content-dictate")).toBeLessThan(order.indexOf("content-text-smaller"))
    expect(order.indexOf("content-text-smaller")).toBeLessThan(order.indexOf("content-text-larger"))
    await wrapper.get('[data-testid="content-text-larger"]').trigger("click")
    expect(size()).toBe("14")
    await wrapper.get('[data-testid="content-text-smaller"]').trigger("click")
    await wrapper.get('[data-testid="content-text-smaller"]').trigger("click")
    expect(size()).toBe("12")
    wrapper.unmount()

    const reopened = mountPanel()
    await flushPromises()
    expect(reopened.get('[data-testid="content-editor"]').attributes("data-font-size")).toBe("12")
    reopened.unmount()
  })

  it("keeps Save on one line at its own size, so narrowing the panel cannot grow the head", async () => {
    vi.spyOn(ConnectorsService, "readEditorContent").mockResolvedValue(editorAnswer())

    const wrapper = mountPanel()
    await flushPromises()

    // A default button wraps its label under its icon when squeezed, and the
    // head grew by the button's height as the panel narrowed.
    const save = wrapper.get('[data-testid="content-save"]')
    expect(save.classes()).toContain("content-panel__save")
    expect(save.find(".q-btn__content").classes()).toContain("no-wrap")
    wrapper.unmount()
  })

  it("offers the text size for a file that cannot be written, and stops at the largest", async () => {
    saveEditorFontSize(MAX_EDITOR_FONT_SIZE)
    vi.spyOn(ConnectorsService, "readEditorContent").mockResolvedValue(
      editorAnswer({ writable: false, version: null, truncated: true, reason: "Too large to edit." })
    )

    const wrapper = mountPanel()
    await flushPromises()

    expect(wrapper.find('[data-testid="content-save"]').exists()).toBe(false)
    expect(wrapper.get('[data-testid="content-editor"]').attributes("data-font-size")).toBe(
      String(MAX_EDITOR_FONT_SIZE)
    )
    expect(wrapper.get('[data-testid="content-text-larger"]').attributes("disabled")).toBeDefined()
    await wrapper.get('[data-testid="content-text-smaller"]').trigger("click")
    expect(wrapper.get('[data-testid="content-editor"]').attributes("data-font-size")).toBe(
      String(MAX_EDITOR_FONT_SIZE - 1)
    )
  })

  it("saves under the version it loaded and edits on from the one it is given", async () => {
    vi.spyOn(ConnectorsService, "readEditorContent").mockResolvedValue(editorAnswer())
    const save = vi
      .spyOn(ConnectorsService, "updateContent")
      .mockResolvedValueOnce({ data: { version: "version-two" } } as never)
      .mockResolvedValueOnce({ data: { version: "version-three" } } as never)

    const wrapper = mountPanel()
    await flushPromises()
    // Nothing has changed yet, so there is nothing to save.
    expect(wrapper.get('[data-testid="content-save"]').attributes("disabled")).toBeDefined()

    await wrapper.get('[data-testid="content-editor"]').setValue("print('after')\n")
    await wrapper.get('[data-testid="content-save"]').trigger("click")
    await flushPromises()

    expect(save).toHaveBeenNthCalledWith(
      1,
      expect.objectContaining({
        body: { node_id: "worker.py", text: "print('after')\n", version: "version-one" },
      })
    )
    // Saved, the button goes quiet again: it alone says there is a change.
    expect(wrapper.get('[data-testid="content-save"]').attributes("disabled")).toBeDefined()

    await wrapper.get('[data-testid="content-editor"]').setValue("print('again')\n")
    await wrapper.get('[data-testid="content-save"]').trigger("click")
    await flushPromises()

    expect(save).toHaveBeenNthCalledWith(
      2,
      expect.objectContaining({
        body: { node_id: "worker.py", text: "print('again')\n", version: "version-two" },
      })
    )
  })

  it("keeps the draft and offers a reload when the file moved on underneath", async () => {
    vi.spyOn(ConnectorsService, "readEditorContent").mockResolvedValue(editorAnswer())
    vi.spyOn(ConnectorsService, "updateContent").mockRejectedValue(
      failure(409, "The file changed or was deleted; reload it and try again")
    )

    const wrapper = mountPanel()
    await flushPromises()
    await wrapper.get('[data-testid="content-editor"]').setValue("print('mine')\n")
    await wrapper.get('[data-testid="content-save"]').trigger("click")
    await flushPromises()

    expect(wrapper.get('[data-testid="content-save-error"]').text()).toContain("reload it")
    expect(wrapper.find('[data-testid="content-reload"]').exists()).toBe(true)
    // The edit is still on screen: the failure took nothing away.
    expect(wrapper.get('[data-testid="content-editor"]').element).toHaveProperty(
      "value",
      "print('mine')\n"
    )
  })

  it("says why a file cannot be written and offers no save at all", async () => {
    vi.spyOn(ConnectorsService, "readEditorContent").mockResolvedValue(
      editorAnswer({
        writable: false,
        version: null,
        truncated: true,
        reason: "Files larger than 4 MB are shown as a preview and cannot be edited here.",
      })
    )

    const wrapper = mountPanel()
    await flushPromises()

    expect(wrapper.get('[data-testid="content-notice"]').text()).toContain("cannot be edited")
    expect(wrapper.find('[data-testid="content-save"]').exists()).toBe(false)
    expect(wrapper.get('[data-testid="content-editor"]').attributes("readonly")).toBeDefined()
  })

  it("offers the table only for a node whose source says it has one", async () => {
    vi.spyOn(ConnectorsService, "readEditorContent").mockResolvedValue(editorAnswer())

    const text = mountPanel()
    await flushPromises()
    expect(text.find('[data-testid="content-view-table"]').exists()).toBe(false)

    const json = mountPanel({
      nodeId: "people.json",
      title: "people.json",
      representation: "json",
      tableTitle: "View as table",
    })
    await flushPromises()
    await json.get('[data-testid="content-view-table"]').trigger("click")

    expect(openRows).toHaveBeenCalledWith(expect.objectContaining({ nodeId: "people.json" }))
  })

  it("opens a JSON file's cards in a tab of their own, as the table opens (D535)", async () => {
    vi.spyOn(ConnectorsService, "readEditorContent").mockResolvedValue(editorAnswer())

    const text = mountPanel()
    await flushPromises()
    expect(text.find('[data-testid="content-view-cards"]').exists()).toBe(false)

    const json = mountPanel({
      nodeId: "people.json",
      title: "people.json",
      representation: "json",
      cardsTitle: "View as cards",
    })
    await flushPromises()
    await json.get('[data-testid="content-view-cards"]').trigger("click")

    expect(openRepresentation).toHaveBeenCalledWith(
      expect.objectContaining({
        nodeId: "people.json",
        representations: [{ kind: "cards", title: "View as cards" }],
      })
    )
  })

  it("refuses to re-read a file that has unsaved changes", async () => {
    const open = vi.spyOn(ConnectorsService, "readEditorContent").mockResolvedValue(editorAnswer())

    const wrapper = mountPanel()
    await flushPromises()
    await wrapper.get('[data-testid="content-editor"]').setValue("print('mine')\n")

    expect(await registry.reload(panelId)).toBe(true)
    await flushPromises()

    expect(open).toHaveBeenCalledTimes(1)
    expect(wrapper.get('[data-testid="content-editor"]').element).toHaveProperty(
      "value",
      "print('mine')\n"
    )
  })

  it("keeps quiet about an unsaved change when the source asked for the reload (D303)", async () => {
    const open = vi.spyOn(ConnectorsService, "readEditorContent").mockResolvedValue(editorAnswer())

    const wrapper = mountPanel()
    await flushPromises()
    await wrapper.get('[data-testid="content-editor"]').setValue("print('mine')\n")
    const said = notices().entries.value.length

    await registry.reload(panelId, "live")
    await flushPromises()

    expect(open).toHaveBeenCalledTimes(1)
    expect(notices().entries.value.length).toBe(said)
    expect(wrapper.get('[data-testid="content-editor"]').element).toHaveProperty(
      "value",
      "print('mine')\n"
    )

    // Pressed by a person, the reason it did not reload is said.
    await registry.reload(panelId)
    expect(notices().entries.value.length).toBe(said + 1)
  })

  it("reads a clean document again when the source says it changed (D303)", async () => {
    const open = vi.spyOn(ConnectorsService, "readEditorContent")
      .mockResolvedValueOnce(editorAnswer())
      .mockResolvedValueOnce(editorAnswer({ text: "print('theirs')\n", version: "version-two" }))

    const wrapper = mountPanel()
    await flushPromises()

    await registry.reload(panelId, "live")
    await flushPromises()

    expect(open).toHaveBeenCalledTimes(2)
    expect(wrapper.get('[data-testid="content-editor"]').element).toHaveProperty(
      "value",
      "print('theirs')\n"
    )
  })
})
