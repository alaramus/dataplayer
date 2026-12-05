import { getCurrentScope, onScopeDispose, ref } from "vue"

import { voiceLanguage } from "./languages"

/**
 * The voices of this browser's speech synthesis.
 *
 * Read here and nowhere else: the list arrives after the page — Chrome's
 * first read is usually empty — so it is watched through `voiceschanged`
 * rather than taken once. Where there is no synthesis at all there are no
 * voices either; dictation's recogniser is the same kind of absence.
 */
export function speechSupported(): boolean {
  return (
    typeof window !== "undefined" &&
    typeof window.speechSynthesis === "object" &&
    typeof window.speechSynthesis.getVoices === "function"
  )
}

/** A voice as the choice names it: who it is, and which language it reads. */
export function voiceLabel(voice: Pick<SpeechSynthesisVoice, "name" | "lang">): string {
  return voice.lang ? `${voice.name} · ${voice.lang}` : voice.name
}

type Voice = Pick<SpeechSynthesisVoice, "voiceURI" | "lang" | "default">

/**
 * The voice reading `language`: the one chosen for it while this browser
 * still has it, else the browser's default when that speaks the language,
 * else the first that does. Undefined when none does.
 */
export function pickVoice<V extends Voice>(
  voices: readonly V[],
  language: string,
  chosen: string
): V | undefined {
  const speaking = voices.filter((one) => voiceLanguage(one.lang) === language)
  return (
    speaking.find((one) => chosen !== "" && one.voiceURI === chosen) ??
    speaking.find((one) => one.default) ??
    speaking[0]
  )
}

/** The languages this browser has a voice for. */
export function voiceLanguages(voices: readonly Pick<SpeechSynthesisVoice, "lang">[]): string[] {
  return [...new Set(voices.map((one) => voiceLanguage(one.lang)).filter(Boolean))]
}

export function availableVoices(): SpeechSynthesisVoice[] {
  if (!speechSupported()) return []
  try {
    return [...window.speechSynthesis.getVoices()]
  } catch {
    return []
  }
}

export function useVoices() {
  const voices = ref<SpeechSynthesisVoice[]>(availableVoices())
  const supported = speechSupported()

  function refresh() {
    voices.value = availableVoices()
  }

  if (supported) {
    window.speechSynthesis.addEventListener("voiceschanged", refresh)
    // Outside any scope — a bare unit test, for one — there is nothing to
    // dispose with, and registering the hook only warns into stderr.
    if (getCurrentScope() !== undefined) {
      onScopeDispose(() => {
        window.speechSynthesis.removeEventListener("voiceschanged", refresh)
      })
    }
  }

  return { voices, supported }
}
