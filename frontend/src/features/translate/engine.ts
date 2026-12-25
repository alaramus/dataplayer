/**
 * The browser's own translator and language detector, behind one small
 * interface (D556).
 *
 * Chrome's Translator and Language Detector APIs (on-device, nothing leaves
 * the page) are the only engine in this version. The interface is the seam
 * a later engine — a hosted translation service — would sit behind, and
 * nothing here knows about windows, Activity or the server: a caller asks
 * for a translation and hears about downloads through `onProgress`.
 *
 * The Chrome shapes are declared here rather than taken from a types
 * package: they are a handful of calls, and the few this feature uses are
 * the few that can break when Chrome moves them.
 */

export type Availability = "unavailable" | "downloadable" | "downloading" | "available"

export interface DetectedLanguage {
  language: string
  confidence: number
}

export interface TranslatorHandle {
  translate(text: string): Promise<string>
  measureInputUsage?(text: string): Promise<number>
  inputQuota?: number
}

export interface DetectorHandle {
  detect(text: string): Promise<readonly DetectedLanguage[]>
}

export interface TranslationEngine {
  /** Whether `Translator` exists in this browser at all. */
  readonly supported: boolean
  /** Whether `LanguageDetector` exists in this browser at all. */
  readonly detectorSupported: boolean
  translatorAvailability(source: string, target: string): Promise<Availability>
  detectorAvailability(): Promise<Availability>
  createTranslator(
    source: string,
    target: string,
    onProgress: ((fraction: number) => void) | null
  ): Promise<TranslatorHandle>
  createDetector(onProgress: ((fraction: number) => void) | null): Promise<DetectorHandle>
  detect(detector: DetectorHandle, text: string): Promise<readonly DetectedLanguage[]>
  translate(translator: TranslatorHandle, text: string): Promise<string>
}

/** The error Chrome throws when a download waits on a user gesture. */
export function needsUserGesture(cause: unknown): boolean {
  return cause instanceof Error && cause.name === "NotAllowedError"
}

/** The error Chrome throws for a pair or device it cannot translate with. */
export function notSupported(cause: unknown): boolean {
  return cause instanceof Error && cause.name === "NotSupportedError"
}

type ChromeTranslatorInstance = TranslatorHandle

interface ChromeTranslatorApi {
  availability(options: { sourceLanguage: string; targetLanguage: string }): Promise<Availability>
  create(options: {
    sourceLanguage: string
    targetLanguage: string
    monitor?: (monitor: ChromeMonitor) => void
  }): Promise<ChromeTranslatorInstance>
}

/** Chrome's detection result, as it names the field: `detectedLanguage`. */
interface ChromeDetectedLanguage {
  detectedLanguage: string
  confidence: number
}

interface ChromeDetectorInstance {
  detect(text: string): Promise<readonly ChromeDetectedLanguage[]>
}

interface ChromeDetectorApi {
  availability(): Promise<Availability>
  create(options?: { monitor?: (monitor: ChromeMonitor) => void }): Promise<ChromeDetectorInstance>
}

interface ChromeMonitor {
  addEventListener(
    type: "downloadprogress",
    listener: (event: { loaded: number }) => void
  ): void
}

function chromeTranslator(): ChromeTranslatorApi | null {
  const api = (globalThis as { Translator?: ChromeTranslatorApi }).Translator
  return typeof api?.create === "function" && typeof api.availability === "function" ? api : null
}

function chromeDetector(): ChromeDetectorApi | null {
  const api = (globalThis as { LanguageDetector?: ChromeDetectorApi }).LanguageDetector
  return typeof api?.create === "function" && typeof api.availability === "function" ? api : null
}

/** How much text one call is given where the translator states no quota. */
export const CHUNK_MAX_CHARS = 4_000

/**
 * `text` in pieces of at most `maxLength`, cut at a paragraph, sentence or
 * word boundary where one is near the limit, and hard inside a longer word.
 * The pieces join back to `text` exactly, separators included.
 */
export function chunkText(text: string, maxLength: number): string[] {
  if (maxLength <= 0 || text.length <= maxLength) return text === "" ? [] : [text]
  const chunks: string[] = []
  let rest = text
  while (rest.length > maxLength) {
    const window = rest.slice(0, maxLength)
    let cut = Math.max(
      window.lastIndexOf("\n\n"),
      window.lastIndexOf("\n"),
      window.lastIndexOf(". "),
      window.lastIndexOf("! "),
      window.lastIndexOf("? "),
      window.lastIndexOf(" ")
    )
    // A boundary must keep the piece worth sending; a text of numbers or
    // code may offer none near the limit, and cutting there is still right.
    if (cut < maxLength * 0.4) cut = maxLength - 1
    else if (rest[cut] !== "\n") cut += 1
    else {
      // Keep a paragraph's two newlines with the piece they end.
      cut += rest[cut + 1] === "\n" ? 2 : 1
    }
    chunks.push(rest.slice(0, cut))
    rest = rest.slice(cut)
  }
  if (rest !== "") chunks.push(rest)
  return chunks
}

