<script setup lang="ts">
import { appIcons } from "@/shared/ui"
import { computed, ref } from "vue"

import type { ConversationSummary, QuickChatSummary } from "@/client"

import { AppBanner, AppButton, AppEmptyState, AppIconButton, AppInput, AppSettingRow, AppSpinner, AppToggle, AppTooltip, useConfirm, useToast } from "@/shared/ui"
import { messageOf } from "@/shared/api/errors"
import { t } from "@/shared/i18n"

import McpSection from "@/features/preferences/McpSection.vue"

import AiEffortSelect from "./AiEffortSelect.vue"
import AiModelSelect from "./AiModelSelect.vue"
import McpServersSection from "./McpServersSection.vue"
import AiKeyDialog from "./AiKeyDialog.vue"
import {
  useAiSettings,
  useAiModels,
  useArchivedAiConversations,
  useArchivedQuickChats,
  useDeleteAiConversation,
  useDeleteArchivedAiConversations,
  useDeleteQuickChat,
  useDeleteArchivedQuickChats,
  useUpdateAiConversation,
  useUpdateQuickChat,
  useUpdateAiSettings,
} from "./api"
import { AUTO_ALL_VALUE, JEV_PROVIDER, autoModelValue, fallbackForAll, fallbackModel, jevProviderLabel, keyedProviders } from "./modelOptions"
import { AI_SETTINGS_PARTS } from "./settingsSections"
import type { AiSettingsPartId } from "./settingsSections"
import type { ReasoningEffort } from "./modelOptions"

/**
 * One part of the agent's section in Preferences at a time (D141): the
 * section list names the parts and this shows the open one, as
 * Administration's server settings do. An address naming none opens Models.
 * The reading voice is Preferences' General section's, so it is not offered
 * again here.
 */
const props = defineProps<{ part?: string }>()
const shown = computed<AiSettingsPartId>(() =>
  AI_SETTINGS_PARTS.find((part) => part.id === props.part)?.id ?? AI_SETTINGS_PARTS[0].id
)

const settings = useAiSettings()
const models = useAiModels()
const update = useUpdateAiSettings()
const archive = useArchivedAiConversations()
const quickArchive = useArchivedQuickChats()
const updateConversation = useUpdateAiConversation()
const updateQuickChat = useUpdateQuickChat()
const deleteConversation = useDeleteAiConversation()
const deleteQuickChat = useDeleteQuickChat()
const deleteArchived = useDeleteArchivedAiConversations()
const deleteArchivedQuick = useDeleteArchivedQuickChats()
const confirm = useConfirm()
const toast = useToast()
const modelValue = computed(() => settings.data.value?.auto_provider
  ? autoModelValue(settings.data.value.auto_provider)
  : settings.data.value?.model_key ?? null)
/** The concrete model chosen, when one is: an effort it cannot use is not offered (D140). */
const selectedModel = computed(() =>
  models.data.value?.find((one) => one.key === modelValue.value) ?? null
)
const allowAll = computed(() => settings.data.value?.allow_all_changes ?? false)
const keyed = computed(() => keyedProviders(settings.data.value?.keys ?? []))
const jevKeySet = computed(() => keyed.value.has(JEV_PROVIDER))
const jevDialogOpen = ref(false)
type ArchivedChat = { kind: "agent"; chat: ConversationSummary } | { kind: "quick"; chat: QuickChatSummary }
const archived = computed<ArchivedChat[]>(() => [
  ...(archive.data.value?.data ?? []).map((chat): ArchivedChat => ({ kind: "agent", chat })),
  ...(quickArchive.data.value ?? []).map((chat): ArchivedChat => ({ kind: "quick", chat })),
].sort((a, b) => (b.chat.updated_at ?? "").localeCompare(a.chat.updated_at ?? "")))
/** The archive narrowed by its search: by title, as the history filter narrows chats. */
const archiveQuery = ref("")
const shownArchived = computed(() => {
  const query = (archiveQuery.value ?? "").trim().toLowerCase()
  return query
    ? archived.value.filter((entry) => entry.chat.title.toLowerCase().includes(query))
    : archived.value
})

