import { computed, onBeforeUnmount, ref, watch } from "vue"
import type { Ref } from "vue"

import { t } from "@/shared/i18n"
import { notices } from "@/shared/notifications"
import { useOperations } from "@/shared/operations"
import type { OperationHandle, Operations } from "@/shared/operations"

import {
  chromeEngine,
  needsUserGesture,
  notSupported,
} from "./engine"
import type { DetectedLanguage, TranslationEngine } from "./engine"
import {
  AUTO_SOURCE,
  DETECTION_CONFIDENCE_FLOOR,
  effectiveSourceOf,
  normalizeLanguage,
  sameLanguage,
  translationLanguageName,
} from "./languages"

/**
 * One translation, run again whenever its text or languages move (D556).
 *
 * The session is the whole of the browser engine's etiquette in one place:
 * detection before translation where the source is automatic, a download
 * asked for in the user's own gesture where Chrome insists on one, and
 * progress in Activity while a language pack downloads — the windows draw
 * it, this runs it. Anything that finishes after the text or a language
 * has moved on is stale and dropped, by a sequence number each run takes.
 */

export type TranslationStatus =
  | "idle"
  | "working"
  | "done"
  | "same-language"
  | "needs-download"
  | "low-confidence"
  | "unsupported"
  | "error"

/** What a failed run failed at, so the window can say which thing happened. */
export type TranslationFailure = "detection" | "pair" | "download" | "translation"

export interface TranslationOutcome {
  text: string
  /** The concrete source language the translation was made from. */
  sourceLanguage: string
  targetLanguage: string
  detected: DetectedLanguage | null
}

export interface TranslationSessionOptions {
  text: Ref<string>
  /** "auto" or a concrete language. */
  source: Ref<string>
  /** A concrete target language. */
  target: Ref<string>
  engine?: TranslationEngine
  operations?: Operations
  /** How long typing settles before a run; 0 runs on every change. */
  debounceMs?: number
  onTranslated?: (outcome: TranslationOutcome) => void
}

