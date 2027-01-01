<script setup lang="ts">
import { appIcons } from "@/shared/ui"
import { computed, ref, watch } from "vue"

import type { CloudAccountPublic, ProviderKeyState } from "@/client"
import CloudAccountDialog from "@/features/cloudAccounts/CloudAccountDialog.vue"
import CloudAccountField from "@/features/cloudAccounts/CloudAccountField.vue"
import { useAwsRegions, useCloudAccounts, useVertexLocations } from "@/features/cloudAccounts/api"
import { t } from "@/shared/i18n"
import { DEFAULT_GROUP } from "@/shared/SchemaForm/jsonSchema"
import type { FieldSpec } from "@/shared/SchemaForm/jsonSchema"
import { AppBanner, AppButton, AppForm, AppIconButton, AppInput, AppRadioGroup, AppSelect, useToast } from "@/shared/ui"
import type { RadioOption, SelectOption, Tone } from "@/shared/ui"
import { WindowDialog } from "@/shared/windows"
import { messageOf } from "@/shared/api/errors"

import {
  checkAiAccount,
  checkAiKey,
  useAiSettings,
  useRemoveAiKey,
  useWriteAiAccount,
  useWriteAiKey,
} from "./api"
import { JEV_PROVIDER } from "./modelOptions"

type Provider = ProviderKeyState["provider"]
type Way = "key" | "account"
const props = defineProps<{
  modelValue: boolean
  provider: Provider
  providerLabel: string
  keySet: boolean
}>()
const emit = defineEmits<{ "update:modelValue": [value: boolean] }>()
const draft = ref("")
const revealed = ref(false)
const checking = ref(false)
// The check's answer stands in the form it was asked of, not in a toast over
// it: the window is stable, so the banner costs no geometry, and editing what
// was checked takes the answer away with the thing it was about.
const checkResult = ref<{ tone: Tone; message: string } | null>(null)
const writeKey = useWriteAiKey()
const writeAccount = useWriteAiAccount()
const removeKey = useRemoveAiKey()
const toast = useToast()
const settings = useAiSettings()
const state = computed(() => settings.data.value?.keys.find((one) => one.provider === props.provider))
const keyPage = computed(() => state.value?.key_page)
const keyPageHost = computed(() => (keyPage.value ? new URL(keyPage.value).host : ""))

// Gemini is reached by its key or, on Vertex AI, as a Google Cloud account
// (D502); Claude by its key or, on Amazon Bedrock, as an AWS account (D509).
const takesAccount = computed(() => state.value?.takes_account === true)
const onAws = computed(() => state.value?.account_kind === "aws")
const defaultLocation = computed(() => (onAws.value ? "us-east-1" : "global"))
const way = ref<Way>("key")
const wayOptions = computed<RadioOption[]>(() => [
  { value: "key", label: t("ai.key.way_key") },
  { value: "account", label: onAws.value ? t("ai.key.way_aws_account") : t("ai.key.way_account") },
])
const accountId = ref<string | null>(null)
const location = ref("global")
const project = ref("")
const accounts = useCloudAccounts(computed(() => props.modelValue && takesAccount.value))
const accountField = computed<FieldSpec>(() => ({
  name: "account",
  label: onAws.value ? t("ai.key.aws_account_label") : t("ai.key.account_label"),
  kind: "select",
  required: true,
  purpose: "cloud-account",
  accountKinds: [onAws.value ? "aws" : "gcp"],
  group: DEFAULT_GROUP,
}))
// Where Vertex AI answers, asked of Google for the account's project or the
// one named (D502). The project is read when its field is left, not on every
// key; with no list — Google refused — the location is typed.
const PROJECT_ID = /^[a-z][a-z0-9-]{4,28}[a-z0-9]$/
const listedProject = ref<string | null>(null)
function listProject() {
  const typed = project.value.trim()
  listedProject.value = PROJECT_ID.test(typed) ? typed : null
}
const locations = useVertexLocations(computed(() => (onAws.value ? null : accountId.value)), listedProject)
// Bedrock is reached in one of the account's regions (D461, D509).
const regions = useAwsRegions(
  computed(() => accountId.value ?? undefined),
  computed(() => props.modelValue && onAws.value && way.value === "account"),
)
const locationOptions = computed<SelectOption[]>(() => {
  const listed = onAws.value
    ? (regions.data.value ?? []).map((one) => ({ value: one.name, label: one.title ? `${one.name} · ${one.title}` : one.name }))
    : (locations.data.value ?? []).map((one) => ({ value: one.name, label: one.name }))
  if (listed.length === 0) return []
  const held = location.value.trim()
  const unseen = held !== "" && !listed.some((one) => one.value === held) ? [{ value: held, label: held }] : []
  return [...listed, ...unseen]
})
const makingAccount = ref(false)
const editingAccount = ref<CloudAccountPublic | null>(null)
const chosenAccount = computed(() =>
  accountId.value
    ? {
        account_id: accountId.value,
        location: location.value.trim() || defaultLocation.value,
        project: onAws.value ? null : project.value.trim() || null,
      }
    : null
)

