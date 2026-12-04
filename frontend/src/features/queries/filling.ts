import type { WorkspaceActions } from "@/features/workspace/state"
import { newId } from "@/shared/ids"

import { emptyDraft, writeDraft } from "./draft"

/**
 * Text a console is opened before it has (D537).
 *
 * An action that puts the server's text into a new console opens the console
 * at the press and hands it the answer still on its way: the tab is the sign
 * that something happened, and it says it is waiting until the text lands.
 * Held in memory only, by draft id: a promise is not something a layout can
 * restore, and a reload in between leaves the console empty, as it would be
 * after any reload of a console nobody kept.
 */
interface Filling {
  text: Promise<string>
  /** What the console says if the answer never comes, with the server's reason when it has one. */
  failed: string
}

const fillings = new Map<string, Filling>()

/** The text a console with this draft id is still waiting for; taken once. */
export function takeFilling(draftId: string): Filling | undefined {
  const found = fillings.get(draftId)
  fillings.delete(draftId)
  return found
}

/**
 * Open a console for `connectorId` now, and put `text` into it when it comes.
 * A failure is said in the console, where the text would have been.
 */
export function openConsoleFilledBy(
  workspace: Pick<WorkspaceActions, "openQueryDraft">,
  target: { connectorId: string; connectorName: string | null; title: string | null },
  text: Promise<string>,
  failed: string
): void {
  // A console nobody has kept: nothing goes into the library (D65).
  const draftId = newId()
  writeDraft(draftId, emptyDraft(target.title))
  fillings.set(draftId, { text, failed })
  // Read by the console; marked handled here so a console closed before the
  // answer does not leave an unhandled rejection behind.
  text.catch(() => undefined)
  workspace.openQueryDraft({ draftId, ...target })
}
