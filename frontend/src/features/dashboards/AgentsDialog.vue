<script setup lang="ts">
import { appIcons } from "@/shared/ui"
import { computed, nextTick, ref, useTemplateRef, watch } from "vue"

import type { AgentHost, AgentKey, AgentPublic, ConnectorReporting } from "@/client"
import { connectorIcon } from "@/features/connectors/adapters"
import { messageOf } from "@/shared/api/errors"
import { copyText } from "@/shared/clipboard"
import type { CopyOrigin } from "@/shared/clipboard"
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

import {
  AGENT_COMPOSE_FILENAME,
  AGENT_COMPOSE_START,
  AGENT_DEFAULT_BINARY_FILENAME,
  AGENT_ENV_FILENAME,
  AGENT_INIT_FILENAME,
  AGENT_LINUX_BINARIES,
  AGENT_OPENWRT_INIT,
  AGENT_PROTOCOL_URL,
  AGENT_ROUTER_BINARIES,
  AGENT_SERVICE_FILENAME,
  AGENT_SYSTEMD_UNIT,
  agentEnv,
  composeSnippet,
  externalAgentText,
  installInstructions,
  lastHeardWording,
  openwrtInstallInstructions,
} from "./agentSnippet"
import type { SnippetRequest } from "./agentSnippet"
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
 * What reports metrics: the agents of the person looking, the hosts those
 * agents report and what each is (D130), and the connections they may see
 * whose type reports about itself, switched on by their owners (D128).
 *
 * Naming a new agent and starting any of them — the key it signs under and
 * the file to start it with — happen in the setup window below, which the
 * register and key buttons open; this window only shows what already exists.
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
const registerOpen = ref(false)
const shown = ref<AgentKey | null>(null)
const hostname = ref("")
/** How the agent is started: in Docker, as a local Linux binary, on an OpenWrt router, or by an agent of someone else's making. */
const installMethod = ref<"docker" | "binary" | "openwrt" | "external">("docker")
/** The Compose text is the fallback: the file is downloaded ready-made. */
const composeTextShown = ref(false)
/**
 * The binary way as three open steps; choosing a binary names it in the
 * commands, and a downloaded file checks its button.
 */
const chosenBinary = ref<string | null>(null)
const envDownloaded = ref(false)
const serviceDownloaded = ref(false)
const initDownloaded = ref(false)
const now = ref(Date.now())

function resetBinarySteps() {
  chosenBinary.value = null
  envDownloaded.value = false
  serviceDownloaded.value = false
  initDownloaded.value = false
}

watch(open, (isOpen) => {
  if (!isOpen) {
    shown.value = null
    composeTextShown.value = false
    resetBinarySteps()
    registerOpen.value = false
  } else view.value = "agents"
  now.value = Date.now()
})

const columns = computed<TableColumns>(() => [
  { name: "name", label: t("dashboards.agents.agent"), field: "name", align: "left" },
  { name: "heard", label: t("dashboards.agents.last_heard"), field: "last_heard_at", align: "left" },
  { name: "actions", label: "", field: "id", align: "right" },
])

const rows = computed(() => agents.data.value ?? [])

const snippetRequest = computed<SnippetRequest | null>(() => {
  if (shown.value === null) return null
  return {
    key: shown.value.key,
    port: shown.value.udp_port,
    serverHost: new URL(serverUrl("/")).hostname,
    hostname: hostname.value,
  }
})

const snippet = computed(() => (snippetRequest.value === null ? "" : composeSnippet(snippetRequest.value)))
const envText = computed(() => (snippetRequest.value === null ? "" : agentEnv(snippetRequest.value)))
const installText = computed(() => {
  const filename = chosenBinary.value ?? AGENT_DEFAULT_BINARY_FILENAME
  return installMethod.value === "openwrt" ? openwrtInstallInstructions(filename) : installInstructions(filename)
})

/** Each way downloads only the binaries its machines run. */
const binaries = computed(() =>
  installMethod.value === "openwrt" ? AGENT_ROUTER_BINARIES : AGENT_LINUX_BINARIES,
)
const externalText = computed(() => (snippetRequest.value === null ? "" : externalAgentText(snippetRequest.value)))

/** The setup window is headed by the naming, then by the agent it keys. */
const setupTitle = computed(() =>
  shown.value === null ? t("dashboards.agents.register_new") : shown.value.agent.name,
)

const composeBlock = useTemplateRef<HTMLElement>("composeBlock")

/**
 * The key and how to start the agent, brought into view: it is the answer.
 * Scrolled to by the download, so the whole panel comes up with it.
 */
