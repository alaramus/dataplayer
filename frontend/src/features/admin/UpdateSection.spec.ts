import { mount } from "@vue/test-utils"
import { Quasar } from "quasar"
import { ref } from "vue"
import { beforeEach, describe, expect, it, vi } from "vitest"

import type { UpdateState } from "@/client"
import { windowsApiKey } from "@/shared/windows"

const hooks = vi.hoisted(() => ({
  data: undefined as UpdateState | undefined,
}))

vi.mock("@/features/admin/api", () => ({
  useUpdateState: () => ({ data: ref(hooks.data), isLoading: ref(false) }),
  useCheckUpdate: () => ({ mutateAsync: vi.fn(), isPending: ref(false) }),
  useStartUpdate: () => ({ mutateAsync: vi.fn(), isPending: ref(false) }),
}))

import UpdateSection from "./UpdateSection.vue"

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

function open() {
  return mount(UpdateSection, {
    // useConfirm only stores the window host until a press asks (see
    // AiModelSelect.spec): an empty one is enough to mount.
    global: { plugins: [Quasar], provide: { [windowsApiKey]: {} } },
  })
}

describe("the update screen", () => {
  beforeEach(() => {
    hooks.data = undefined
  })

  it("tells an internet installation to update by hand, command included", () => {
    hooks.data = state({ place: "internet", can_update: false, blocked_reason: "internet" })
    const screen = open()

    const blocked = screen.get('[data-testid="update-blocked-internet"]')
    expect(blocked.text()).toContain("docker compose pull && docker compose up -d")
    expect(screen.find('[data-testid="update-check"]').exists()).toBe(false)
    expect(screen.find('[data-testid="update-start"]').exists()).toBe(false)
  })

  it("tells a checkout installation there is no image to pull", () => {
    hooks.data = state({ place: "checkout", can_update: false, blocked_reason: "checkout" })
    const screen = open()

    expect(screen.get('[data-testid="update-blocked-checkout"]').text()).toContain("checkout")
    expect(screen.find('[data-testid="update-check"]').exists()).toBe(false)
  })

  it("offers the check locally, and a press only once a newer version is known", () => {
    hooks.data = state()
    const screen = open()

    expect(screen.find('[data-testid="update-check"]').exists()).toBe(true)
    expect(screen.find('[data-testid="update-start"]').exists()).toBe(false)
  })

  it("offers the press with its target where a newer version is known", () => {
    hooks.data = state({ latest_version: "1.3.0", update_available: true })
    const screen = open()

    expect(screen.get('[data-testid="update-available"]').text()).toContain("1.3.0")
    expect(screen.find('[data-testid="update-start"]').exists()).toBe(true)
  })
})
