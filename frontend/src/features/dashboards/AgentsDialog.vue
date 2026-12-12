<script setup lang="ts">
import { appIcons } from "@/shared/ui"
import { computed, nextTick, ref, useTemplateRef, watch } from "vue"

import type { AgentHost, AgentKey, AgentPublic, ConnectorReporting } from "@/client"
import { connectorIcon } from "@/features/connectors/adapters"
import { messageOf } from "@/shared/api/errors"
import { copyText } from "@/shared/clipboard"
import { saveBrowserDownload } from "@/shared/download"
import { t } from "@/shared/i18n"
import { serverUrl } from "@/shared/servers/context"
import {
  AppButton,
  AppCopyButton,
  AppForm,
  AppIconButton,
  AppInput,
  AppSection,
  AppSelect,
  AppTable,
  AppToggle,
  AppTooltip,
  useConfirm,
  useToast,
} from "@/shared/ui"
import type { TableColumns } from "@/shared/ui"
import { WindowDialog } from "@/shared/windows"

import { hardwareWording, hostDetailWording, systemWording, upWording } from "./hostFacts"

import { AGENT_COMPOSE_FILENAME, composeSnippet, lastHeardWording } from "./agentSnippet"
import {
  readAgentKey,
  useAgents,
  useCreateAgent,
  useDeleteAgent,
  useHosts,
  usePurgeAgent,
  usePurgeConnector,
  useReporting,
  useRotateAgentKey,
  useUpdateReporting,
} from "./api"

/**
 * What reports metrics: the agents of the person looking — registering one
 * hands out the key it signs under, and the Compose file to start it with —,
 * the hosts those agents report and what each is (D130), and the connections
 * they may see whose type reports about itself, switched on by their owners
 * (D128).
 *
 * Agents and connections are two views rather than one column: stacked, the
 * Compose file a new agent is started with came up under every connection,
 * below the fold, where nobody who did not know it was there would look.
 */
const open = defineModel<boolean>({ required: true })

const VIEWS = [
  { value: "agents", get label() { return t("dashboards.agents.agents") } },
  { value: "connections", get label() { return t("dashboards.agents.connections") } },
] as const
const view = ref<(typeof VIEWS)[number]["value"]>("agents")
const viewTabs = useTemplateRef<HTMLElement>("viewTabs")

/** A view starts at its top: the scroll of the other one means nothing here. */
async function choose(next: (typeof VIEWS)[number]["value"]) {
  view.value = next
  await nextTick()
  viewTabs.value?.scrollIntoView({ block: "nearest" })
}

const toast = useToast()
const confirm = useConfirm()
const agents = useAgents(open)
const creating = useCreateAgent()
const rotating = useRotateAgentKey()
const deleting = useDeleteAgent()
const purging = usePurgeAgent()
const hosts = useHosts(open)

// One agent key may report several hosts, and two agents one host name.
const hostRows = computed(() => (hosts.data.value ?? []).map((host) => ({ ...host, key: `${host.agent_id}/${host.host}` })))

const hostColumns = computed<TableColumns>(() => [
  { name: "host", label: t("dashboards.agents.host"), field: "host", align: "left" },
  { name: "agent", label: t("dashboards.agents.agent"), field: "agent_name", align: "left" },
  { name: "system", label: t("dashboards.agents.system"), field: (row: AgentHost) => systemWording(row), align: "left" },
  { name: "hardware", label: t("dashboards.agents.hardware"), field: (row: AgentHost) => hardwareWording(row), align: "left" },
  { name: "up", label: t("dashboards.agents.up_for"), field: "booted_at", align: "left" },
  { name: "heard", label: t("dashboards.agents.last_heard"), field: "last_seen", align: "left" },
])

const reporting = useReporting(open)
const updating = useUpdateReporting()
const purgingConnector = usePurgeConnector()

