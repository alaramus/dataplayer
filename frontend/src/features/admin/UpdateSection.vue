<script setup lang="ts">
import { computed, ref } from "vue"

import type { UpdateState } from "@/client"
import { useCheckUpdate, useStartUpdate, useUpdateState } from "@/features/admin/api"
import { UPDATE_COMMAND, canStartUpdate, targetOf } from "@/features/admin/update"
import { copyText } from "@/shared/clipboard"
import { messageOf } from "@/shared/api/errors"
import { t } from "@/shared/i18n"
import { AppBanner, AppButton, AppSpinner, useConfirm, useToast } from "@/shared/ui"

/**
 * Updating this installation (D553), Administration's own section beside
 * Users and the server settings: the current version and what a press
 * would do here.
 *
 * Where the server may not be updated from the interface — the internet,
 * a checkout — the screen says so and gives the way by hand instead of
 * hiding (D82). The server's answer carries the place; this only reads it.
 */
const state = useUpdateState()
const check = useCheckUpdate()
const start = useStartUpdate()
const toast = useToast()
const confirm = useConfirm()

const checked = ref<UpdateState | null>(null)
const started = ref<string | null>(null)

const shown = computed(() => checked.value ?? state.data.value)
const target = computed(() => (shown.value ? targetOf(shown.value) : null))
const busy = computed(() => check.isPending.value || start.isPending.value)

async function ask() {
  try {
    checked.value = await check.mutateAsync()
  } catch (error) {
    toast.error(messageOf(error, t("admin.settings.update.check_failed")))
  }
}

async function update() {
  const version = target.value
  if (version === null) return
  const ok = await confirm({
    title: t("admin.settings.update.update_title"),
    message: t("admin.settings.update.update_message", { version }),
    confirmLabel: t("admin.settings.update.update_confirm"),
  })
  if (!ok) return
  try {
    await start.mutateAsync()
    started.value = version
  } catch (error) {
    toast.error(messageOf(error, t("admin.settings.update.start_failed")))
  }
}

async function copyCommand() {
  await copyText(UPDATE_COMMAND, { from: "other" })
  toast.success(t("admin.settings.update.command_copied"))
}
</script>

<template>
  <div class="update-section">
    <div
      v-if="state.isLoading.value"
      class="update-section__waiting"
    >
      <AppSpinner />
    </div>

    <template v-else-if="shown">
      <p class="dp-helper">
        {{ t("admin.settings.update.current_version", { version: shown.current_version }) }}
      </p>

      <AppBanner
        v-if="started !== null"
        tone="info"
        data-testid="update-restarting"
      >
        <span>
          {{ t("admin.settings.update.started", { version: started }) }}
          {{ t("admin.settings.update.restarting") }}
        </span>
      </AppBanner>

      <AppBanner
        v-else-if="shown.blocked_reason === 'internet'"
        tone="warning"
        data-testid="update-blocked-internet"
      >
        <span>
          {{ t("admin.settings.update.internet_blocked") }}
          <code>{{ UPDATE_COMMAND }}</code>
        </span>
        <template #action>
          <AppButton
            variant="quiet"
            :label="t('admin.settings.update.copy_command')"
            data-testid="update-copy-command"
            @click="copyCommand"
          />
        </template>
      </AppBanner>

      <AppBanner
        v-else-if="shown.blocked_reason === 'checkout'"
        tone="warning"
        data-testid="update-blocked-checkout"
      >
        {{ t("admin.settings.update.checkout_blocked") }}
      </AppBanner>

      <template v-else>
        <AppBanner
          v-if="shown.check_unavailable"
          tone="error"
          data-testid="update-check-failed"
        >
          {{ t("admin.settings.update.check_failed") }}
        </AppBanner>
        <AppBanner
          v-else-if="shown.update_available === false"
          tone="info"
          data-testid="update-up-to-date"
        >
          {{ t("admin.settings.update.up_to_date") }}
        </AppBanner>
        <AppBanner
          v-else-if="target !== null"
          tone="info"
          data-testid="update-available"
        >
          {{ t("admin.settings.update.available", { version: target }) }}
        </AppBanner>

        <div class="update-section__actions">
          <AppButton
            variant="quiet"
            :label="t('admin.settings.update.check')"
            :loading="check.isPending.value"
            :disable="busy || started !== null"
            data-testid="update-check"
            @click="ask"
          />
          <AppButton
            v-if="canStartUpdate(shown)"
            :label="t('admin.settings.update.update_button', { version: target ?? '' })"
            :loading="start.isPending.value"
            :disable="busy || started !== null"
            data-testid="update-start"
            @click="update"
          />
        </div>
      </template>
    </template>
  </div>
</template>

<style scoped>
.update-section {
  display: flex;
  flex-direction: column;
  gap: var(--dp-space-4);
}
.update-section__waiting {
  display: flex;
  justify-content: center;
  padding: var(--dp-space-5);
}
.update-section__actions {
  display: flex;
  gap: var(--dp-space-2);
}
</style>
