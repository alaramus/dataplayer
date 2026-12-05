/**
 * Which language a text is in, as the voices of this browser name it.
 *
 * A language is the primary subtag of a voice's `lang` ("ru" of "ru-RU"),
 * since a reader wants a voice of the text's language and any region of it
 * will do. The detector answers in ISO 639-3, so the two are joined here.
 */

/** franc-min's languages, scripts included, by the subtag a voice carries. */
const FROM_FRANC: Record<string, string> = {
  amh: "am", arb: "ar", azj: "az", bel: "be", ben: "bn", bho: "bho", bos: "bs",
  bul: "bg", ceb: "ceb", ces: "cs", ckb: "ckb", cmn: "zh", deu: "de", ell: "el",
  eng: "en", fra: "fr", fuv: "ff", guj: "gu", hau: "ha", hin: "hi", hrv: "hr",
  hun: "hu", ibo: "ig", ilo: "ilo", ind: "id", ita: "it", jav: "jv", jpn: "ja",
  kan: "kn", kaz: "kk", kin: "rw", kor: "ko", lin: "ln", mad: "mad", mag: "mag",
  mai: "mai", mal: "ml", mar: "mr", mya: "my", nld: "nl", npi: "ne", nya: "ny",
  pan: "pa", pbu: "ps", pes: "fa", plt: "mg", pol: "pl", por: "pt", qug: "qu",
  ron: "ro", run: "rn", rus: "ru", sin: "si", som: "so", spa: "es", srp: "sr",
  sun: "su", swe: "sv", swh: "sw", tam: "ta", tel: "te", tgl: "fil", tha: "th",
  tur: "tr", ukr: "uk", urd: "ur", uzn: "uz", vie: "vi", yor: "yo", zlm: "ms",
  zul: "zu", zyb: "za",
}

const TO_FRANC: Record<string, string> = Object.fromEntries(
  Object.entries(FROM_FRANC).map(([franc, language]) => [language, franc])
)

/** Subtags browsers use for a language that is spelt otherwise above. */
const ALIASES: Record<string, string> = {
  tl: "fil", cmn: "zh", iw: "he", in: "id", zsm: "ms", nb: "no",
}

/** The language of a voice: "ru" for "ru-RU", "fil" for Android's "tl-PH". */
export function voiceLanguage(lang: string): string {
  const primary = lang.split(/[-_]/)[0]?.toLowerCase() ?? ""
  return ALIASES[primary] ?? primary
}

/**
 * The language of `text`, chosen only among `candidates` — the languages
 * this browser has a voice for, so a guess never lands where nothing can
 * read it. Null when the text is too short or reads as none of them.
 *
 * The detector is a chunk of its own, loaded on the first reading.
 */
export async function detectLanguage(
  text: string,
  candidates: readonly string[]
): Promise<string | null> {
  const only = candidates.flatMap((language) => TO_FRANC[language] ?? [])
  // An empty `only` means every language to franc, not none.
  if (only.length === 0) return null
  const { franc } = await import("franc-min")
  const found = franc(text, { only })
  return FROM_FRANC[found] ?? null
}