/** `text` halved at the boundary nearest its middle, for a quota cut. */
export function halveText(text: string): [string, string] {
  const middle = Math.floor(text.length / 2)
  const window = text.slice(0, middle)
  let cut = Math.max(
    window.lastIndexOf("\n\n"),
    window.lastIndexOf("\n"),
    window.lastIndexOf(". "),
    window.lastIndexOf("! "),
    window.lastIndexOf("? "),
    window.lastIndexOf(" ")
  )
  if (cut < 1) cut = middle - 1
  else if (text[cut] !== "\n") cut += 1
  else cut += text[cut + 1] === "\n" ? 2 : 1
  return [text.slice(0, cut), text.slice(cut)]
}

/**
 * The pieces of `text` the translator can take in one call each: measured
 * against its own quota where it states one (Chrome's `QuotaExceededError`
 * is what an unmeasured piece would meet), chunked plainly where it does not.
 */
async function piecesFor(translator: TranslatorHandle, text: string): Promise<string[]> {
  const quota = translator.inputQuota
  const measure = translator.measureInputUsage
  if (quota === undefined || quota <= 0 || typeof measure !== "function") {
    return chunkText(text, CHUNK_MAX_CHARS)
  }
  const measureUsage = measure.bind(translator)
  const limit = quota
  async function fitted(one: string): Promise<string[]> {
    let usage: number
    try {
      usage = await measureUsage(one)
    } catch {
      return chunkText(one, CHUNK_MAX_CHARS)
    }
    if (usage <= limit || one.length <= 1) return [one]
    const [left, right] = halveText(one)
    if (left === "" || right === "") return [one]
    return [...(await fitted(left)), ...(await fitted(right))]
  }
  return fitted(text)
}

function monitor(
  onProgress: ((fraction: number) => void) | null
): ((m: ChromeMonitor) => void) | undefined {
  if (onProgress === null) return undefined
  return (m) => {
    m.addEventListener("downloadprogress", (event) => {
      if (Number.isFinite(event.loaded)) onProgress(Math.min(1, Math.max(0, event.loaded)))
    })
  }
}

/**
 * Chrome's engines, with the translators it has made kept: creating one
 * again for a pair whose pack is already here only asks Chrome the same
 * question, and a window swapping languages back and forth asks it often.
 * A creation that failed is not kept, so asking again can succeed — the
 * download button in a window is exactly that second asking.
 */
export function createChromeEngine(): TranslationEngine {
  const translators = new Map<string, TranslatorHandle>()
  let detector: DetectorHandle | null = null

  return {
    get supported() {
      return chromeTranslator() !== null
    },
    get detectorSupported() {
      return chromeDetector() !== null
    },
    async translatorAvailability(source, target) {
      const api = chromeTranslator()
      if (api === null) return "unavailable"
      return api.availability({ sourceLanguage: source, targetLanguage: target })
    },
    async detectorAvailability() {
      const api = chromeDetector()
      if (api === null) return "unavailable"
      return api.availability()
    },
    async createTranslator(source, target, onProgress) {
      const key = `${source}->${target}`
      const kept = translators.get(key)
      if (kept !== undefined) return kept
      const api = chromeTranslator()
      if (api === null) throw new DOMException("No Translator API", "NotSupportedError")
      const created = await api.create({
        sourceLanguage: source,
        targetLanguage: target,
        monitor: monitor(onProgress),
      })
      translators.set(key, created)
      return created
    },
    async createDetector(onProgress) {
      if (detector !== null) return detector
      const api = chromeDetector()
      if (api === null) throw new DOMException("No Language Detector API", "NotSupportedError")
      const created = await api.create({ monitor: monitor(onProgress) })
      // Chrome names the field `detectedLanguage`; ours is `language`. The
      // mapping lives here, at the boundary, so no caller reads Chrome's
      // shape — reading `language` off Chrome's own object gave undefined
      // and broke every automatic source while manual ones worked.
      detector = {
        detect: async (text: string) =>
          (await created.detect(text)).map((one) => ({
            language: one.detectedLanguage,
            confidence: one.confidence,
          })),
      }
      return detector
    },
    async detect(handle, text) {
      return handle.detect(text)
    },
    async translate(translator, text) {
      const pieces = await piecesFor(translator, text)
      const translated: string[] = []
      for (const piece of pieces) translated.push(await translator.translate(piece))
      return translated.join("")
    },
  }
}

/** The one engine this version has: Chrome's, in this browser. */
export const chromeEngine: TranslationEngine = createChromeEngine()
