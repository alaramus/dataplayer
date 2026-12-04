<script setup lang="ts">
import { computed } from "vue"

import type { SshKeyPublic } from "@/client"
import OwnedChoiceField from "@/features/connectors/OwnedChoiceField.vue"
import { useDeleteSshKey } from "@/features/sshKeys/api"
import { keyRows } from "@/features/sshKeys/keys"
import { messageOf } from "@/shared/api/errors"
import { copyText } from "@/shared/clipboard"
import { t } from "@/shared/i18n"
import type { FieldSpec } from "@/shared/SchemaForm/jsonSchema"
import { appIcons, useConfirm, useToast } from "@/shared/ui"
import type { SelectOption } from "@/shared/ui"

/** A connection's SSH key, chosen, made, imported and deleted where the form asks for it (D146). */
const props = defineProps<{
  field: FieldSpec
  value: unknown
  disable: boolean
  keys: readonly SshKeyPublic[]
  error?: string
}>()
const emit = defineEmits<{
  update: [value: unknown]
  make: [mode: "generate" | "import"]
}>()

const toast = useToast()
const confirm = useConfirm()
const removeKey = useDeleteSshKey()

const rows = computed(() => keyRows(props.keys))
const makers = computed(() => [
  { id: "generate", label: t("ssh_keys.field.make"), icon: appIcons.createSshKey },
  { id: "import", label: t("ssh_keys.field.import"), icon: appIcons.importSshKey },
])

function keyOf(option: SelectOption): SshKeyPublic | undefined {
  return props.keys.find((key) => key.id === option.value)
}

async function copyPublic(option: SelectOption) {
  const key = keyOf(option)
  if (!key) return
  await copyText(key.public_key, { from: "key", detail: key.name })
  toast.success(t("ssh_keys.section.public_copied"))
}

async function remove(option: SelectOption) {
  const key = keyOf(option)
  if (!key) return
  const sure = await confirm({
    title: t("ssh_keys.section.delete_title"),
    message: t("ssh_keys.section.delete_message", { name: key.name }),
    confirmLabel: t("ssh_keys.section.delete"),
    danger: true,
  })
  if (!sure) return
  try {
    await removeKey.mutateAsync(key.id)
    if (props.value === key.id) emit("update", null)
  } catch (cause) {
    toast.error(messageOf(cause, t("ssh_keys.section.delete_failed")))
  }
}
</script>

<template>
  <OwnedChoiceField
    :field="field"
    :value="value"
    :disable="disable"
    :error="error"
    :choices="rows"
    :makers="makers"
    :loading="removeKey.isPending.value"
    :empty-text="t('ssh_keys.field.none')"
    @update="emit('update', $event)"
    @make="emit('make', $event === 'import' ? 'import' : 'generate')"
    @action="copyPublic"
    @remove="remove"
  />
</template>
