import { computed } from "vue"

import type { PreferencesUpdate } from "@/client"
import { usePreferences, useUpdatePreferences } from "@/features/preferences/api"
import { messageOf } from "@/shared/api/errors"
import { t } from "@/shared/i18n"
import { useToast } from "@/shared/ui"

import {
  AUTO_SOURCE,
  BROWSER_TARGET,
  INTERFACE_TARGET,
  TRANSLATION_LANGUAGES,
  translationLanguageName,
} from "./languages"

/**
 * The account's translation languages (D556), as Preferences offers them.
 *
 * On the account like the interface language (D224), so they follow the
 * person to any browser. The source's default is automatic detection; the
 * target's is the interface's language, itself a choice rather than a
 * concrete code, because the interface may change language after the
 * preference was made. Saved as changed, like every preference here.
 */
export function useTranslationPreferences() {
  const toast = useToast()
  const preferences = usePreferences()
  const save = useUpdatePreferences()

  const sourceOptions = computed(() => [
    { value: AUTO_SOURCE, label: t("translate.languages.automatic") },
    ...TRANSLATION_LANGUAGES.map((code) => ({
      value: code,
      label: translationLanguageName(code),
    })),
  ])

  const targetOptions = computed(() => [
    { value: INTERFACE_TARGET, label: t("translate.preferences.interface") },
    { value: BROWSER_TARGET, label: t("language.browser") },
    ...TRANSLATION_LANGUAGES.map((code) => ({
      value: code,
      label: translationLanguageName(code),
    })),
  ])

  const sourceChosen = computed(() => preferences.data.value?.translation_source)
  const targetChosen = computed(() => preferences.data.value?.translation_target)

  async function chooseSource(value: unknown) {
    const translation_source = value as NonNullable<PreferencesUpdate["translation_source"]>
    if (translation_source === sourceChosen.value) return
    try {
      await save.mutateAsync({ translation_source })
      toast.success(t("preferences.saved"))
    } catch (cause) {
      toast.error(messageOf(cause, t("preferences.not_saved")))
    }
  }

  async function chooseTarget(value: unknown) {
    const translation_target = value as NonNullable<PreferencesUpdate["translation_target"]>
    if (translation_target === targetChosen.value) return
    try {
      await save.mutateAsync({ translation_target })
      toast.success(t("preferences.saved"))
    } catch (cause) {
      toast.error(messageOf(cause, t("preferences.not_saved")))
    }
  }

  return { sourceOptions, targetOptions, sourceChosen, targetChosen, chooseSource, chooseTarget, saving: save.isPending }
}