watch([draft, way, accountId, location, project], () => {
  checkResult.value = null
})

watch(() => props.modelValue, (open) => {
  if (!open) return
  draft.value = ""
  revealed.value = false
  const stored = state.value?.account
  way.value = stored ? "account" : "key"
  accountId.value = stored?.account_id ?? null
  location.value = stored?.location ?? defaultLocation.value
  project.value = stored?.project ?? ""
  listProject()
})

const canSave = computed(() => (way.value === "key" ? draft.value.trim() !== "" : chosenAccount.value !== null))
const canCheck = computed(() => (way.value === "key" ? props.keySet || draft.value.trim() !== "" : chosenAccount.value !== null))
const subtitle = computed(() => {
  if (props.provider === JEV_PROVIDER) return t("ai.key.jev_subtitle")
  if (way.value === "account") {
    return onAws.value
      ? t("ai.key.aws_subtitle", { provider: props.providerLabel })
      : t("ai.key.account_subtitle", { provider: props.providerLabel })
  }
  return t("ai.key.subtitle", { provider: props.providerLabel })
})

async function save() {
  if (way.value === "account") return saveAccount()
  const key = draft.value.trim()
  if (!key) return
  try {
    await writeKey.mutateAsync({ provider: props.provider, key })
    draft.value = ""
    toast.success(props.provider === JEV_PROVIDER ? t("ai.key.jev_saved") : t("ai.key.saved", { provider: props.providerLabel }))
  } catch (cause) { toast.error(messageOf(cause, t("ai.key.save_failed"))) }
}
async function saveAccount() {
  const account = chosenAccount.value
  if (!account) return
  try {
    await writeAccount.mutateAsync({ provider: props.provider, account })
    toast.success(t("ai.key.account_saved", { provider: props.providerLabel }))
  } catch (cause) { toast.error(messageOf(cause, t("ai.key.save_failed"))) }
}
async function check() {
  checking.value = true
  try {
    // A key is checked as typed. Saving first and checking afterwards left a
    // wrong key stored for every model of the provider until it was cleared.
    const account = chosenAccount.value
    const result = way.value === "account" && account
      ? await checkAiAccount(props.provider, account)
      : await checkAiKey(props.provider, draft.value.trim() || null)
    checkResult.value = { tone: result.ok ? "success" : "error", message: result.message }
  } catch (cause) {
    checkResult.value = { tone: "error", message: messageOf(cause, t("ai.key.check_failed")) }
  }
  finally { checking.value = false }
}
async function clear() {
  try {
    await removeKey.mutateAsync(props.provider)
    draft.value = ""
    accountId.value = null
    toast.info(t("ai.key.removed", { provider: props.providerLabel }))
  } catch (cause) { toast.error(messageOf(cause, t("ai.key.remove_failed"))) }
}
</script>