const INTERVALS: { value: ConnectorReporting["interval_seconds"]; readonly label: string }[] = [
  { value: 15, get label() { return t("dashboards.agents.every_15_s") } },
  { value: 30, get label() { return t("dashboards.agents.every_30_s") } },
  { value: 60, get label() { return t("dashboards.agents.every_minute") } },
  { value: 300, get label() { return t("dashboards.agents.every_5_minutes") } },
]

const connectionColumns = computed<TableColumns>(() => [
  { name: "name", label: t("dashboards.agents.connection"), field: "name", align: "left" },
  { name: "reports", label: t("dashboards.agents.reports"), field: "enabled", align: "left" },
  { name: "interval", label: t("dashboards.agents.how_often"), field: "interval_seconds", align: "left" },
  { name: "heard", label: t("dashboards.agents.last_reported"), field: "last_heard_at", align: "left" },
  { name: "actions", label: "", field: "connector_id", align: "right" },
])

async function report(row: ConnectorReporting, patch: Partial<Pick<ConnectorReporting, "enabled" | "interval_seconds">>) {
  try {
    await updating.mutateAsync({
      connectorId: row.connector_id,
      body: { enabled: patch.enabled ?? row.enabled, interval_seconds: patch.interval_seconds ?? row.interval_seconds },
    })
  } catch (cause) {
    toast.error(messageOf(cause, t("dashboards.agents.reporting_failed")))
  }
}

async function purgeConnector(row: ConnectorReporting) {
  const sure = await confirm({
    title: t("dashboards.common.delete_samples_title"),
    message: t("dashboards.agents.purge_connector", { name: row.name }),
    confirmLabel: t("dashboards.common.delete_samples"),
    danger: true,
  })
  if (!sure) return
  try {
    toast.success((await purgingConnector.mutateAsync(row.connector_id)).message)
  } catch (cause) {
    toast.error(messageOf(cause, t("dashboards.common.samples_not_deleted")))
  }
}

const newName = ref("")
const shown = ref<AgentKey | null>(null)
const hostname = ref("")
/** The Compose text is the fallback: the file is downloaded ready-made. */
const composeTextShown = ref(false)
const now = ref(Date.now())

watch(open, (isOpen) => {
  if (!isOpen) {
    shown.value = null
    composeTextShown.value = false
  } else view.value = "agents"
  now.value = Date.now()
})

const columns = computed<TableColumns>(() => [
  { name: "name", label: t("dashboards.agents.agent"), field: "name", align: "left" },
  { name: "heard", label: t("dashboards.agents.last_heard"), field: "last_heard_at", align: "left" },
  { name: "actions", label: "", field: "id", align: "right" },
])

const rows = computed(() => agents.data.value ?? [])

const snippet = computed(() => {
  if (shown.value === null) return ""
  return composeSnippet({
    key: shown.value.key,
    port: shown.value.udp_port,
    serverHost: new URL(serverUrl("/")).hostname,
    hostname: hostname.value,
  })
})

const composeBlock = useTemplateRef<HTMLElement>("composeBlock")

/**
 * The key and how to start the agent, brought into view: it is the answer.
 * Scrolled to by the download, so the whole panel comes up with it.
 */
async function show(answer: AgentKey) {
  shown.value = answer
  hostname.value = ""
  composeTextShown.value = false
  await nextTick()
  composeBlock.value?.scrollIntoView({ block: "nearest" })
}

function downloadCompose() {
  saveBrowserDownload(
    new Blob([snippet.value], { type: "text/yaml;charset=utf-8" }),
    AGENT_COMPOSE_FILENAME,
  )
}

/**
 * Synchronous on purpose: a local answer leaves the button free at once
 * (D537), and the text opens right under the button the press is on —
 * scrolling the window to a block taller than it moved the button itself,
 * which read as a blink on every opening and closing.
 */
function toggleComposeText() {
  composeTextShown.value = !composeTextShown.value
}

