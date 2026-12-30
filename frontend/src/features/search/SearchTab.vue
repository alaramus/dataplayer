<script setup lang="ts">
import { computed, ref, watch } from "vue"

import type { SearchRequest } from "@/client"
import { useReloadable } from "@/features/workspace/reloadable"
import { useWorkspaceActions } from "@/features/workspace/state"
import { t } from "@/shared/i18n"
import type { SearchScope } from "@/features/workspace/state"
import {
  AppButton,
  AppEmptyState,
  AppIconButton,
  AppInput,
  AppOption,
  AppScrollArea,
  appIcons,
} from "@/shared/ui"
import { useRecentSearchesStore } from "@/stores/recentSearches"

import { foundSavedQueryText, nothingFound } from "./answer"
import { contentsChoices, contentsWordsOf } from "./contents"
import { contextOf, hintsOf, placeOf } from "./context"
import { useHitActions, useRecentlyOpened } from "./openers"
import { followOf, nothingFoundSentence, RETRY } from "./outcomes"
import { hitOption } from "./rows"
import SearchContents from "./SearchContents.vue"
import SearchContentsChooser from "./SearchContentsChooser.vue"
import SearchOutcome from "./SearchOutcome.vue"
import { NO_FILTERS, tabGroups } from "./tab"
import type { SaidCell } from "./tab"
import { useTabAnswer } from "./useAnswer"
import { MIN_CHARACTERS } from "./words"

/**
 * The search results: the whole answer, drawn as each place answers (D205).
 *
 * They live in a window and are never docked. Groups stand in the plan's
 * fixed order from its first line, so a place that answers late fills its
 * own place and moves nothing already drawn. It keeps no words of its own
 * anywhere but here: they arrive with the request that opened it, and no
 * saved layout or tab group restores it — the kind is retired for restore.
 */
const props = defineProps<{ panelId: string }>()

const actions = useWorkspaceActions()
const recent = useRecentSearchesStore()
const hitActions = useHitActions(() => props.panelId)
const opened = useRecentlyOpened()

const words = ref("")
const scope = ref<SearchScope | null>(null)
/** The words the answer on screen was asked for: the field may have moved on since. */
const asked = ref("")
/** The search inside files whose matches are shown (S7). */
const contentsJob = ref<string | null>(null)
/** The inside-files chooser popup under the field is open. */
const choosingContents = ref(false)

const tab = useTabAnswer(undefined, (state, searched) => {
  // Words that found a saved query's text are not kept (D205).
  if (foundSavedQueryText(state)) recent.forget(searched)
  else recent.remember(searched)
})
const answer = tab.state

function context(): string[] {
  return contextOf(actions.activeConnectorId.value, actions.openConnectorIds.value)
}

/**
 * Where the person is, what they opened lately — recency orders the best
 * matches (S6) — and the tabs and groups only the browser knows (S9).
 */
function around(): Pick<SearchRequest, "context" | "recent" | "browser"> {
  return { context: context(), ...hintsOf(opened(), actions.browserPlaces()) }
}

function search() {
  const typed = words.value.trim()
  if (typed.length < MIN_CHARACTERS) return
  if (typed !== asked.value) {
    contentsJob.value = null
    choosingContents.value = false
  }
  asked.value = typed
  const request: SearchRequest = {
    words: typed,
    mode: "search",
    lane: "tab",
    ...around(),
    ...(scope.value === null ? {} : { only: [placeOf(scope.value)] }),
  }
  void tab.search(request)
}

// Taken rather than read, so the window brought forward later does not search
// the same words again by itself.
watch(
  actions.searchTarget,
  (target) => {
    if (target === null) return
    const taken = actions.takeSearch()
    if (taken === null) return
    const job = taken.contentsJob ?? null
    words.value = job === null ? taken.words : (contentsWordsOf(job) ?? taken.words)
    scope.value = taken.scope
    search()
    // After the search, which lets go of a job asked for other words.
    contentsJob.value = job
  },
  { immediate: true }
)

useReloadable(
  () => props.panelId,
  () => {
    if (asked.value === "") return
    words.value = asked.value
    search()
  }
)

function everywhere() {
  scope.value = null
  search()
}

/** A gesture on one place: that place asked again, beside the answer, never instead of it. */
function take(one: SaidCell) {
  const gesture = one.said.gesture
  if (gesture === null) return
  if (gesture.kind === "enter") {
    search()
    return
  }
  // Unlocked where it was said: the place is asked again.
  const request = followOf(gesture.kind === "unlock" ? RETRY : gesture, asked.value, one.cell.planned, answer.value.cells)
  if (request === null || (request.only?.length ?? 0) === 0) return
  void tab.follow({ ...request, ...around() })
}

const now = ref(Date.now())
watch(answer, () => {
  now.value = Date.now()
})

const groups = computed(() => tabGroups(answer.value, NO_FILTERS, now.value))
const nothing = computed(() => nothingFound(answer.value))
const hasAnswer = computed(() => answer.value.mode !== null)
const insideChoices = computed(() => contentsChoices(answer.value))
/** Whether the answer holds a connection that can be searched inside its files. */
const insideOffered = computed(() => insideChoices.value.length > 0 && asked.value !== "")
</script>