<template>
  <WindowDialog
    :model-value="modelValue"
    :title="takesAccount ? t('ai.key.title_ways', { provider: providerLabel }) : t('ai.key.title', { provider: providerLabel })"
    :subtitle="subtitle"
    size="medium-form"
    sizing="stable"
    data-testid="ai-key-dialog"
    @update:model-value="emit('update:modelValue', $event)"
  >
    <AppForm layout="section">
      <AppRadioGroup
        v-if="takesAccount"
        v-model="way"
        :options="wayOptions"
        :aria-label="t('ai.key.title_ways', { provider: providerLabel })"
        data-testid="ai-key-way"
      />
      <template v-if="way === 'key'">
        <AppInput
          v-model="draft"
          :type="revealed ? 'text' : 'password'"
          :label="t('ai.key.label')"
          :placeholder="keySet && !state?.account ? t('ai.key.already_set') : undefined"
          autocomplete="new-password"
          data-testid="ai-provider-key"
          @keyup.enter="save"
        >
          <template #after>
            <AppIconButton
              :icon="revealed ? appIcons.visibilityOff : appIcons.visibility"
              :tooltip="revealed ? t('ai.key.hide') : t('ai.key.show')"
              @click="revealed = !revealed"
            />
          </template>
        </AppInput>
        <p
          v-if="keyPage"
          class="ai-key-dialog__page"
        >
          {{ keySet ? t('ai.key.issued_at') : t('ai.key.create_at') }}
          <a
            :href="keyPage"
            target="_blank"
            rel="noopener noreferrer"
            data-testid="ai-key-page"
          >
            {{ keyPageHost }}<q-icon
              :name="appIcons.openInNew"
              class="ai-key-dialog__page-icon"
            />
          </a>
        </p>
      </template>
      <template v-else>
        <CloudAccountField
          :field="accountField"
          :value="accountId"
          :disable="false"
          :accounts="accounts.data.value ?? []"
          data-testid="ai-key-account"
          @update="accountId = typeof $event === 'string' ? $event : null"
          @make="makingAccount = true"
          @edit="editingAccount = $event"
        />
        <AppInput
          v-if="!onAws"
          v-model="project"
          :label="t('ai.key.project_label')"
          :placeholder="t('ai.key.project_placeholder')"
          data-testid="ai-key-project"
          @blur="listProject"
          @keyup.enter="listProject"
        />
        <AppSelect
          v-if="locationOptions.length > 0"
          :model-value="location"
          :options="locationOptions"
          :label="onAws ? t('ai.key.region_label') : t('ai.key.location_label')"
          :hint="onAws ? t('ai.key.region_hint') : t('ai.key.location_hint')"
          data-testid="ai-key-location"
          @update:model-value="location = String($event)"
        />
        <AppInput
          v-else
          v-model="location"
          :label="onAws ? t('ai.key.region_label') : t('ai.key.location_label')"
          :hint="onAws ? t('ai.key.region_hint') : t('ai.key.location_hint')"
          data-testid="ai-key-location"
        />
      </template>
      <AppBanner
        v-if="checkResult"
        :tone="checkResult.tone"
        data-testid="ai-key-check-result"
      >
        {{ checkResult.message }}
      </AppBanner>
    </AppForm>
    <template #actions>
      <AppButton
        v-if="keySet"
        variant="danger-quiet"
        :label="t('ai.key.clear')"
        :loading="removeKey.isPending.value"
        data-testid="ai-key-clear"
        @click="clear"
      />
      <AppButton
        variant="quiet"
        :label="t('ai.key.check')"
        :disable="!canCheck"
        :loading="checking"
        data-testid="ai-key-check"
        @click="check"
      />
      <AppButton
        variant="quiet"
        :label="t('catalog.common.close')"
        @click="emit('update:modelValue', false)"
      />
      <AppButton
        :label="t('catalog.common.save')"
        :disable="!canSave"
        :loading="writeKey.isPending.value || writeAccount.isPending.value"
        data-testid="ai-key-save"
        @click="save"
      />
    </template>
    <CloudAccountDialog
      v-model="makingAccount"
      :kinds="['gcp']"
      @created="accountId = $event"
    />
    <CloudAccountDialog
      :model-value="editingAccount !== null"
      :account="editingAccount"
      @update:model-value="!$event && (editingAccount = null)"
    />
  </WindowDialog>
</template>

<style scoped>
.ai-key-dialog__page {
  margin: 0;
  color: var(--dp-text-muted);
}
.ai-key-dialog__page a {
  color: var(--dp-link);
  text-decoration: none;
}
.ai-key-dialog__page a:hover {
  text-decoration: underline;
}
.ai-key-dialog__page-icon {
  margin-inline-start: var(--dp-space-half);
  vertical-align: text-top;
}
</style>
