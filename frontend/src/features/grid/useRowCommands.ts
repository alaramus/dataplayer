import { computed } from "vue"
import type { Ref } from "vue"

import type { RowCommand } from "@/client"
import { reloadedBy, toCommands } from "@/features/catalog/actions"
import type { ActionCommand, ActionOutcome } from "@/features/catalog/actions"
import { useNodeActions } from "@/features/catalog/api"
import { messageOf } from "@/shared/api/errors"
import { t } from "@/shared/i18n"
import { useConfirm, useToast } from "@/shared/ui"
import { useSourceChangesStore } from "@/stores/sourceChanges"

import { useRunRowCommand } from "./api"
import { commandOutcome, commandQuestion } from "./rowCommands"

/**
 * Running a command over one row (D70), asked the same way wherever the row
 * is drawn: in the corner of a grid's row or in the head of its card (D543).
 * `refresh` reads the page again past the cache, since the row the command ran
 * on is what changed and the buttons are drawn from it.
 */
export function useRowCommandRunner(
  connectorId: Ref<string>,
  nodeId: Ref<string>,
  refresh: () => Promise<void>
) {
  const run = useRunRowCommand(connectorId)
  const changes = useSourceChangesStore()
  const confirm = useConfirm()
  const toast = useToast()

  async function runCommand(command: RowCommand, key: string) {
    if (command.destructive) {
      const accepted = await confirm({
        title: commandQuestion(command, key),
        message: command.description,
        confirmLabel: command.title,
        danger: true,
      })
      if (!accepted) return
    }
    try {
      const outcome = commandOutcome(
        await run.mutateAsync({ node_id: nodeId.value, name: command.name, keys: [key] })
      )
      // An extension installed here brings schemas and types with it, and the
      // catalog column holds its rows itself. Which commands leave the source
      // different is the source's own answer, carried on the command (D66).
      if (command.changes_structure) changes.announce(connectorId.value)
      if (outcome.failed) toast.error(outcome.text)
      else toast.success(outcome.text)
      // An extension that has just been installed must stop offering to be
      // installed again, and its button is drawn from the row.
      await refresh()
    } catch (cause) {
      toast.error(messageOf(cause, t("grid.row_command.failed", { command: command.title })))
    }
  }

  return { runCommand, pending: run.isPending }
}

/**
 * What the source offers to do to this node from above its own rows (D79).
 *
 * The same actions the catalog menu holds, asked the same way; which of them
 * belong here is the source's answer and not a name this side knows. A new
 * role is asked for over the list of roles, where the rows it joins are, read
 * as a table or as cards (D543).
 */
export function useActionsOverRows(
  connectorId: Ref<string>,
  nodeId: Ref<string>,
  refresh: () => Promise<void>
) {
  const changes = useSourceChangesStore()
  const nodeActions = useNodeActions(connectorId, computed(() => [nodeId.value]))
  const actions = computed<ActionCommand[]>(() =>
    toCommands(
      (nodeActions.data.value ?? []).filter(
        (action) => action.offered_in === "rows" && action.applicable
      )
    )
  )

  /**
   * Not to say what happened: the window said it, in the source's own words.
   * What is left is the page — a role added to this list names no branch of
   * the catalog to re-read (D79), so nothing else on screen would show it.
   */
  async function done(outcome: ActionOutcome) {
    if (outcome.done.length === 0) return
    if (reloadedBy(outcome).length > 0) changes.announce(connectorId.value)
    await refresh()
  }

  return { actions, done }
}
