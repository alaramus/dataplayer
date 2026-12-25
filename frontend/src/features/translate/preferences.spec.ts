import { mount } from "@vue/test-utils"
import { beforeEach, describe, expect, it, vi } from "vitest"
import { defineComponent, h, ref } from "vue"

const saved = vi.hoisted(() => vi.fn(async (body: Record<string, unknown>) => body))

vi.mock("@/features/preferences/api", () => ({
  usePreferences: () => ({
    data: ref({ translation_source: "auto", translation_target: "interface" }),
  }),
  useUpdatePreferences: () => ({
    mutateAsync: saved,
    isPending: ref(false),
    onSuccess: undefined,
  }),
}))

import { TRANSLATION_LANGUAGES } from "./languages"
import { useTranslationPreferences } from "./preferences"

function mountChoice() {
  const mounted: { choice?: ReturnType<typeof useTranslationPreferences> } = {}
  const Root = defineComponent({
    setup() {
      mounted.choice = useTranslationPreferences()
      return () => h("div")
    },
  })
  mount(Root)
  if (mounted.choice === undefined) throw new Error("no choice")
  return mounted.choice
}

beforeEach(() => {
  saved.mockClear()
})

describe("the translation preferences", () => {
  it("offers automatic, the interface and the browser beside the languages", () => {
    const choice = mountChoice()
    expect(choice.sourceOptions.value[0]).toMatchObject({ value: "auto" })
    expect(choice.sourceOptions.value.map((one) => one.value)).toContain("ru")
    expect(choice.targetOptions.value.map((one) => one.value)).toEqual([
      "interface",
      "browser",
      ...TRANSLATION_LANGUAGES,
    ])
    expect(choice.sourceOptions.value.map((one) => one.value)).toContain("zh-Hant")
  })

  it("saves a choice on the account, and leaves an unchanged one alone", async () => {
    const choice = mountChoice()
    await choice.chooseSource("auto")
    expect(saved).not.toHaveBeenCalled()

    await choice.chooseSource("de")
    expect(saved).toHaveBeenCalledWith({ translation_source: "de" })
    await choice.chooseTarget("browser")
    expect(saved).toHaveBeenCalledWith({ translation_target: "browser" })
  })
})
