import { ref } from "vue"

import { currentLanguage } from "@/shared/i18n"
import { useVoiceStore } from "@/stores/voice"

import { detectLanguage } from "./languages"
import { plainSpeechText } from "./speechText"
import { availableVoices, pickVoice, voiceLanguages } from "./voices"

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

/**
 * The voice of the text's own language: found from the text among the
 * languages this browser can read, else the interface's language. Undefined
 * leaves the browser to its default.
 */
async function voiceForText(text: string): Promise<SpeechSynthesisVoice | undefined> {
  const voices = availableVoices()
  const languages = voiceLanguages(voices)
  const language = (await detectLanguage(text, languages)) ?? currentLanguage()
  return pickVoice(voices, language, useVoiceStore().voiceFor(language))
}

export function useReadAloud() {
  function stop() {
    window.speechSynthesis.cancel()
    speaking.value = null
  }

  async function listen(reader: unknown, text: string, options?: { stripMarkdown?: boolean }) {
    if (speaking.value === reader) {
      stop()
      return
    }
    window.speechSynthesis.cancel()
    const plain = options?.stripMarkdown === true ? plainSpeechText(text) : text.trim()
    if (!plain) return
    // Said at once, so the button turns to Stop while the language is found.
    speaking.value = reader
    const voice = await voiceForText(plain)
    // Stopped, or another reader started, while the language was found.
    if (speaking.value !== reader) return
    const utterance = new SpeechSynthesisUtterance(plain)
    if (voice) {
      utterance.voice = voice
      utterance.lang = voice.lang
    }
    utterance.onend = () => { if (speaking.value === reader) speaking.value = null }
    utterance.onerror = () => { if (speaking.value === reader) speaking.value = null }
    window.speechSynthesis.speak(utterance)
  }

  return { speaking, listen, stop }
}