async function register() {
  const name = newName.value.trim()
  if (name === "") return
  try {
    show(await creating.mutateAsync(name))
    newName.value = ""
  } catch (cause) {
    toast.error(messageOf(cause, t("dashboards.agents.register_failed")))
  }
}

async function showKey(agent: AgentPublic) {
  try {
    show(await readAgentKey(agent.id))
  } catch (cause) {
    toast.error(messageOf(cause, t("dashboards.agents.key_failed")))
  }
}

async function rotate(agent: AgentPublic) {
  const sure = await confirm({
    title: t("dashboards.agents.rotate_title"),
    message: t("dashboards.agents.rotate_message", { name: agent.name }),
    confirmLabel: t("dashboards.agents.rotate"),
  })
  if (!sure) return
  try {
    show(await rotating.mutateAsync(agent.id))
  } catch (cause) {
    toast.error(messageOf(cause, t("dashboards.agents.rotate_failed")))
  }
}

async function purge(agent: AgentPublic) {
  const sure = await confirm({
    title: t("dashboards.common.delete_samples_title"),
    message: t("dashboards.agents.purge_agent", { name: agent.name }),
    confirmLabel: t("dashboards.common.delete_samples"),
    danger: true,
  })
  if (!sure) return
  try {
    toast.success((await purging.mutateAsync(agent.id)).message)
  } catch (cause) {
    toast.error(messageOf(cause, t("dashboards.common.samples_not_deleted")))
  }
}

async function remove(agent: AgentPublic) {
  const sure = await confirm({
    title: t("dashboards.agents.remove_title"),
    message: t("dashboards.agents.remove_message", { name: agent.name }),
    confirmLabel: t("dashboards.agents.remove"),
    danger: true,
  })
  if (!sure) return
  try {
    await deleting.mutateAsync(agent.id)
    if (shown.value?.agent.id === agent.id) {
      shown.value = null
      composeTextShown.value = false
    }
  } catch (cause) {
    toast.error(messageOf(cause, t("dashboards.agents.remove_failed")))
  }
}

async function copy(text: string, what: string) {
  try {
    // The key, and the compose file that carries it.
    await copyText(text, { secret: true })
    toast.success(t("dashboards.agents.copied", { what }))
  } catch {
    toast.error(t("dashboards.agents.copy_failed", { what }))
  }
}
</script>

