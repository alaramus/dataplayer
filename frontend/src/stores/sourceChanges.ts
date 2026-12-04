import { defineStore } from "pinia"
import { ref } from "vue"

/**
 * That something changed the structure of a connection, and when.
 *
 * A moment in time, so a panel that built its own list can notice it is out of
 * date: the catalog keeps its rows in a ref rather than in the query cache, so
 * emptying that cache is not enough, and a console that dropped a table is in
 * another panel entirely (D66). Which branches changed is not said here; what
 * a transfer made is, so the catalog that reads again can mark it (D536).
 */
export const useSourceChangesStore = defineStore("sourceChanges", () => {
  const changedAt = ref<Record<string, number>>({})
  const madeAt = new Map<string, { at: number; made: readonly string[] }>()

  function announce(connectorId: string, made: readonly string[] = []) {
    // A new object rather than a mutated one, so a watcher on one connection's
    // entry sees the change without watching the whole map deeply.
    const at = Math.max(Date.now(), (changedAt.value[connectorId] ?? 0) + 1)
    madeAt.set(connectorId, { at, made })
    changedAt.value = { ...changedAt.value, [connectorId]: at }
    return at
  }

  function lastChange(connectorId: string): number {
    return changedAt.value[connectorId] ?? 0
  }

  /** What the change at that moment made, if it said. */
  function madeBy(connectorId: string, at: number): readonly string[] {
    const said = madeAt.get(connectorId)
    return said !== undefined && said.at === at ? said.made : []
  }

  return { changedAt, announce, lastChange, madeBy }
})
