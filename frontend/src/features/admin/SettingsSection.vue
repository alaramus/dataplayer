<script setup lang="ts">
import { computed, ref } from "vue"

import type { SettingState } from "@/client"
import SettingField from "@/features/admin/SettingField.vue"
import { useChangeSettings, useInstallationSettings } from "@/features/admin/api"
import {
  editableGroups,
  fixedSettings,
  pendingOf,
  settingPartOf,
  settingWords,
} from "@/features/admin/settings"
import type { Draft } from "@/features/admin/settings"
import { messageOf } from "@/shared/api/errors"
import { t } from "@/shared/i18n"
import { AppBanner, AppButton, AppSpinner, AppTable, useToast } from "@/shared/ui"
import type { TableColumns } from "@/shared/ui"

/**
 * The installation's settings (D548), one screen per group as the list
 * beside it names them; the last screen is what only `.env` and the compose
 * file change, shown so nobody has to open a shell to learn what the server
 * runs with.
 *
 * Changes wait here, across the screens, until one Save sends them together:
 * a value saved per row asked for as many presses as there were rows.
 */
const props = defineProps<{ part?: string }>()

const settings = useInstallationSettings()

// A command, not words: the same in every language.
const RESTART_COMMAND = "docker compose restart backend"

const all = computed(() => settings.data.value ?? [])
const shown = computed(() => settingPartOf(props.part))
const group = computed(() => editableGroups(all.value).find((entry) => entry.group === shown.value))
const fixed = computed(() => fixedSettings(all.value))
const waiting = computed(() => all.value.filter((state) => state.waiting_for_restart))

const toast = useToast()
const change = useChangeSettings()
const drafts = ref<Record<string, Draft>>({})
const pending = computed(() => pendingOf(all.value, drafts.value))

function edit(name: string, draft: Draft) {
  drafts.value = { ...drafts.value, [name]: draft }
}

function forget(name: string) {
  drafts.value = Object.fromEntries(Object.entries(drafts.value).filter(([key]) => key !== name))
}

function discard() {
  drafts.value = {}
}

async function saveAll() {
  if (!pending.value.valid || pending.value.count === 0) return
  const names = Object.keys(pending.value.values)
  try {
    await change.mutateAsync(pending.value.values)
    drafts.value = {}
    const later = all.value.some((state) => names.includes(state.name) && state.applies === "restart")
    toast.success(later ? t("admin.settings.saved_restart") : t("admin.settings.saved"))
  } catch (cause) {
    toast.error(messageOf(cause, t("admin.settings.not_saved")))
  }
}

function fixedValue(state: SettingState): string {
  if (state.kind === "hidden") {
    return state.is_set ? t("admin.settings.hidden_set") : t("admin.settings.hidden_unset")
  }
  if (state.value === null || state.value === "") return "—"
  if (typeof state.value === "boolean") {
    return state.value ? t("admin.settings.on") : t("admin.settings.off")
  }
  return String(state.value)
}

const columns = computed<TableColumns>(() => [
  { name: "name", label: t("admin.settings.columns.name"), field: "name", align: "left", sortable: true },
  { name: "value", label: t("admin.settings.columns.value"), field: (state: SettingState) => fixedValue(state), align: "left" },
])
</script>

<template>
  <div class="settings-section">
    <div
      v-if="settings.isLoading.value"
      class="settings-section__waiting"
    >
      <AppSpinner />
    </div>

    <template v-else>
      <div
        v-if="pending.count > 0"
        class="settings-section__save"
        data-testid="settings-save-bar"
      >
        <span class="dp-helper">{{ t("admin.settings.changed_count", { n: pending.count }) }}</span>
        <AppButton
          variant="quiet"
          :label="t('admin.settings.discard')"
          data-testid="settings-discard"
          @click="discard"
        />
        <AppButton
          :label="t('admin.settings.save')"
          :disable="!pending.valid"
          data-testid="settings-save"
          @click="saveAll"
        />
      </div>
      <AppBanner
        v-if="waiting.length > 0"
        tone="warning"
        data-testid="settings-waiting"
      >
        {{ t("admin.settings.waiting_banner", { names: waiting.map((state) => settingWords(state.name).title).join(", ") }) }}
        <code>{{ RESTART_COMMAND }}</code>
      </AppBanner>

      <section
        v-if="group"
        class="settings-section__group"
        :data-testid="`settings-group-${group.group}`"
      >
        <SettingField
          v-for="state in group.settings"
          :key="state.name"
          :state="state"
          :draft="drafts[state.name]"
          @update:draft="edit(state.name, $event)"
          @reset="forget(state.name)"
        />
      </section>

      <section
        v-else-if="shown === 'fixed'"
        class="settings-section__group"
        data-testid="settings-group-fixed"
      >
        <p class="dp-helper">
          {{ t("admin.settings.fixed_summary") }}
        </p>
        <AppTable
          :rows="fixed"
          :columns="columns"
          row-key="name"
          compact
          :paged="false"
          data-testid="settings-fixed"
        >
          <template #body-cell-name="cellProps">
            <q-td :props="cellProps">
              <code>{{ cellProps.value }}</code>
            </q-td>
          </template>
        </AppTable>
      </section>
    </template>
  </div>
</template>

<style scoped>
.settings-section {
  display: flex;
  flex-direction: column;
  gap: var(--dp-space-4);
}
.settings-section__waiting {
  display: flex;
  justify-content: center;
  padding: var(--dp-space-5);
}
/* At the top of the screen, where it is seen without scrolling. */
.settings-section__save {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: var(--dp-space-2);
}
.settings-section__group {
  display: flex;
  flex-direction: column;
}
</style>
