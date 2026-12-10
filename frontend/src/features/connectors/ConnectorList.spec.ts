import { mount } from "@vue/test-utils"
import { describe, expect, it } from "vitest"

import type { ConnectorPublic } from "@/client"

import ConnectorList from "./ConnectorList.vue"

function connector(id: string, name: string, adapterType: string): ConnectorPublic {
  return {
    id,
    name,
    adapter_type: adapterType,
    config: {},
    enabled: true,
    access: "own",
    execution_policy: "confirm_writes",
    allow_third_party_transfer: false,
  }
}

const rows = [
  connector("c1", "shop", "postgres"),
  connector("c2", "cache", "redis"),
  connector("c3", "analytics", "postgres"),
]

function mountList(props: Record<string, unknown>) {
  return mount(ConnectorList, {
    props: { rows, loading: false, ...props },
    global: { stubs: { ConnectorIcon: { template: "<span />" } } },
  })
}

describe("the list of connections", () => {
  it("stands flat, in the order the rows arrived, while grouping is off", () => {
    const wrapper = mountList({})

    expect(wrapper.find('[data-testid="connector-group-postgres"]').exists()).toBe(false)
    expect(wrapper.findAll(".connector-list__row").map((row) => row.text())).toEqual([
      "shop",
      "cache",
      "analytics",
    ])
  })

  it("puts every connection of a type under its heading when grouped", () => {
    const wrapper = mountList({
      groupByType: true,
      typeTitles: new Map([
        ["postgres", "PostgreSQL"],
        ["redis", "Redis"],
      ]),
    })

    expect(wrapper.get('[data-testid="connector-group-postgres"]').text()).toBe("PostgreSQL")
    expect(wrapper.get('[data-testid="connector-group-redis"]').text()).toBe("Redis")
    expect(wrapper.findAll(".connector-list__row").map((row) => row.text())).toEqual([
      "shop",
      "analytics",
      "cache",
    ])
  })

  it("stands a type under its own name while nobody titles it", () => {
    const wrapper = mountList({ groupByType: true })

    expect(wrapper.get('[data-testid="connector-group-postgres"]').text()).toBe("postgres")
  })
})
