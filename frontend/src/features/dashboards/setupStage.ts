/**
 * What the dashboards card says about the store, from the status the server
 * gave. One of four stages; `ready` never reaches this.
 */

import type { StoreStatus } from "@/client"
import { t } from "@/shared/i18n"

export type SetupStage =
  | { kind: "offer"; canStart: boolean; startReason: string | null }
  | { kind: "wait"; mayRequest: boolean; requested: boolean }
  | { kind: "starting"; step: string; progress: number | null }
  | {
      kind: "trouble"
      message: string
      canStart: boolean
      canRemove: boolean
      mayRequest: boolean
      requested: boolean
    }

export function setupStage(status: StoreStatus): SetupStage {
  const canStart = status.may_set_up && status.start?.available === true
  // The ask to the administrator (D554): offered to anybody who cannot set the
  // store up themselves, and already asked is a state of its own.
  const mayRequest = status.may_request === true
  const requested = status.requested === true
  if (status.state === "starting") {
    const job = status.job
    const count = job?.step_count ?? 0
    return {
      kind: "starting",
      step: job?.step ? t("dashboards.setup.now", { step: job.step }) : t("dashboards.setup.waiting"),
      progress: count > 0 ? (job?.step_index ?? 0) / count : null,
    }
  }
  if (status.state === "failed") {
    return {
      kind: "trouble",
      message: t("dashboards.setup.start_failed_message", {
        message: status.message ?? t("dashboards.setup.job_failed"),
      }),
      canStart,
      canRemove: false,
      mayRequest,
      requested,
    }
  }
  if (status.state === "unreachable") {
    return {
      kind: "trouble",
      message: status.message ?? t("dashboards.setup.not_answering"),
      canStart: false,
      // A store gone for good is taken away the way a working one is. There is
      // no ask here: the store exists, and what it needs is the administrator's
      // hands, not a setup that has not happened.
      canRemove: status.may_set_up,
      mayRequest: false,
      requested: false,
    }
  }
  if (!status.may_set_up) return { kind: "wait", mayRequest, requested }
  return {
    kind: "offer",
    canStart,
    startReason: canStart ? null : (status.start?.reason ?? t("dashboards.setup.cannot_start")),
  }
}
