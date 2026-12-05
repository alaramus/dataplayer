import { defineStore } from "pinia"
import { ref } from "vue"

export const VOICES_KEY = "dataplayer-voices"
/** The one voice kept before there was one per language; read, never written. */
export const VOICE_KEY = "dataplayer-voice"

/**
 * The voice reading each language, by its voiceURI; "" is "whichever voice
 * of the language this browser offers first".
 *
 * Pinia, because the server knows nothing about it (D6): voices live in this
 * browser, so the choice is kept here too. One store serves Preferences, AI
 * settings and every reader, so a choice in one place is the choice
 * everywhere.
 */
export const useVoiceStore = defineStore("voice", () => {
  const choices = ref<Record<string, string>>(stored())
  // The single voice chosen before. It stands for any language with no
  // choice of its own; the reader takes it only where it speaks the language.
  const earlier = storedEarlier()

  function voiceFor(language: string): string {
    return choices.value[language] ?? earlier
  }

  /** "" is kept rather than dropped, so the earlier voice stops standing in. */
  function setVoice(language: string, voice: string) {
    choices.value = { ...choices.value, [language]: voice }
    try {
      localStorage.setItem(VOICES_KEY, JSON.stringify(choices.value))
    } catch {
      // Keep this session usable when browser storage is full or blocked.
    }
  }

  return { choices, voiceFor, setVoice }
})

function stored(): Record<string, string> {
  try {
    const parsed: unknown = JSON.parse(localStorage.getItem(VOICES_KEY) ?? "{}")
    if (parsed === null || typeof parsed !== "object" || Array.isArray(parsed)) return {}
    return Object.fromEntries(
      Object.entries(parsed).filter((entry): entry is [string, string] => typeof entry[1] === "string")
    )
  } catch {
    // Unavailable storage or a damaged entry is the same as never having been told.
    return {}
  }
}

function storedEarlier(): string {
  try {
    return localStorage.getItem(VOICE_KEY) ?? ""
  } catch {
    return ""
  }
}