export function useTranslationSession(options: TranslationSessionOptions) {
  const engine = options.engine ?? chromeEngine
  const operations = options.operations ?? useOperations()
  const debounceMs = options.debounceMs ?? 0

  const result = ref("")
  const status = ref<TranslationStatus>("idle")
  const busy = computed(() => status.value === "working")
  /** Download progress of the pack being fetched, where one is. */
  const progress = ref<number | null>(null)
  const detected = ref<DetectedLanguage | null>(null)
  /** The concrete source of the last run, for speaking the original. */
  const effectiveSource = ref<string | null>(null)
  /** What a "Download" press in the window would fetch, where it waits. */
  const downloadNeeded = ref<{ source: string; target: string } | null>(null)
  /** Whether the browser has no detector, so a manual source is the answer. */
  const detectorUnsupported = ref(false)
  /** What the last failed run failed at, where it failed. */
  const failure = ref<TranslationFailure | null>(null)

  let sequence = 0
  let lastKey: string | null = null
  let pause: ReturnType<typeof setTimeout> | undefined
  let activity: { handle: OperationHandle; key: string; label: string } | null = null

  const current = () => sequence

  function activityFor(key: string, label: string, detail: string) {
    if (activity !== null && activity.key === key) return activity.handle
    settleActivity("cancelled")
    const handle = operations.start(label, 1)
    void handle.next(detail)
    activity = { handle, key, label }
    return handle
  }

  function settleActivity(state: "succeeded" | "failed" | "cancelled", detail = "") {
    if (activity === null) return
    const { handle, label } = activity
    activity = null
    // A local operation's ending is said by whoever started it (D181): the
    // download leaves Working, and its ending stands in Recent without a
    // card of its own. A cancelled one — abandoned for a newer text — says
    // nothing, or every language change mid-download would speak.
    if (state === "succeeded") {
      const message = detail || t("translate.activity.downloaded")
      handle.finish(message)
      notices().record(
        { tone: "success", title: label, message, action: null },
        { id: `operation:${handle.id}`, card: false }
      )
    } else if (state === "failed") {
      const message = detail || t("translate.activity.download_failed")
      handle.fail(message)
      notices().record(
        { tone: "error", title: label, message, action: null },
        { id: `operation:${handle.id}`, card: false }
      )
    } else {
      operations.stop(handle.id)
      handle.finish(detail)
    }
  }

  function pairNames(source: string, target: string): string {
    return `${translationLanguageName(source)} → ${translationLanguageName(target)}`
  }

  function downloading(
    my: number,
    kind: "translator" | "detector",
    source: string,
    target: string
  ): (fraction: number) => void {
    return (fraction) => {
      if (my !== current()) return
      progress.value = fraction
      const key = kind === "translator" ? `translate:${source}->${target}` : "detect"
      const label =
        kind === "translator"
          ? t("translate.activity.downloading_pair", { pair: pairNames(source, target) })
          : t("translate.activity.downloading_detector")
      const detail =
        kind === "translator"
          ? t("translate.activity.downloading_pair_detail", { pair: pairNames(source, target) })
          : t("translate.activity.downloading_detector_detail")
      activityFor(key, label, detail).setProgress(fraction)
    }
  }

  function finishDownload(my: number) {
    if (my !== current()) return
    progress.value = null
    settleActivity("succeeded")
  }

  function failDownload(my: number) {
    if (my !== current()) return
    progress.value = null
    settleActivity("failed")
  }

  async function run(force = false): Promise<void> {
    const text = options.text.value
    const sourceChoice = options.source.value
    const target = normalizeLanguage(options.target.value)
    const key = `${sourceChoice}\0${target}\0${text}`

    if (text.trim() === "") {
      sequence += 1
      lastKey = null
      result.value = ""
      status.value = "idle"
      detected.value = null
      effectiveSource.value = null
      downloadNeeded.value = null
      detectorUnsupported.value = false
      failure.value = null
      progress.value = null
      settleActivity("cancelled")
      return
    }
    // The same text in the same languages again — a language restored, a
    // watcher firing twice — is the translation already on screen.
    if (!force && key === lastKey && ["done", "same-language", "working"].includes(status.value)) {
      return
    }
    sequence += 1
    const my = sequence
    lastKey = key
    status.value = "working"
    progress.value = null
    downloadNeeded.value = null
    detectorUnsupported.value = false
    failure.value = null
    detected.value = null
    // The run this one replaces may still have a download standing in
    // Activity; it is not the one finishing any more.
    settleActivity("cancelled")

    const stale = () => my !== current()
    // Where an unwrapped failure came from, for the window's wording.
    let stage: TranslationFailure = "detection"

    try {
      let source: string | null = effectiveSourceOf(sourceChoice, null)
      if (sourceChoice === AUTO_SOURCE) {
        source = null
        if (!engine.detectorSupported) {
          detectorUnsupported.value = true
          status.value = "low-confidence"
          effectiveSource.value = null
          return
        }
        const availability = await engine.detectorAvailability()
        if (stale()) return
        if (availability === "unavailable") {
          detectorUnsupported.value = true
          status.value = "low-confidence"
          return
        }
        let detector
        try {
          detector = await engine.createDetector(downloading(my, "detector", "", target))
        } catch (cause) {
          failDownload(my)
          if (stale()) return
          if (needsUserGesture(cause)) {
            status.value = "needs-download"
            downloadNeeded.value = { source: AUTO_SOURCE, target }
          } else {
            status.value = "unsupported"
            failure.value = "detection"
          }
          return
        }
        finishDownload(my)
        if (stale()) return
        const ranked = await engine.detect(detector, text.slice(0, 10_000))
        if (stale()) return
        const top = ranked[0] ?? null
        detected.value = top === null ? null : { ...top, language: normalizeLanguage(top.language) }
        if (top === null || top.confidence < DETECTION_CONFIDENCE_FLOOR) {
          effectiveSource.value = detected.value?.language ?? null
          status.value = "low-confidence"
          return
        }
        source = normalizeLanguage(top.language)
      }
      if (source === null || source === "") {
        status.value = "low-confidence"
        return
      }
      effectiveSource.value = source
      if (sameLanguage(source, target)) {
        result.value = text
        status.value = "same-language"
        options.onTranslated?.({ text, sourceLanguage: source, targetLanguage: target, detected: detected.value })
        return
      }
      if (!engine.supported) {
        status.value = "unsupported"
        return
      }
      const availability = await engine.translatorAvailability(source, target)
      if (stale()) return
      if (availability === "unavailable") {
        status.value = "unsupported"
        failure.value = "pair"
        return
      }
      let translator
      try {
        translator = await engine.createTranslator(source, target, downloading(my, "translator", source, target))
      } catch (cause) {
        failDownload(my)
        if (stale()) return
        if (needsUserGesture(cause)) {
          status.value = "needs-download"
          downloadNeeded.value = { source, target }
        } else if (notSupported(cause)) {
          status.value = "unsupported"
          failure.value = "pair"
        } else {
          status.value = "error"
          failure.value = "download"
        }
        return
      }
      finishDownload(my)
      if (stale()) return
      stage = "translation"
      const translated = await engine.translate(translator, text)
      if (stale()) return
      result.value = translated
      status.value = "done"
      options.onTranslated?.({ text, sourceLanguage: source, targetLanguage: target, detected: detected.value })
    } catch {
      failDownload(my)
      if (stale()) return
      status.value = "error"
      failure.value = stage
    }
  }

  function schedule() {
    clearTimeout(pause)
    if (debounceMs <= 0) {
      void run()
      return
    }
    pause = setTimeout(() => void run(), debounceMs)
  }

  watch(
    [options.text, options.source, options.target],
    () => schedule(),
    { immediate: true }
  )

  onBeforeUnmount(() => {
    clearTimeout(pause)
    sequence += 1
    settleActivity("cancelled")
  })

  return {
    result,
    status,
    busy,
    progress,
    detected,
    effectiveSource,
    downloadNeeded,
    detectorUnsupported,
    failure,
    run: () => run(true),
  }
}

export type TranslationSession = ReturnType<typeof useTranslationSession>
