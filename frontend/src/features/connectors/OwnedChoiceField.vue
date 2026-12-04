<script setup lang="ts">
import { computed } from "vue"

import type { FieldSpec } from "@/shared/SchemaForm/jsonSchema"
import { AppButton, AppSelect } from "@/shared/ui"
import type { SelectOption } from "@/shared/ui"

/** A way to make a new one: "New key", "Import". */
export interface Maker {
  id: string
  label: string
  icon: string
}

/**
 * A field of the connection form that names something the person owns — a
 * cloud account, an SSH key — chosen, made and looked after from its own list,
 * where the form asks for it (D146, D451). With nothing of the kind yet there
 * is no list to open, so the ways to make one stand in its place.
 */
const props = defineProps<{
  field: FieldSpec
  value: unknown
  disable: boolean
  /** The person's own, each with its row's buttons. */
  choices: readonly SelectOption[]
  makers: readonly Maker[]
  /** What stands in place of the list while there is nothing to choose. */
  emptyText: string
  /** Why the form refused this field, said under it as any field says it. */
  error?: string
  /** A row's own command is under way after the list closed: the field spins (D537). */
  loading?: boolean
}>()
const emit = defineEmits<{
  update: [value: unknown]
  make: [maker: string]
  action: [option: SelectOption]
  remove: [option: SelectOption]
}>()

// The makers are rows of the list too. The prefix cannot be an id the server
// issues, which are UUIDs.
const MAKE = "make:"

const options = computed<SelectOption[]>(() => [
  ...props.choices,
  ...props.makers.map((maker, index) => ({
    value: `${MAKE}${maker.id}`,
    label: maker.label,
    icon: maker.icon,
    separator: index === 0 && props.choices.length > 0,
  })),
])

function choose(value: unknown) {
  if (typeof value === "string" && value.startsWith(MAKE)) emit("make", value.slice(MAKE.length))
  else emit("update", value)
}
</script>

<template>
  <div
    v-if="choices.length === 0"
    class="owned-choice__empty"
    :data-testid="`field-${field.name}-empty`"
  >
    <span class="owned-choice__label">{{ field.label }}</span>
    <div class="owned-choice__empty-body">
      <span class="dp-helper">{{ emptyText }}</span>
      <span
        v-if="error"
        class="dp-helper owned-choice__error"
        role="alert"
        :data-testid="`field-${field.name}-error`"
      >{{ error }}</span>
      <div class="owned-choice__makers">
        <AppButton
          v-for="(maker, index) in makers"
          :key="maker.id"
          size="sm"
          :variant="index === 0 ? undefined : 'quiet'"
          :icon="maker.icon"
          :label="maker.label"
          :disable="disable"
          :data-testid="`field-${field.name}-make-${maker.id}`"
          @click="emit('make', maker.id)"
        />
      </div>
    </div>
  </div>
  <AppSelect
    v-else
    :data-testid="`field-${field.name}`"
    :model-value="value"
    :options="options"
    :label="field.label"
    :hint="field.description"
    :error="error"
    :disable="disable"
    :loading="loading"
    @update:model-value="choose"
    @option-action="emit('action', $event)"
    @option-remove="emit('remove', $event)"
  />
</template>

<style scoped>
/* The label column and the box beside it, as a field of the form stands: the
   column's width already holds the space before the box. */
.owned-choice__empty {
  display: flex;
  align-items: flex-start;
}
.owned-choice__label {
  width: var(--dp-form-label-width, auto);
  flex: none;
  padding-top: var(--dp-space-2);
}
.owned-choice__empty-body {
  display: flex;
  flex: 1;
  flex-direction: column;
  align-items: flex-start;
  gap: var(--dp-space-2);
  padding: var(--dp-space-3);
  border: 1px dashed var(--dp-border);
  border-radius: var(--dp-radius-control);
}
.owned-choice__error {
  color: var(--dp-content-error);
}
.owned-choice__makers {
  display: flex;
  gap: var(--dp-space-2);
}
</style>
