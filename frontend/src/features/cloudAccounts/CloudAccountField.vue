<script setup lang="ts">
import { computed } from "vue"

import type { CloudAccountPublic } from "@/client"
import { accountRows } from "@/features/cloudAccounts/accounts"
import { useDeleteCloudAccount } from "@/features/cloudAccounts/api"
import OwnedChoiceField from "@/features/connectors/OwnedChoiceField.vue"
import { messageOf } from "@/shared/api/errors"
import { t } from "@/shared/i18n"
import type { FieldSpec } from "@/shared/SchemaForm/jsonSchema"
import { appIcons, useConfirm, useToast } from "@/shared/ui"
import type { SelectOption } from "@/shared/ui"

/** A connection's cloud account, chosen, made, changed and deleted where the form asks for it (D451). */
const props = defineProps<{
  field: FieldSpec
  value: unknown
  disable: boolean
  accounts: readonly CloudAccountPublic[]
  error?: string
}>()
const emit = defineEmits<{
  update: [value: unknown]
  make: []
  edit: [account: CloudAccountPublic]
}>()

const toast = useToast()
const confirm = useConfirm()
const removeAccount = useDeleteCloudAccount()

const rows = computed(() => accountRows(props.accounts, props.field.accountKinds))
const makers = computed(() => [
  { id: "account", label: t("cloud_accounts.field.make"), icon: appIcons.add },
])

function accountOf(option: SelectOption): CloudAccountPublic | undefined {
  return props.accounts.find((account) => account.id === option.value)
}

function edit(option: SelectOption) {
  const account = accountOf(option)
  if (account) emit("edit", account)
}

async function remove(option: SelectOption) {
  const account = accountOf(option)
  if (!account) return
  const sure = await confirm({
    title: t("cloud_accounts.section.delete_title"),
    message: t("cloud_accounts.section.delete_message", { name: account.name }),
    confirmLabel: t("cloud_accounts.section.delete"),
    danger: true,
  })
  if (!sure) return
  try {
    await removeAccount.mutateAsync(account.id)
    if (props.value === account.id) emit("update", null)
  } catch (cause) {
    toast.error(messageOf(cause, t("cloud_accounts.section.delete_failed")))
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
    :loading="removeAccount.isPending.value"
    :empty-text="t('cloud_accounts.field.none')"
    @update="emit('update', $event)"
    @make="emit('make')"
    @action="edit"
    @remove="remove"
  />
</template>