async function show(answer: AgentKey) {
  shown.value = answer
  hostname.value = ""
  installMethod.value = "docker"
  composeTextShown.value = false
  resetBinarySteps()
  registerOpen.value = true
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

function downloadEnv() {
  saveBrowserDownload(new Blob([envText.value], { type: "text/plain;charset=utf-8" }), AGENT_ENV_FILENAME)
  envDownloaded.value = true
}

function downloadService() {
  saveBrowserDownload(new Blob([AGENT_SYSTEMD_UNIT], { type: "text/plain;charset=utf-8" }), AGENT_SERVICE_FILENAME)
  serviceDownloaded.value = true
}

function downloadInit() {
  saveBrowserDownload(new Blob([AGENT_OPENWRT_INIT], { type: "text/plain;charset=utf-8" }), AGENT_INIT_FILENAME)
  initDownloaded.value = true
}

/** Synchronous, for the same reason as the Compose toggle above. */
function chooseBinary(filename: string) {
  chosenBinary.value = filename
}

/** One way to start the agent at a time, each starting clean. */
function chooseMethod(next: "docker" | "binary" | "openwrt" | "external") {
  installMethod.value = next
  composeTextShown.value = false
  resetBinarySteps()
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
      resetBinarySteps()
      registerOpen.value = false
    }
  } catch (cause) {
    toast.error(messageOf(cause, t("dashboards.agents.remove_failed")))
  }
}

/**
 * The key and the Compose file that carries it are secrets (D460) and never
 * reach the copy history; the install commands carry none, so they are kept
 * like any other copy, named for the agent they install.
 */
