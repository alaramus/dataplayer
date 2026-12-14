import type { UpdateState } from "@/client"

/**
 * What the update screen may offer, from what the server answered (D553).
 *
 * The server decides: this only reads its answer. `can_update` is the
 * place's, `update_available` the check's — a press is offered only where
 * both say yes.
 */

/** The command an internet installation is told to run by hand (D553). */
export const UPDATE_COMMAND = "docker compose pull && docker compose up -d"

/** Whether a newer version is known and this installation may take it here. */
export function canStartUpdate(state: UpdateState): boolean {
  return state.can_update && state.update_available === true && state.latest_version != null
}

/** The version a press would install, where one is on offer. */
export function targetOf(state: UpdateState): string | null {
  return canStartUpdate(state) ? (state.latest_version ?? null) : null
}
