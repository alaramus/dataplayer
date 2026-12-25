import { usePreferences } from "@/features/preferences/api"
import { browserLanguage, currentLanguage } from "@/shared/i18n"

import { AUTO_SOURCE, INTERFACE_TARGET, normalizeLanguage, resolveTarget } from "./languages"

/**
 * Where a translator window starts: the account's translation preferences
 * (D556), resolved to the concrete languages the engine speaks. Choosing
 * a language inside a window changes the window's own refs, never this.
 */
export function useTranslationDefaults() {
  const preferences = usePreferences()

  function defaults(): { source: string; target: string } {
    const data = preferences.data.value
    const browserTag =
      typeof navigator !== "undefined" && navigator.language ? navigator.language : browserLanguage()
    return {
      source: data?.translation_source ?? AUTO_SOURCE,
      target: resolveTarget(
        data?.translation_target ?? INTERFACE_TARGET,
        currentLanguage(),
        normalizeLanguage(browserTag) || browserTag
      ),
    }
  }

  return { preferences, defaults }
}
