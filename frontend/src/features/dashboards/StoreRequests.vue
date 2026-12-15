<script setup lang="ts">
import { computed } from "vue"

import { messageOf } from "@/shared/api/errors"
import { t } from "@/shared/i18n"
import { formatDateTime } from "@/shared/i18n/format"
import { AppButton, useToast } from "@/shared/ui"

import { useDeclineStoreAsk, useStoreRequests } from "./api"

/**
 * Who is waiting for the store to be set up, for the administrator (D554).
 *
 * Answered here, beside the setting up itself, rather than in the sheet that
 * announced it (D113): setting the store up is the yes, and declining is the
 * only other answer there is.
 */
const props = defineProps<{ enabled: boolean }>()

const toast = useToast()
const waiting = useStoreRequests(() => props.enabled)
const declining = useDeclineStoreAsk()
const asked = computed(() => waiting.data.value ?? [])

async function decline(requestId: string) {
  try {
    await declining.mutateAsync(requestId)
  } catch (cause) {
    toast.error(messageOf(cause, t("dashboards.setup.decline_failed")))
  }
}
</script>

<template>
  <div
    v-if="asked.length > 0"
    class="store-requests"
    data-testid="store-requests"
  >
    <h3 class="dp-page-title store-requests__title">
      {{ t('dashboards.setup.waiting_title') }}
    </h3>
    <div
      v-for="one in asked"
      :key="one.id"
      class="store-requests__row"
    >
      <span class="store-requests__who">
        {{ one.requester_name ?? one.requester_email }}
        <span class="store-requests__when">{{ formatDateTime(one.created_at) }}</span>
      </span>
      <AppButton
        variant="quiet"
        size="sm"
        :label="t('dashboards.setup.decline')"
        :loading="declining.isPending.value && declining.variables.value === one.id"
        :data-testid="`store-request-decline-${one.id}`"
        @click="decline(one.id)"
      />
    </div>
  </div>
</template>

<style scoped>
.store-requests {
  display: flex;
  flex-direction: column;
  gap: var(--dp-space-2);
  width: 100%;
}

.store-requests__title {
  font-size: var(--dp-font-size-lg);
}

.store-requests__row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--dp-space-3);
}

.store-requests__who {
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.store-requests__when {
  color: var(--dp-text-muted);
  font-size: var(--dp-font-size-sm);
}
</style>
