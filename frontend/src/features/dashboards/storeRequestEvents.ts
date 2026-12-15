import { useQueryClient } from "@tanstack/vue-query"
import { getCurrentScope, onScopeDispose } from "vue"

import { t } from "@/shared/i18n"
import { realtime } from "@/shared/realtime/client"

import { storeRequestsKey, storeStatusKey } from "./api"

/**
 * Hearing that somebody asked for the metrics store, or that an ask was
 * declined.
 *
 * The row in the database is the record; this is the tap on the shoulder, so
 * nothing here stores anything. What is missed while offline is still waiting
 * in the list. See D554.
 */
export const STORE_REQUESTS_TOPIC = "metrics.store_requests"

/** One event, as the server sends it. See app/metrics/store_topic.py. */
export interface StoreRequestEvent {
  kind: "asked" | "answered"
  request_id: string
  person: string
  outcome?: "declined" | null
}

export function isStoreRequestEvent(payload: unknown): payload is StoreRequestEvent {
  return (
    typeof payload === "object" &&
    payload !== null &&
    "kind" in payload &&
    "request_id" in payload &&
    "person" in payload
  )
}

/**
 * What to say about one event. A refusal is worded without a reason on
 * purpose: there is none to give, because a reason is a conversation between
 * people rather than a field in a form (D61).
 */
export function wordingOf(event: StoreRequestEvent): string {
  if (event.kind === "asked") return t("dashboards.setup.asked_title", { person: event.person })
  return t("dashboards.setup.event_declined", { person: event.person })
}

export interface StoreRequestEventHandlers {
  /** Somebody is waiting for the store to be set up. */
  onAsked: (event: StoreRequestEvent) => void
  /** An ask of the caller's was declined. */
  onAnswered: (event: StoreRequestEvent) => void
}

/**
 * Watch for both, for as long as the caller lives.
 *
 * Called once, from the workspace, like the access-request subscription
 * beside it: the administrator must hear from any screen, and the asker must
 * hear the answer where they are. The queries that would now be stale are
 * refreshed here rather than by each screen.
 */
export function useStoreRequestEvents(handlers: StoreRequestEventHandlers) {
  const queryClient = useQueryClient()

  const stop = realtime().subscribe(STORE_REQUESTS_TOPIC, (payload) => {
    if (!isStoreRequestEvent(payload)) return
    if (payload.kind === "asked") {
      void queryClient.invalidateQueries({ queryKey: storeRequestsKey })
      void queryClient.invalidateQueries({ queryKey: storeStatusKey })
      handlers.onAsked(payload)
      return
    }
    void queryClient.invalidateQueries({ queryKey: storeStatusKey })
    void queryClient.invalidateQueries({ queryKey: storeRequestsKey })
    handlers.onAnswered(payload)
  })

  // Released with the component that asked, as in useAccessRequestEvents.
  if (getCurrentScope()) onScopeDispose(stop)

  return { stop }
}
