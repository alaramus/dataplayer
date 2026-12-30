<script setup lang="ts">
import { ref, watch } from "vue"

import { SearchService } from "@/client"
import { startedInThisTab } from "@/features/activity/transfers"
import { rememberAnswer, shouldAsk } from "@/features/catalog/contentSearch"
import { messageOf } from "@/shared/api/errors"
import { t } from "@/shared/i18n"
import { AppButton, AppCheckbox, AppPopup, useConfirm, useToast } from "@/shared/ui"

import { rememberContentsWords } from "./contents"
import type { ContentsChoice } from "./contents"

/**
 * "Search inside files" (S7), chosen: a popup under the search field's
 * inside-files icon, ticking which of the answer's connections to read.
 * Starting writes the job the results section then reads.
 */
const props = defineProps<{
  choices: ContentsChoice[]
  words: string
}>()

/** Whether the popup stands open; the icon in the field toggles it. */
const open = defineModel<boolean>({ default: false })
/** The search whose matches are shown; set when this one starts. */
const jobId = defineModel<string | null>("jobId", { default: null })

const confirm = useConfirm()
const toast = useToast()

const picked = ref<ReadonlySet<string>>(new Set())
const starting = ref(false)

// Nothing is ticked for the person: reading every file of every connection
// they have is the expensive mistake one press must not make. A tick stays
// while its connection is still offered.
watch(
  () => props.choices.map((one) => one.connectorId).join(","),
  () => {
    const offered = new Set(props.choices.map((one) => one.connectorId))
    picked.value = new Set([...picked.value].filter((one) => offered.has(one)))
  }
)

function pick(connectorId: string, on: boolean) {
  const next = new Set(picked.value)
  if (on) next.add(connectorId)
  else next.delete(connectorId)
  picked.value = next
}

/** D76's warning, once; the answer is this browser's (`contentSearch.ts`). */
async function agreedToRead(): Promise<boolean> {
  if (!shouldAsk(localStorage)) return true
  return await confirm({
    title: t("search.contents.confirm_title"),
    message: t("search.contents.confirm_message"),
    confirmLabel: t("search.contents.confirm"),
    rememberLabel: t("search.contents.remember"),
    onRemember: () => {
      rememberAnswer(localStorage, false)
    },
  })
}

async function begin() {
  const chosen = props.choices.filter((one) => picked.value.has(one.connectorId))
  if (chosen.length === 0 || starting.value) return
  if (!(await agreedToRead())) return
  starting.value = true
  try {
    const { data: job } = await SearchService.searchContents({
      body: { words: props.words, connector_ids: chosen.map((one) => one.connectorId) },
    })
    rememberContentsWords(job.id, props.words)
    startedInThisTab(job.id)
    jobId.value = job.id
    open.value = false
  } catch (cause) {
    toast.error(messageOf(cause, t("search.contents.start_failed")))
  } finally {
    starting.value = false
  }
}
</script>

<template>
  <AppPopup
    v-model="open"
    anchor="bottom right"
    self="top right"
    no-parent-event
  >
    <div
      class="search-contents-chooser"
      data-testid="search-contents-choose"
    >
      <h3 class="search-contents-chooser__title">
        {{ t('search.contents.offer') }}
      </h3>
      <AppCheckbox
        v-for="one in choices"
        :key="one.connectorId"
        dense
        :label="one.name"
        data-testid="search-contents-choice"
        :model-value="picked.has(one.connectorId)"
        @update:model-value="pick(one.connectorId, $event)"
      />
      <span class="search-contents-chooser__actions">
        <AppButton
          variant="primary"
          size="sm"
          :label="t('search.contents.confirm')"
          :disabled="picked.size === 0"
          :loading="starting"
          data-testid="search-contents-start"
          @click="begin"
        />
        <AppButton
          variant="quiet"
          size="sm"
          :label="t('catalog.common.cancel')"
          @click="open = false"
        />
      </span>
    </div>
  </AppPopup>
</template>

<style scoped>
.search-contents-chooser {
  display: flex;
  flex-direction: column;
  gap: var(--dp-space-1);
  padding: var(--dp-space-2) var(--dp-space-3);
}
.search-contents-chooser__title {
  margin: 0;
  color: var(--dp-text-muted);
  font-size: var(--dp-font-size-xs);
  font-weight: 500;
  line-height: var(--dp-line-height-sm);
  text-transform: uppercase;
}
.search-contents-chooser__actions {
  display: inline-flex;
  gap: var(--dp-space-1);
  padding-top: var(--dp-space-1);
}
</style>
