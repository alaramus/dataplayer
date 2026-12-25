import { ref } from "vue"

import { useVoiceStore } from "@/stores/voice"

import { detectLanguage, voiceLanguage } from "./languages"
import { plainSpeechText } from "./speechText"
import { availableVoices, pickVoice, speechSupported } from "./voices"

/**
 * Reading text aloud. One voice for the whole browser, so one state for
 * every reader: a second text started anywhere stops the first, and the
 * first one's button must stop saying "stop".
 *
 * Whoever started the reading is the key, not the text: a file edited while
 * it is read is still the one being read, and two panels showing the same
 * text are two readers. Plain sources read as they are; Markdown loses its
 * marks only when the caller says the text is Markdown.
 */
const speaking = ref<unknown>(null)

export type SpeechVoice =
  | { state: "ready"; voice: SpeechSynthesisVoice }
  | { state: "unsupported" }
  | { state: "unknown" }

/** Identify the language before checking which voices the browser offers. */
export async function voiceForText(
  text: string,
  voices: readonly SpeechSynthesisVoice[],
  language?: string
): Promise<SpeechVoice> {
  let found: string | null
  try {
    found = language && language !== "auto" ? voiceLanguage(language) : await detectLanguage(text)
  } catch {
    return { state: "unknown" }
  }
  if (!found) return { state: "unknown" }
  if (pickVoice(voices, found, "") === undefined) return { state: "unsupported" }
  const voice = pickVoice(voices, found, useVoiceStore().voiceFor(found))
  return voice === undefined ? { state: "unsupported" } : { state: "ready", voice }
}

export function useReadAloud() {
  function stop() {
    // A browser without synthesis has nothing to cancel, and stopping is
    // still stopping: callers close windows on it unconditionally.
    if (speechSupported()) window.speechSynthesis.cancel()
    speaking.value = null
  }

  async function listen(
    reader: unknown,
    text: string,
    options?: { stripMarkdown?: boolean; language?: string }
  ) {
    if (speaking.value === reader) {
      stop()
      return
    }
    if (!speechSupported()) return
    window.speechSynthesis.cancel()
    const plain = options?.stripMarkdown === true ? plainSpeechText(text) : text.trim()
    if (!plain) return
    // Said at once, so the button turns to Stop while the language is found.
    speaking.value = reader
    const result = await voiceForText(plain, availableVoices(), options?.language)
    // Stopped, or another reader started, while the language was found.
    if (speaking.value !== reader) return
    if (result.state !== "ready") {
      speaking.value = null
      return
    }
    const utterance = new SpeechSynthesisUtterance(plain)
    utterance.voice = result.voice
    utterance.lang = result.voice.lang
    utterance.onend = () => { if (speaking.value === reader) speaking.value = null }
    utterance.onerror = () => { if (speaking.value === reader) speaking.value = null }
    window.speechSynthesis.speak(utterance)
  }

  return { speaking, listen, stop }
}
