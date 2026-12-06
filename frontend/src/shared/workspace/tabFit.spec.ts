import { describe, expect, it } from "vitest"

import { iconOnlyHover, namesGiveWay } from "./tabFit"

describe("which tabs give up their names first", () => {
  it("takes the tab brought forward longest ago first and never the active one", () => {
    expect(namesGiveWay(["a", "b", "c", "d"], ["c", "a", "b", "d"], "d")).toEqual(["c", "a", "b"])
  })

  it("puts a tab never brought forward before every kept one, left to right", () => {
    expect(namesGiveWay(["a", "b", "c", "d"], ["d", "a"], "a")).toEqual(["b", "c", "d"])
  })

  it("passes over a kept tab the strip no longer shows", () => {
    expect(namesGiveWay(["a", "b"], ["gone", "b", "a"], "a")).toEqual(["b"])
  })
})

describe("the hover text of a tab drawn as its icon", () => {
  it("names the tab when the look has nothing more to say", () => {
    expect(iconOnlyHover({ title: "pg-lab", icon: "db", iconTooltip: "pg-lab" })).toBe("pg-lab")
  })

  it("says whose a table is, since two `users` are otherwise one icon", () => {
    expect(iconOnlyHover({ title: "users", icon: "grid_on", iconTooltip: "local pg" })).toBe("users · local pg")
  })

  it("prefers the subtitle the tab would have shown", () => {
    expect(iconOnlyHover({ title: "users", icon: "grid_on", subtitle: "shop", iconTooltip: "x" })).toBe("users · shop")
  })
})