async function copy(text: string, what: string, origin: CopyOrigin) {
  try {
    await copyText(text, origin)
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

    <!-- What exists stays here; naming a new agent and starting any of them
         happen in the setup window below, which their buttons open. -->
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
              :placeholder="t('dashboards.agents.agent_name_placeholder')"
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
        divided
        gutter
      >
        <span class="agents__hosts-title">{{ t('dashboards.agents.hosts') }}</span>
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
  <WindowDialog
    v-model="registerOpen"
    :title="setupTitle"
    size="wide-form"
    sizing="stable"
    data-testid="agent-setup-dialog"
  >
    <AppSection
      v-if="shown !== null"
      gutter
      data-testid="agent-key-panel"
    >
      <div class="agents__identity">
        <div class="agents__key-row">
          <span>{{ t('dashboards.agents.key_of', { name: shown.agent.name }) }}</span>
          <code data-testid="agent-key">{{ shown.key }}</code>
          <AppCopyButton
            :tooltip="t('dashboards.agents.copy_key')"
            @click="copy(shown.key, t('dashboards.agents.the_key'), { secret: true })"
          />
        </div>
        <AppForm class="agents__identity-host">
          <AppInput
            v-model="hostname"
            :label="t('dashboards.agents.reported_host')"
            :placeholder="t('dashboards.agents.reported_host_hint')"
            compact
          />
        </AppForm>
      </div>
    </AppSection>
    <AppSection
      v-if="shown !== null"
      divided
      gutter
      data-testid="agent-install-panel"
    >
      <div
        ref="composeBlock"
        class="agents__compose"
        role="tablist"
        :aria-label="t('dashboards.agents.install_method')"
        data-testid="agent-install-method"
      >
        <AppButton
          :variant="installMethod === 'docker' ? 'current' : 'quiet'"
          role="tab"
          :aria-selected="installMethod === 'docker'"
          size="sm"
          :label="t('dashboards.agents.docker')"
          data-testid="agent-method-docker"
          @click="chooseMethod('docker')"
        />
        <AppButton
          :variant="installMethod === 'binary' ? 'current' : 'quiet'"
          role="tab"
          :aria-selected="installMethod === 'binary'"
          size="sm"
          :label="t('dashboards.agents.binary_method')"
          data-testid="agent-method-binary"
          @click="chooseMethod('binary')"
        />
        <AppButton
          :variant="installMethod === 'openwrt' ? 'current' : 'quiet'"
          role="tab"
          :aria-selected="installMethod === 'openwrt'"
          size="sm"
          :label="t('dashboards.agents.openwrt_method')"
          data-testid="agent-method-openwrt"
          @click="chooseMethod('openwrt')"
        />
        <AppButton
          :variant="installMethod === 'external' ? 'current' : 'quiet'"
          role="tab"
          :aria-selected="installMethod === 'external'"
          size="sm"
          :label="t('dashboards.agents.external_method')"
          data-testid="agent-method-external"
          @click="chooseMethod('external')"
        />
      </div>
      <div
        v-if="installMethod === 'docker'"
        class="agents__binary"
      >
        <div class="agents__binary-block">
          <span>{{ t('dashboards.agents.step_compose_file') }}</span>
          <div class="agents__compose">
            <AppButton
              variant="primary"
              :icon="appIcons.download"
              :label="AGENT_COMPOSE_FILENAME"
              :disable="shown === null"
              data-testid="agent-compose-download"
              @click="downloadCompose"
            />
            <AppButton
              variant="quiet"
              :icon="composeTextShown ? appIcons.visibilityOff : appIcons.visibility"
              :label="composeTextShown ? t('dashboards.agents.hide_compose_text') : t('dashboards.agents.show_compose_text')"
              :aria-expanded="composeTextShown"
              :disable="shown === null"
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
              @click="copy(snippet, t('dashboards.agents.the_compose'), { secret: true })"
            />
          </div>
        </div>
        <div class="agents__binary-block">
          <span>{{ t('dashboards.agents.step_compose_start') }}</span>
          <div class="agents__snippet">
            <pre data-testid="agent-compose-start">{{ AGENT_COMPOSE_START }}</pre>
            <AppCopyButton
              data-testid="agent-compose-start-copy"
              @click="copy(AGENT_COMPOSE_START, t('dashboards.agents.start_command'), { from: 'code', detail: shown.agent.name })"
            />
          </div>
        </div>
      </div>
      <div
        v-else-if="installMethod === 'external'"
        class="agents__binary"
      >
        <div class="agents__binary-block">
          <span>{{ t('dashboards.agents.external_parameters') }}</span>
          <div class="agents__snippet">
            <pre data-testid="agent-external-text">{{ externalText }}</pre>
            <AppCopyButton
              data-testid="agent-external-copy"
              @click="copy(externalText, t('dashboards.agents.external_parameters'), { from: 'code', detail: shown.agent.name })"
            />
          </div>
          <div>
            <AppButton
              variant="quiet"
              :icon-right="appIcons.openInNew"
              :label="t('dashboards.agents.external_protocol')"
              :href="AGENT_PROTOCOL_URL"
              target="_blank"
              data-testid="agent-external-protocol"
            />
          </div>
        </div>
      </div>
      <div
        v-else
        class="agents__binary"
      >
        <div class="agents__binary-block">
          <span>{{
            installMethod === 'openwrt' ? t('dashboards.agents.step_router_binary') : t('dashboards.agents.step_binary')
          }}</span>
          <div class="agents__compose">
            <AppButton
              v-for="binary in binaries"
              :key="binary.arch"
              variant="primary"
              :icon="chosenBinary === binary.filename ? appIcons.check : appIcons.download"
              :label="binary.filename"
              :href="binary.url"
              :data-testid="`agent-binary-${binary.arch}`"
              @click="chooseBinary(binary.filename)"
            />
          </div>
        </div>
        <div class="agents__binary-block">
          <span>{{
            installMethod === 'openwrt' ? t('dashboards.agents.step_router_files') : t('dashboards.agents.step_files')
          }}</span>
          <div class="agents__compose">
            <AppButton
              variant="primary"
              :icon="envDownloaded ? appIcons.check : appIcons.download"
              :label="AGENT_ENV_FILENAME"
              :disable="shown === null"
              data-testid="agent-env-download"
              @click="downloadEnv"
            />
            <AppButton
              v-if="installMethod === 'binary'"
              variant="primary"
              :icon="serviceDownloaded ? appIcons.check : appIcons.download"
              :label="AGENT_SERVICE_FILENAME"
              :disable="shown === null"
              data-testid="agent-service-download"
              @click="downloadService"
            />
            <AppButton
              v-else
              variant="primary"
              :icon="initDownloaded ? appIcons.check : appIcons.download"
              :label="AGENT_INIT_FILENAME"
              :disable="shown === null"
              data-testid="agent-init-download"
              @click="downloadInit"
            />
          </div>
        </div>
        <div class="agents__binary-block">
          <span>{{
            installMethod === 'openwrt'
              ? t('dashboards.agents.step_router_install')
              : t('dashboards.agents.step_install')
          }}</span>
          <div class="agents__snippet">
            <pre data-testid="agent-install-instructions">{{ installText }}</pre>
            <AppCopyButton
              data-testid="agent-install-copy"
              @click="copy(installText, t('dashboards.agents.install_commands'), { from: 'code', detail: shown.agent.name })"
            />
          </div>
        </div>
      </div>
    </AppSection>
    <template #actions>
      <AppButton
        variant="quiet"
        :label="t('dashboards.common.close')"
        data-testid="agent-setup-close"
        @click="registerOpen = false"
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

/* A bare heading as a section's first child sits against its rule; the
   register row's label only looks further down because it centres on the
   tall input row. */
.agents__hosts-title {
  display: block;
  padding-top: var(--dp-space-2);
}

.agents__register {
  display: flex;
  align-items: center;
  gap: var(--dp-space-2);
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

/**
 * The key row and the reported-host field share one grid, so their boxes start
 * and end on the same lines: the first column is the form's label column
 * (less the gap, compensated), the host field spans label and box, and the
 * copy button owns the third column the host field leaves empty.
 */
.agents__identity {
  display: grid;
  grid-template-columns: calc(var(--dp-form-label-width) - var(--dp-space-2)) minmax(0, 1fr) auto;
  column-gap: var(--dp-space-2);
  row-gap: var(--dp-space-2);
  align-items: center;
}

.agents__key-row {
  display: contents;
}

.agents__identity-host {
  grid-column: 1 / 3;
}

.agents__key-row code {
  min-width: 0;
  padding: var(--dp-space-2);
  overflow-wrap: anywhere;
  font-family: var(--dp-font-mono);
  font-size: var(--dp-font-size-mono);
  border: 1px solid var(--dp-border-faint);
  border-radius: var(--dp-radius-control);
}

.agents__compose {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--dp-space-2);
}

.agents__binary,
.agents__binary-block {
  display: flex;
  flex-direction: column;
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
