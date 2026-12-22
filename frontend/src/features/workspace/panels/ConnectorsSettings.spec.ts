import { mount } from "@vue/test-utils"
import { describe, expect, it } from "vitest"
import { ref } from "vue"

import type { ConnectorListSettings } from "@/features/connectors/connectorListSettings"

import { workspaceActionsKey } from "../state"
import type { WorkspaceActions } from "../state"
import ConnectorsSettings from "./ConnectorsSettings.vue"

function mountSettings(open: boolean, settings: ConnectorListSettings) {
  return mount(ConnectorsSettings, {
    global: {
      provide: {
        [workspaceActionsKey as symbol]: {
          connectorSettingsOpen: ref(open),
          connectorListSettings: ref(settings),
        } as unknown as WorkspaceActions,
      },
      stubs: {
        AppToggle: {
          props: ["modelValue", "label"],
          emits: ["update:modelValue"],
          template:
            "<button @click=\"$emit('update:modelValue', !modelValue)\">{{ label }}</button>",
        },
        AppCheckbox: {
          props: ["modelValue", "label"],
          emits: ["update:modelValue"],
          template:
            "<button @click=\"$emit('update:modelValue', !modelValue)\">{{ label }}</button>",
        },
      },
    },
  })
}

describe("the settings strip of the list of connections", () => {
  it("is not there while the gear has not slid it out", () => {
    const wrapper = mountSettings(false, { onlyActive: false, groupByType: false, showDataNetwork: true })

    expect(wrapper.find('[data-testid="connectors-settings"]').exists()).toBe(false)
  })

  it("asks for active connections only, and for grouping by type", async () => {
    const settings: ConnectorListSettings = { onlyActive: false, groupByType: false, showDataNetwork: true }
    const wrapper = mountSettings(true, settings)

    const strip = wrapper.get('[data-testid="connectors-settings"]')
    expect(strip.get('[data-testid="connectors-only-active"]').text()).toBe(
      "Only active connections"
    )
    expect(strip.get('[data-testid="connectors-group-by-type"]').text()).toBe("Group by type")

    await strip.get('[data-testid="connectors-only-active"]').trigger("click")
    expect(settings.onlyActive).toBe(true)

    await strip.get('[data-testid="connectors-group-by-type"]').trigger("click")
    expect(settings.groupByType).toBe(true)

    await strip.get('[data-testid="connectors-show-data-network"]').trigger("click")
    expect(settings.showDataNetwork).toBe(false)
  })
})
