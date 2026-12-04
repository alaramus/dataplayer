<script setup lang="ts">
import { ref, watch } from "vue"

import { AppBanner, AppButton, AppInput, AppForm } from "@/shared/ui"
import { t } from "@/shared/i18n"
import { WindowDialog } from "@/shared/windows"

const props = defineProps<{
  modelValue: boolean
  name: string
  currentDefault: string | null
  saving: boolean
  error: string
}>()
const emit = defineEmits<{
  "update:modelValue": [value: boolean]
  save: [value: string]
  drop: []
}>()
const value = ref("")
/** Which of the two commands the pending save came from, so only it spins (D537). */
const dropping = ref(false)
function save(): void {
  dropping.value = false
  emit("save", value.value)
}
function drop(): void {
  dropping.value = true
  emit("drop")
}

watch(
  () => props.modelValue,
  (open) => {
    if (open) value.value = ""
  },
  { immediate: true }
)
</script>

<template>
  <WindowDialog
    :model-value="modelValue"
    sizing="stable"
    size="compact-form"
    :title="t('structure.default_dialog.title', { name })"
    data-testid="structure-default-dialog"
    @update:model-value="emit('update:modelValue', $event)"
  >
    <AppForm layout="section">
      <AppBanner
        v-if="error"
        tone="error"
        data-testid="structure-default-error"
      >
        {{ error }}
      </AppBanner>
      <div v-if="currentDefault !== null">
        {{ t('structure.default_dialog.current') }} <code>{{ currentDefault }}</code>
      </div>
      <AppInput
        :model-value="value"
        :label="t('structure.default_dialog.value')"
        :hint="t('structure.default_dialog.hint')"
        :disable="saving"
        data-testid="structure-default-value"
        @update:model-value="value = $event"
      />
    </AppForm>
    <template #actions>
      <AppButton
        v-if="currentDefault !== null"
        :label="t('structure.default_dialog.drop')"
        variant="danger-quiet"
        :disable="saving && !dropping"
        :loading="saving && dropping"
        data-testid="structure-default-drop"
        @click="drop"
      />
      <AppButton
        :label="t('catalog.common.cancel')"
        variant="quiet"
        :disable="saving"
        @click="emit('update:modelValue', false)"
      />
      <AppButton
        :label="t('structure.default_dialog.set')"
        :disable="saving && dropping"
        :loading="saving && !dropping"
        data-testid="structure-default-save"
        @click="save"
      />
    </template>
  </WindowDialog>
</template>
