<script setup lang="ts">
import { computed } from "vue"

import type { SettingState } from "@/client"
import { useResetSetting } from "@/features/admin/api"
import { draftChanged, draftOf, readAny, settingWords } from "@/features/admin/settings"
import type { Draft, DraftProblem } from "@/features/admin/settings"
import { messageOf } from "@/shared/api/errors"
import { t } from "@/shared/i18n"
import { formatNumber } from "@/shared/i18n/format"
import {
  AppBadge,
  AppForm,
  AppIconButton,
  AppInput,
  AppSettingRow,
  AppToggle,
  appIcons,
  useToast,
} from "@/shared/ui"

/**
 * One setting an administrator may change (D548). It holds no draft of its
 * own: the section keeps every row's, so one Save sends all that changed.
 */
const props = defineProps<{ state: SettingState; draft?: Draft }>()
const emit = defineEmits<{ "update:draft": [draft: Draft]; reset: [] }>()

const toast = useToast()
const reset = useResetSetting()

const words = computed(() => settingWords(props.state.name))
const shown = computed<Draft>(
  () => props.draft ?? (props.state.type === "boolean" ? props.state.value === true : draftOf(props.state))
)
const changed = computed(() => props.draft !== undefined && draftChanged(props.state, props.draft))
const reading = computed(() => readAny(props.state, shown.value))

function problemText(problem: DraftProblem): string {
  switch (problem.kind) {
    case "number":
      return t("admin.settings.need_number")
    case "whole":
      return t("admin.settings.need_whole")
    case "required":
      return t("admin.settings.need_value")
    case "minimum":
      return t("admin.settings.at_least", { n: formatNumber(problem.bound) })
    case "maximum":
      return t("admin.settings.at_most", { n: formatNumber(problem.bound) })
  }
}

const error = computed(() =>
  changed.value && !reading.value.ok ? problemText(reading.value.problem) : ""
)

const inputType = computed(() => {
  if (props.state.type === "secret") return "password" as const
  if (props.state.type === "email") return "email" as const
  return "text" as const
})

const placeholder = computed(() =>
  props.state.type === "secret" && props.state.is_set ? t("admin.settings.secret_kept") : undefined
)

async function backToOriginal() {
  try {
    await reset.mutateAsync(props.state.name)
    emit("reset")
    toast.success(t("admin.settings.reset_done"))
  } catch (cause) {
    toast.error(messageOf(cause, t("admin.settings.not_saved")))
  }
}
</script>

<template>
  <AppSettingRow
    :title="words.title"
    :summary="words.hint || undefined"
    :data-testid="`setting-${state.name}`"
  >
    <template #title-after>
      <AppBadge
        v-if="state.waiting_for_restart"
        :label="t('admin.settings.waiting')"
        tone="warning"
        :data-testid="`setting-waiting-${state.name}`"
      />
      <AppBadge
        v-else-if="state.applies === 'restart'"
        :label="t('admin.settings.after_restart')"
        tone="info"
      />
    </template>

    <div class="setting-field__control">
      <AppToggle
        v-if="typeof shown === 'boolean'"
        :model-value="shown"
        :aria-label="words.title"
        :data-testid="`setting-input-${state.name}`"
        @update:model-value="emit('update:draft', $event)"
      />
      <AppForm
        v-else
        class="setting-field__form"
      >
        <!-- The mail server's user and password are not this site's sign-in:
             "off" alone does not stop a browser filling a user beside a
             password field, "new-password" does, and the data- attributes
             stop the password managers. -->
        <AppInput
          :model-value="shown"
          :type="inputType"
          :error="error"
          :placeholder="placeholder"
          :aria-label="words.title"
          :autocomplete="state.type === 'secret' ? 'new-password' : 'off'"
          data-1p-ignore
          data-lpignore="true"
          data-bwignore
          :data-testid="`setting-input-${state.name}`"
          @update:model-value="emit('update:draft', $event)"
        />
      </AppForm>
      <AppIconButton
        v-if="state.source === 'override'"
        :icon="appIcons.restartAlt"
        :tooltip="t('admin.settings.reset')"
        :data-testid="`setting-reset-${state.name}`"
        @click="backToOriginal"
      />
    </div>
  </AppSettingRow>
</template>

<style scoped>
.setting-field__control {
  display: flex;
  align-items: flex-start;
  gap: var(--dp-space-1);
}
.setting-field__form {
  flex: 1;
  min-width: 0;
}
</style>