<template>
  <WindowDialog
    v-model="open"
    :title="t('dashboards.agents.title')"
    :subtitle="t('dashboards.agents.subtitle')"
    size="wide-form"
    sizing="stable"
    data-testid="agents-dialog"
  >
    <AppSection gutter>
      <div
        ref="viewTabs"
        class="agents__views"
        role="tablist"
        :aria-label="t('dashboards.agents.views')"
        data-testid="agents-views"
      >
        <AppButton
          v-for="choice in VIEWS"
          :key="choice.value"
          :variant="choice.value === view ? 'current' : 'quiet'"
          role="tab"
          :aria-selected="choice.value === view"
          size="sm"
          :label="choice.label"
          :data-testid="`agents-view-${choice.value}`"
          @click="choose(choice.value)"
        />
      </div>
    </AppSection>

    <!-- The key panel stands right under the agents it belongs to: it is what
         Register and the key button answer with. -->
    <template v-if="view === 'agents'">
      <AppSection
        divided
        gutter
      >
        <div
          class="agents__register"
          data-testid="agent-register-row"
        >
          <span>{{ t('dashboards.agents.agent_name') }}</span>
          <AppForm class="agents__register-field">
            <AppInput
              v-model="newName"
              :aria-label="t('dashboards.agents.agent_name')"
              compact
              data-testid="agent-name"
              @keydown.enter="register"
            />
          </AppForm>
          <AppButton
            :label="t('dashboards.agents.register')"
            :icon="appIcons.add"
            :loading="creating.isPending.value"
            :disable="newName.trim() === ''"
            data-testid="agent-register"
            @click="register"
          />
        </div>

        <AppTable
          :rows="rows"
          :columns="columns"
          row-key="id"
          :loading="agents.isLoading.value"
          :empty-text="t('dashboards.agents.no_agents')"
          compact
          :paged="false"
          data-testid="agents-table"
        >
          <template #body-cell-heard="cellProps">
            <q-td :props="cellProps">
              {{ lastHeardWording(cellProps.row.last_heard_at, now) }}
            </q-td>
          </template>
          <template #body-cell-actions="cellProps">
            <q-td :props="cellProps">
              <AppIconButton
                :icon="appIcons.key"
                :tooltip="t('dashboards.agents.show_key')"
                :data-testid="`agent-key-${cellProps.row.name}`"
                @click="showKey(cellProps.row)"
              />
              <AppIconButton
                :icon="appIcons.autorenew"
                :tooltip="t('dashboards.agents.rotate')"
                @click="rotate(cellProps.row)"
              />
              <AppIconButton
                :icon="appIcons.deleteSweep"
                :tooltip="t('dashboards.common.delete_reported')"
                variant="danger-quiet"
                @click="purge(cellProps.row)"
              />
              <AppIconButton
                :icon="appIcons.delete"
                :tooltip="t('dashboards.agents.remove_agent')"
                variant="danger-quiet"
                @click="remove(cellProps.row)"
              />
            </q-td>
          </template>
        </AppTable>
      </AppSection>

      <AppSection
        v-if="shown"
        divided
        gutter
        data-testid="agent-key-panel"
      >
        <div class="agents__key">
          <span>{{ t('dashboards.agents.key_of', { name: shown.agent.name }) }}</span>
          <code data-testid="agent-key">{{ shown.key }}</code>
          <AppCopyButton
            :tooltip="t('dashboards.agents.copy_key')"
            @click="copy(shown.key, t('dashboards.agents.the_key'))"
          />
        </div>
        <AppForm layout="section">
          <AppInput
            v-model="hostname"
            :label="t('dashboards.agents.reported_host')"
            :hint="t('dashboards.agents.reported_host_hint')"
            compact
          />
        </AppForm>
        <div
          ref="composeBlock"
          class="agents__compose"
        >
          <AppButton
            variant="primary"
            :icon="appIcons.download"
            :label="t('dashboards.agents.download_compose', { name: AGENT_COMPOSE_FILENAME })"
            data-testid="agent-compose-download"
            @click="downloadCompose"
          />
          <AppButton
            variant="quiet"
            :icon="composeTextShown ? appIcons.visibilityOff : appIcons.visibility"
            :label="composeTextShown ? t('dashboards.agents.hide_compose_text') : t('dashboards.agents.show_compose_text')"
            :aria-expanded="composeTextShown"
            data-testid="agent-compose-toggle"
            @click="toggleComposeText"
          />
        </div>
        <div
          v-if="composeTextShown"
          class="agents__snippet"
        >
          <pre data-testid="agent-snippet">{{ snippet }}</pre>
          <AppCopyButton
            :tooltip="t('dashboards.agents.copy_compose')"
            @click="copy(snippet, t('dashboards.agents.the_compose'))"
          />
        </div>
      </AppSection>

      <AppSection
        divided
        gutter
      >
        <span>{{ t('dashboards.agents.hosts') }}</span>
        <AppTable
          :rows="hostRows"
          :columns="hostColumns"
          row-key="key"
          :loading="hosts.isLoading.value"
          :empty-text="t('dashboards.agents.no_hosts')"
          compact
          :paged="false"
          data-testid="hosts-table"
        >
          <template #body-cell-host="cellProps">
            <q-td :props="cellProps">
              {{ cellProps.row.host }}
              <AppTooltip>{{ hostDetailWording(cellProps.row) }}</AppTooltip>
            </q-td>
          </template>
          <template #body-cell-up="cellProps">
            <q-td :props="cellProps">
              {{ upWording(cellProps.row, now) }}
            </q-td>
          </template>
          <template #body-cell-heard="cellProps">
            <q-td :props="cellProps">
              {{ lastHeardWording(cellProps.row.last_seen, now) }}
            </q-td>
          </template>
        </AppTable>
      </AppSection>
    </template>

    <AppSection
      v-else
      gutter
    >
      <AppTable
        :rows="reporting.data.value ?? []"
        :columns="connectionColumns"
        row-key="connector_id"
        :loading="reporting.isLoading.value"
        :empty-text="t('dashboards.agents.no_connections')"
        compact
        :paged="false"
        data-testid="reporting-table"
      >
        <template #body-cell-name="cellProps">
          <q-td :props="cellProps">
            <q-icon
              :name="connectorIcon(cellProps.row)"
              size="var(--dp-icon-sm)"
            />
            {{ cellProps.row.name }}
          </q-td>
        </template>
        <template #body-cell-reports="cellProps">
          <q-td :props="cellProps">
            <span class="agents__slot">
              <AppToggle
                :model-value="cellProps.row.enabled"
                :disable="!cellProps.row.may_change || updating.isPending.value"
                :aria-label="t('dashboards.agents.report_metrics', { name: cellProps.row.name })"
                :data-testid="`reporting-${cellProps.row.name}`"
                @update:model-value="(value) => report(cellProps.row, { enabled: value })"
              />
              <AppTooltip v-if="!cellProps.row.may_change">
                {{ t('dashboards.agents.owner_only') }}
              </AppTooltip>
            </span>
          </q-td>
        </template>
        <template #body-cell-interval="cellProps">
          <q-td :props="cellProps">
            <AppSelect
              :model-value="cellProps.row.interval_seconds"
              :options="INTERVALS"
              :disable="!cellProps.row.may_change"
              compact
              :aria-label="t('dashboards.agents.how_often')"
              @update:model-value="(value) => report(cellProps.row, { interval_seconds: value as ConnectorReporting['interval_seconds'] })"
            />
          </q-td>
        </template>
        <template #body-cell-heard="cellProps">
          <q-td :props="cellProps">
            {{ lastHeardWording(cellProps.row.last_heard_at, now) }}
          </q-td>
        </template>
        <template #body-cell-actions="cellProps">
          <q-td :props="cellProps">
            <AppIconButton
              :icon="appIcons.deleteSweep"
              :tooltip="t('dashboards.common.delete_reported')"
              variant="danger-quiet"
              :disable="!cellProps.row.may_change"
              :data-testid="`reporting-purge-${cellProps.row.name}`"
              @click="purgeConnector(cellProps.row)"
            />
          </q-td>
        </template>
      </AppTable>
    </AppSection>

    <template #actions>
      <AppButton
        variant="quiet"
        :label="t('dashboards.common.close')"
        @click="open = false"
      />
    </template>
  </WindowDialog>
</template>

<style scoped>
.agents__slot {
  display: inline-flex;
}

.agents__views {
  display: flex;
  gap: var(--dp-space-1);
  padding-top: var(--dp-space-2);
}

.agents__register,
.agents__key {
  display: flex;
  align-items: center;
  gap: var(--dp-space-2);
}
.agents__register {
  padding: var(--dp-space-4);
}
.agents__register-field {
  flex: 1;
  min-width: 0;
}
.agents__register-field :deep(.q-field) {
  width: 100%;
}
.agents__register > span {
  white-space: nowrap;
}

.agents__key code {
  overflow-wrap: anywhere;
}

.agents__compose {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--dp-space-2);
}

.agents__snippet {
  display: flex;
  align-items: flex-start;
  gap: var(--dp-space-2);
}

.agents__snippet pre {
  flex: 1;
  margin: 0;
  padding: var(--dp-space-2);
  overflow-x: auto;
  border: 1px solid var(--dp-border-faint);
  border-radius: var(--dp-radius-control);
}
</style>