async function chooseModel(value: string) {
  if (value === AUTO_ALL_VALUE) {
    const fallback = fallbackForAll(models.data.value ?? [], settings.data.value?.model_key ?? null, keyed.value)
    if (!fallback) return
    try { await update.mutateAsync({ model_key: fallback.key, auto_provider: "all" }) }
    catch (cause) { toast.error(messageOf(cause, t("ai.settings.model_failed"))) }
    return
  }
  const provider = models.data.value?.find((one) => value === autoModelValue(one.provider))?.provider
  const fallback = provider ? fallbackModel(models.data.value ?? [], settings.data.value?.model_key ?? null, provider) : null
  if (provider && !fallback) return
  try { await update.mutateAsync({ model_key: fallback?.key ?? value, auto_provider: provider ?? null }) }
  catch (cause) { toast.error(messageOf(cause, t("ai.settings.model_failed"))) }
}
const effortValue = computed(() => settings.data.value?.effort ?? null)
async function chooseEffort(value: ReasoningEffort | null) {
  if (value === effortValue.value) return
  try { await update.mutateAsync({ effort: value }) }
  catch (cause) { toast.error(messageOf(cause, t("ai.effort.failed"))) }
}
async function setAllowAll(value: boolean) {
  try { await update.mutateAsync({ allow_all_changes: value }) }
  catch (cause) { toast.error(messageOf(cause, t("ai.settings.allow_all_failed"))) }
}
async function restore(entry: ArchivedChat) {
  try {
    if (entry.kind === "agent") await updateConversation.mutateAsync({ id: entry.chat.id, archived: false })
    else await updateQuickChat.mutateAsync({ id: entry.chat.id, archived: false })
    toast.success(t("ai.settings.restored"))
  }
  catch (cause) { toast.error(messageOf(cause, t("ai.common.restore_failed"))) }
}
async function remove(entry: ArchivedChat) {
  if (!(await confirm({ title: t("ai.settings.delete_title"), message: t("ai.settings.delete_message", { title: entry.chat.title }), confirmLabel: t("ai.common.delete"), danger: true }))) return
  try {
    if (entry.kind === "agent") await deleteConversation.mutateAsync(entry.chat.id)
    else await deleteQuickChat.mutateAsync(entry.chat.id)
  }
  catch (cause) { toast.error(messageOf(cause, t("ai.common.delete_failed"))) }
}
async function removeAll() {
  const count = archived.value.length
  if (!(await confirm({ title: t("ai.settings.empty_title"), message: t("ai.settings.empty_message", { n: count }, count), confirmLabel: t("ai.common.delete_all"), danger: true }))) return
  try {
    if (archive.data.value?.data.length) await deleteArchived.mutateAsync()
    if (quickArchive.data.value?.length) await deleteArchivedQuick.mutateAsync()
  }
  catch (cause) { toast.error(messageOf(cause, t("ai.settings.delete_all_failed"))) }
}
</script>

