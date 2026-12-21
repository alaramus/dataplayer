import { ref } from "vue"
import type { InjectionKey, Ref } from "vue"

/**
 * Whether tab strips show every name.
 *
 * Provided by whoever owns the preference — the engine only reads
 * `expanded`, so what remembering it means (per browser, per server, per
 * person) stays the feature's business. Absent a provider the strips behave
 * as they always have: names give way.
 */
export interface TabNamesControl {
  /** Show every tab's name, wrapping onto new lines rather than shrinking. */
  expanded: Ref<boolean>
  toggleExpanded(): void
}

export const tabNamesKey: InjectionKey<TabNamesControl> = Symbol("workspace-tab-names")

export function createTabNamesControl(
  initial: boolean,
  onToggle?: (expanded: boolean) => void,
): TabNamesControl {
  const expanded = ref(initial)
  return {
    expanded,
    toggleExpanded() {
      expanded.value = !expanded.value
      onToggle?.(expanded.value)
    },
  }
}
