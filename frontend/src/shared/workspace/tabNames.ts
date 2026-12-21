import { ref } from "vue"
import type { InjectionKey, Ref } from "vue"

import type { NodeId } from "./model"

/**
 * Whether tab strips show every name, and which strips now draw a tab as its
 * icon alone.
 *
 * Provided by whoever owns the preference — the engine only reads `expanded`
 * and reports back through `reportIconTabs`, so what remembering it means
 * (per browser, per server, per person) stays the feature's business. Absent
 * a provider the strips behave as they always have: names give way.
 */
export interface TabNamesControl {
  /** Show every tab's name, wrapping onto new lines rather than shrinking. */
  expanded: Ref<boolean>
  /** The strips that currently draw at least one tab as its icon alone. */
  iconOnlyStrips: Ref<ReadonlySet<NodeId>>
  reportIconTabs(leafId: NodeId, iconOnly: boolean): void
  toggleExpanded(): void
}

export const tabNamesKey: InjectionKey<TabNamesControl> = Symbol("workspace-tab-names")

export function createTabNamesControl(
  initial: boolean,
  onToggle?: (expanded: boolean) => void,
): TabNamesControl {
  const expanded = ref(initial)
  const iconOnlyStrips = ref<ReadonlySet<NodeId>>(new Set())
  return {
    expanded,
    iconOnlyStrips,
    reportIconTabs(leafId, iconOnly) {
      if (iconOnly === iconOnlyStrips.value.has(leafId)) return
      const next = new Set(iconOnlyStrips.value)
      if (iconOnly) next.add(leafId)
      else next.delete(leafId)
      iconOnlyStrips.value = next
    },
    toggleExpanded() {
      expanded.value = !expanded.value
      onToggle?.(expanded.value)
    },
  }
}