<template>
  <!-- The tokens an outside agent enters with, made in Preferences before
       (D357): a part of this section now, and neither part waits on the
       agent's own settings loading. -->
  <McpSection v-if="shown === 'mcp-access'" />
  <section
    v-else-if="shown === 'mcp-servers'"
    class="ai-settings__group"
  >
    <McpServersSection bare />
  </section>
  <div
    v-else
    class="ai-settings"
    data-testid="ai-settings"
  >
    <AppSpinner v-if="settings.isPending.value" />
    <AppBanner
      v-else-if="settings.isError.value"
      tone="error"
    >
      {{ t('ai.settings.load_failed') }}
    </AppBanner>
    <template v-else>
      <!-- Settings rows as everywhere in Preferences: the name on the
           left, its control in the one column on the right, so every
           control begins at the same place. -->
      <section v-if="shown === 'models'">
        <AppBanner
          v-if="settings.data.value?.model_missing"
          tone="warning"
          class="ai-settings__banner"
        >
          {{ t('ai.settings.model_missing') }}
        </AppBanner>
        <!-- No line under the model: the effort under it is the model's own
             setting, and the two read as one group. -->
        <AppSettingRow
          :title="t('ai.model.label')"
          :summary="t('ai.settings.model_summary')"
          :divided="false"
        >
          <AiModelSelect
            :model-value="modelValue"
            compact
            key-button
            :hint="false"
            data-testid="ai-model"
            @update:model-value="chooseModel"
          />
        </AppSettingRow>
        <AppSettingRow
          :title="t('ai.effort.label')"
          :summary="t('ai.settings.effort_summary')"
        >
          <AiEffortSelect
            :model-value="effortValue"
            compact
            :disable="selectedModel?.reasoning === false"
            @update:model-value="chooseEffort"
          />
        </AppSettingRow>
        <AppSettingRow
          :title="jevKeySet ? t('ai.settings.manage_jev') : t('ai.settings.set_jev')"
          :summary="t('ai.settings.jev_summary')"
        >
          <AppButton
            size="sm"
            :label="t('ai.key.label')"
            data-testid="ai-jev-key"
            @click="jevDialogOpen = true"
          />
        </AppSettingRow>
      </section>
      <section v-else-if="shown === 'confirmations'">
        <AppSettingRow :title="t('ai.settings.allow_all')">
          <AppToggle
            :model-value="allowAll"
            :aria-label="t('ai.settings.allow_all')"
            data-testid="ai-allow-all"
            @update:model-value="setAllowAll"
          />
        </AppSettingRow>
      </section>
      <section
        v-else-if="shown === 'archive'"
        class="ai-settings__archive"
      >
        <AppSpinner v-if="archive.isPending.value || quickArchive.isPending.value" />
        <AppBanner
          v-else-if="archive.isError.value || quickArchive.isError.value"
          tone="error"
        >
          {{ t('ai.settings.archive_failed') }}
        </AppBanner>
        <AppEmptyState
          v-else-if="!archived.length"
          icon="archive"
          :text="t('ai.settings.archive_empty')"
        />
        <template v-else>
          <div class="ai-settings__archive-head">
            <AppInput
              v-model="archiveQuery"
              compact
              clearable
              autocomplete="off"
              class="ai-settings__archive-search"
              :prepend-icon="appIcons.search"
              :placeholder="t('ai.settings.archive_search_placeholder')"
              :aria-label="t('ai.settings.archive_search_placeholder')"
              data-testid="ai-archive-search"
            />
            <AppButton
              variant="danger-quiet"
              size="sm"
              :label="t('ai.common.delete_all')"
              data-testid="ai-delete-all"
              @click="removeAll"
            />
          </div>
          <AppEmptyState
            v-if="!shownArchived.length"
            icon="archive"
            :text="t('ai.settings.archive_no_match')"
          />
          <div
            v-else
            class="ai-settings__archived-list"
          >
            <div
              v-for="entry in shownArchived"
              :key="`${entry.kind}-${entry.chat.id}`"
              class="ai-archived"
              :data-testid="`ai-archived-${entry.chat.id}`"
            >
              <span
                class="ai-archived__kind"
                aria-hidden="true"
                :data-testid="`ai-archived-kind-${entry.chat.id}`"
              >
                <q-icon
                  :name="entry.kind === 'agent' ? appIcons.robot2 : appIcons.quickChat"
                  size="var(--dp-icon-sm)"
                />
                <AppTooltip>{{ entry.kind === "agent" ? t("ai.settings.archive_agent") : t("ai.settings.archive_quick") }}</AppTooltip>
              </span>
              <span class="ai-archived__title">
                {{ entry.chat.title }}
              </span>
              <AppIconButton
                :icon="appIcons.unarchive"
                :tooltip="t('ai.settings.restore')"
                :data-testid="`ai-restore-${entry.chat.id}`"
                @click="restore(entry)"
              />
              <AppIconButton
                :icon="appIcons.delete"
                :tooltip="t('ai.settings.delete_chat')"
                variant="danger-quiet"
                :data-testid="`ai-delete-${entry.chat.id}`"
                @click="remove(entry)"
              />
            </div>
          </div>
        </template>
      </section>
      <AiKeyDialog
        v-model="jevDialogOpen"
        :provider="JEV_PROVIDER"
        :provider-label="jevProviderLabel"
        :key-set="jevKeySet"
      />
    </template>
  </div>
</template>

<style scoped>
/* No scrollport of its own: the page surface scrolls. Its own made an empty
   archive show a scrollbar from an icon glyph's ink overflowing its line
   box by a couple of pixels. */
.ai-settings { flex: 1; min-height: 0; }
.ai-settings__group { border-bottom: 1px solid var(--dp-border-faint); }
.ai-settings__banner { margin-top: var(--dp-space-4); }
/* The panel's own column, like every other part: no narrower width of its own. */
.ai-settings__archive { display: flex; flex-direction: column; gap: var(--dp-space-3); width: 100%; }
.ai-settings__archive-head { display: flex; align-items: center; gap: var(--dp-space-3); }
.ai-settings__archive-search { flex: 1; min-width: 0; }
/* One framed list, its rows divided, rather than lines floating on the page. */
.ai-settings__archived-list { display: flex; flex-direction: column; border: 1px solid var(--dp-border-faint); border-radius: var(--dp-radius-panel); overflow: hidden; }
.ai-archived { display: flex; align-items: center; gap: var(--dp-space-1); min-width: 0; padding: var(--dp-space-2) var(--dp-space-3); }
.ai-archived + .ai-archived { border-top: 1px solid var(--dp-border-faint); }
.ai-archived__kind { flex: none; display: inline-flex; color: var(--dp-text-muted); }
.ai-archived__title { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
</style>
