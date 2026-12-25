import { useMutation, useQuery, useQueryClient } from "@tanstack/vue-query"
import type { Ref } from "vue"
import { computed } from "vue"

import { TranslationsService } from "@/client"
import type { TranslationBrief } from "@/client"

/**
 * A person's translation history, as server state (D556): fifty source
 * texts, kept on the account like the copy history's (D460).
 */
export const translationsKey = ["translations"] as const

export function useTranslations(enabled: Ref<boolean>) {
  return useQuery({
    queryKey: translationsKey,
    queryFn: async () => (await TranslationsService.readTranslations()).data,
    enabled,
  })
}

/** One entry's whole source text: the list carries only its start. */
export async function wholeTranslation(entryId: string): Promise<string> {
  return (await TranslationsService.readTranslation({ path: { entry_id: entryId } })).data.text
}

/** Keep a source text, or continue the entry `id` names. Quiet by design. */
export function useRecordTranslation() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (body: {
      id: string | null
      text: string
      source_language: string
    }): Promise<TranslationBrief> =>
      (
        await TranslationsService.recordTranslation({
          body: { id: body.id ?? undefined, text: body.text, source_language: body.source_language },
        })
      ).data,
    onSettled: () => queryClient.invalidateQueries({ queryKey: translationsKey }),
  })
}

export function useDeleteTranslations() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (ids: string[] | null) =>
      ids === null
        ? (await TranslationsService.clearTranslations()).data
        : (await TranslationsService.deleteTranslations({ body: { ids } })).data,
    onSettled: () => queryClient.invalidateQueries({ queryKey: translationsKey }),
  })
}

/** The entries as a list, for the popup that draws them. */
export function useTranslationItems(enabled: Ref<boolean>) {
  const translations = useTranslations(enabled)
  const items = computed<TranslationBrief[]>(() => translations.data.value?.items ?? [])
  return { ...translations, items }
}
