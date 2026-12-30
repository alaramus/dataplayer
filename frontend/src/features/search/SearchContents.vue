<script setup lang="ts">
import { useQuery } from "@tanstack/vue-query"
import { computed } from "vue"

import { SearchService } from "@/client"
import { useCancelJob } from "@/features/services/api"
import { messageOf } from "@/shared/api/errors"
import { t } from "@/shared/i18n"
import { AppButton, AppOption, useToast } from "@/shared/ui"

import { placeSentence } from "./contents"
import { useHitActions } from "./openers"
import { hitOption } from "./rows"

/**
 * "Search inside files" in the results window (S7): chosen from the field's
 * popup (`SearchContentsChooser.vue`), then a job whose progress is in the
 * footer (D95) and whose matches are read here while the server holds them.
 */
const props = defineProps<{
  panelId: string
}>()

/** The search whose matches are shown; set from Recent's "Show results" too. */
const jobId = defineModel<string | null>("jobId", { default: null })

const toast = useToast()
const cancel = useCancelJob()
const hitActions = useHitActions(() => props.panelId)

const found = useQuery({
  queryKey: computed(() => ["search-contents", jobId.value] as const),
  enabled: computed(() => jobId.value !== null),
  queryFn: async ({ signal }) =>
    (await SearchService.readSearchContents({ path: { job_id: jobId.value ?? "" }, signal })).data,
  refetchInterval: (query) => (query.state.data?.finished === true ? false : 1000),
})

const answer = computed(() => (jobId.value === null ? null : (found.data.value ?? null)))
const running = computed(() => answer.value !== null && !answer.value.finished)
const expired = computed(() => answer.value !== null && !answer.value.held)

const summary = computed(() => {
  const shown = answer.value
  if (shown === null) return found.isError.value ? t("search.contents.read_failed") : ""
  if (!shown.held) return t("search.contents.expired")
  const count = shown.hits.length
  if (running.value) {
    return count === 0
      ? t("search.contents.running_nothing")
      : t("search.contents.running_matches", { n: count }, count)
  }
  return count === 0
    ? t("search.contents.done_nothing")
    : t("search.contents.done_matches", { n: count }, count)
})

const places = computed(() =>
  (answer.value?.places ?? []).flatMap((place) => {
    const said = placeSentence(place)
    return said === null
      ? []
      : [{ key: place.connector_id, text: t("search.contents.place", { name: place.name, said }) }]
  })
)

async function stop() {
  if (jobId.value === null) return
  try {
    await cancel.mutateAsync(jobId.value)
  } catch (cause) {
    toast.error(messageOf(cause, t("search.contents.stop_failed")))
  }
}

</script>

<template>
  <section
    v-if="jobId !== null && summary"
    class="search-contents"
    :aria-label="t('search.contents.section')"
    data-testid="search-contents"
  >
    <h3 class="search-contents__title">
      <span>{{ t('search.contents.section') }}</span>
      <AppButton
        v-if="running"
        variant="quiet"
        size="sm"
        :label="t('search.contents.stop')"
        :loading="cancel.isPending.value"
        data-testid="search-contents-stop"
        @click="stop"
      />
    </h3>

    <p
      v-if="summary"
      class="search-contents__line"
      role="status"
      data-testid="search-contents-summary"
    >
      {{ summary }}
    </p>
    <template v-if="!expired">
      <p
        v-for="place in places"
        :key="place.key"
        class="search-contents__line"
      >
        {{ place.text }}
      </p>
      <AppOption
        v-for="hit in answer?.hits ?? []"
        :key="hit.key"
        :option="hitOption(hit)"
        clickable
        dense
        data-testid="search-contents-hit"
        @click="hitActions.open(hit)"
        @action="hitActions.showInCatalog(hit)"
      />
    </template>
  </section>
</template>

<style scoped>
.search-contents {
  border-bottom: 1px solid var(--dp-border-faint);
}
.search-contents__title {
  display: flex;
  align-items: center;
  gap: var(--dp-space-2);
  margin: 0;
  padding: var(--dp-space-2) var(--dp-space-3) var(--dp-space-1);
  color: var(--dp-text-muted);
  font-size: var(--dp-font-size-xs);
  font-weight: 500;
  line-height: var(--dp-line-height-sm);
  text-transform: uppercase;
}
.search-contents__title :deep(.q-btn) {
  text-transform: none;
}
.search-contents__line {
  margin: 0;
  padding: 0 var(--dp-space-3);
  color: var(--dp-text-muted);
  font-size: var(--dp-font-size-sm);
  line-height: var(--dp-line-height-sm);
}
</style>
