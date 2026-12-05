<script setup lang="ts">
import { computed, inject, ref } from "vue"

import type { ContentRequest, DeferredRead } from "@/client"
import { useContent } from "@/features/content/api"
import { messageOf } from "@/shared/api/errors"
import { t } from "@/shared/i18n"
import { AppBanner, AppSpinner } from "@/shared/ui"

import ViewValue from "./ViewValue.vue"
import { VIEW_CONNECTOR } from "./view"

/**
 * A section's content read only once it is opened (D543): mounted by the
 * section when it opens, so a page of cards asks for none of it.
 */
const props = defineProps<{ read: DeferredRead }>()

const connectorId = inject(VIEW_CONNECTOR, ref(""))
const request = computed<ContentRequest>(() => ({
  node_id: props.read.node_id,
  representation: props.read.representation,
}))
const content = useContent(connectorId, request)
const sql = computed(() => (content.data.value?.kind === "sql" ? content.data.value : null))
</script>

<template>
  <AppBanner
    v-if="connectorId === ''"
    tone="warning"
  >
    {{ t("content.view.deferred_unavailable") }}
  </AppBanner>
  <AppBanner
    v-else-if="content.isError.value"
    tone="error"
    data-testid="view-deferred-error"
  >
    {{ messageOf(content.error.value, t("content.view.deferred_failed")) }}
  </AppBanner>
  <AppSpinner v-else-if="content.isPending.value" />
  <div
    v-else-if="sql"
    class="view-deferred"
    data-testid="view-deferred"
  >
    <AppBanner
      v-if="sql.notice"
      tone="info"
    >
      {{ sql.notice }}
    </AppBanner>
    <ViewValue
      v-if="sql.text"
      :value="{ kind: 'code', text: sql.text, truncated: sql.truncated }"
    />
  </div>
</template>

<style scoped>
.view-deferred {
  display: flex;
  flex-direction: column;
  gap: var(--dp-space-2);
}
</style>