<template>
  <div
    class="search-tab"
    data-testid="search-tab"
  >
    <div class="search-tab__head">
      <!-- The Stop button's reserved place, mirrored: the field stands
           between two equal margins instead of hugging the left edge. -->
      <AppButton
        variant="quiet"
        size="sm"
        :label="t('search.tab.stop')"
        disable
        aria-hidden="true"
        class="search-tab__stop--idle"
      />
      <AppInput
        v-model="words"
        class="search-tab__words"
        compact
        framed
        clearable
        autocomplete="off"
        :placeholder="t('search.tab.placeholder')"
        :aria-label="t('search.tab.placeholder')"
        :prepend-icon="appIcons.search"
        data-testid="search-tab-words"
        @keyup.enter="search"
      >
        <template #append>
          <span
            v-if="insideOffered"
            class="search-tab__contents"
          >
            <AppIconButton
              :icon="appIcons.searchInFiles"
              :tooltip="t('search.contents.offer')"
              data-testid="search-contents-offer"
              @click="choosingContents = !choosingContents"
            />
            <SearchContentsChooser
              v-model="choosingContents"
              v-model:job-id="contentsJob"
              :choices="insideChoices"
              :words="asked"
            />
          </span>
        </template>
      </AppInput>
      <span
        v-if="scope"
        class="search-tab__scope"
        data-testid="search-tab-scope"
      >
        <span class="search-tab__scope-label">{{ t('search.tab.in_scope', { name: scope.label }) }}</span>
        <AppIconButton
          :icon="appIcons.close"
          :tooltip="t('search.tab.everywhere')"
          @click="everywhere"
        />
      </span>
      <!-- Always drawn, invisible while idle: appearing and leaving with the
           search widened and narrowed the field under the words. -->
      <AppButton
        variant="quiet"
        size="sm"
        :label="t('search.tab.stop')"
        :disable="!tab.searching.value"
        :aria-hidden="!tab.searching.value"
        class="search-tab__stop"
        :class="{ 'search-tab__stop--idle': !tab.searching.value }"
        data-testid="search-tab-stop"
        @click="tab.stop()"
      />
    </div>

    <AppScrollArea class="search-tab__body dp-panel-scroll">
      <SearchContents
        v-model:job-id="contentsJob"
        :panel-id="panelId"
      />
      <AppEmptyState
        v-if="nothing && answer.end"
        :icon="appIcons.search"
        :text="nothingFoundSentence(answer.end.asked)"
        data-testid="search-nothing"
      />
      <AppEmptyState
        v-else-if="!hasAnswer && !tab.searching.value"
        :icon="appIcons.search"
        :text="t('search.tab.empty')"
      />
      <section
        v-for="group in groups"
        :key="group.key"
        class="search-tab__group"
        :aria-label="group.title"
        :data-testid="`search-group-${group.key}`"
      >
        <h3
          class="search-tab__group-title"
          :class="{ 'search-tab__group-title--connection': group.connectorId !== null }"
        >
          <span class="search-tab__group-name">{{ group.title }}</span>
          <span
            v-if="group.pending"
            class="search-tab__pending"
          >{{ t('search.tab.searching') }}</span>
        </h3>
        <SearchOutcome
          v-for="one in group.said"
          :key="one.cell.planned.key"
          :said="one.said"
          :connector-id="one.cell.planned.connector_id"
          @gesture="take(one)"
        />
        <AppOption
          v-for="hit in group.hits"
          :key="hit.key"
          :option="hitOption(hit)"
          clickable
          dense
          data-testid="search-hit"
          @click="hitActions.open(hit)"
          @action="hitActions.showInCatalog(hit)"
        />
      </section>
    </AppScrollArea>
  </div>
</template>

<style scoped>
.search-tab {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-height: 0;
  padding: var(--dp-space-1);
  gap: var(--dp-space-1);
}
.search-tab__head {
  display: flex;
  flex: none;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--dp-space-2);
}
.search-tab__words {
  flex: 1 1 200px;
  min-width: 0;
}
.search-tab__contents {
  display: inline-flex;
  align-items: center;
}
.search-tab__stop--idle {
  visibility: hidden;
}
.search-tab__scope {
  display: inline-flex;
  align-items: center;
  gap: var(--dp-space-1);
  max-width: 50%;
  padding-inline-start: var(--dp-space-2);
  border-radius: var(--dp-radius-pill);
  background: var(--dp-selected-quiet);
  font-size: var(--dp-font-size-sm);
}
.search-tab__scope-label {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.search-tab__body {
  flex: 1;
  min-height: 0;
}
.search-tab__group + .search-tab__group {
  border-top: 1px solid var(--dp-border-faint);
}
.search-tab__group-title {
  display: flex;
  align-items: baseline;
  gap: var(--dp-space-2);
  margin: 0;
  padding: var(--dp-space-2) var(--dp-space-3) var(--dp-space-1);
  color: var(--dp-text-muted);
  font-size: var(--dp-font-size-xs);
  font-weight: 500;
  line-height: var(--dp-line-height-sm);
  text-transform: uppercase;
}
.search-tab__group-name {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
/* A connection's name over its hits, at the weight the connections panel
   gives a type heading (dp-overline's 600) but a step larger: in the
   results it was lost among the hit rows it heads. */
.search-tab__group-title--connection {
  font-size: var(--dp-font-size);
  font-weight: 600;
}
.search-tab__pending {
  text-transform: none;
}
.search-tab :deep(.app-option__line) {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
</style>
