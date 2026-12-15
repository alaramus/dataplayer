<script setup lang="ts">
import { appIcons } from "@/shared/ui"

import { messageOf } from "@/shared/api/errors"
import { t } from "@/shared/i18n"
import { AppButton, useToast } from "@/shared/ui"

import { useAskStore, useCancelStoreAsk } from "./api"

/**
 * Asking the administrator to set the store up, and taking the ask back (D554).
 *
 * One press sends it; while it waits the screen says so and offers the taking
 * back instead of a second press, which would only hand back the same row.
 */
const props = defineProps<{ mayRequest: boolean; requested: boolean }>()

const toast = useToast()
const asking = useAskStore()
const cancelling = useCancelStoreAsk()

async function ask() {
  try {
    await asking.mutateAsync()
    toast.success(t("dashboards.setup.request_sent"))
  } catch (cause) {
    toast.error(messageOf(cause, t("dashboards.setup.ask_failed")))
  }
}

async function cancel() {
  try {
    await cancelling.mutateAsync()
  } catch (cause) {
    toast.error(messageOf(cause, t("dashboards.setup.withdraw_failed")))
  }
}
</script>

<template>
  <div
    v-if="props.mayRequest && !props.requested"
    class="store-ask"
  >
    <AppButton
      variant="secondary"
      :icon="appIcons.send"
      :label="t('dashboards.setup.ask_admin')"
      :loading="asking.isPending.value"
      data-testid="store-request"
      @click="ask"
    />
  </div>
  <div
    v-else-if="props.mayRequest && props.requested"
    class="store-ask"
  >
    <p class="store-ask__text">
      {{ t('dashboards.setup.request_waiting') }}
    </p>
    <AppButton
      variant="quiet"
      :label="t('dashboards.setup.withdraw_request')"
      :loading="cancelling.isPending.value"
      data-testid="store-request-cancel"
      @click="cancel"
    />
  </div>
</template>

<style scoped>
.store-ask {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--dp-space-2);
}

.store-ask__text {
  margin: 0;
  color: var(--dp-text-muted);
}
</style>
