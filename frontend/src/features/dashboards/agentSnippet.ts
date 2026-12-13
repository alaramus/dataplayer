/**
 * Ways to start an agent, written for one key (D128): the Compose file, and
 * the static binary with its env file and systemd unit.
 *
 * In a container the agent reads the host through read-only mounts and the
 * host's process and network namespaces, so what it reports is the machine
 * and not its own container. `/:/host` is plain `ro`: Docker Desktop refuses
 * `rslave`.
 */

import { t } from "@/shared/i18n"

export const AGENT_IMAGE = "alaramus/dataplayer-monitor-agent:latest"

/** Named so `docker compose up -d` in its folder finds it without `-f`. */
export const AGENT_COMPOSE_FILENAME = "compose.yml"

/** The env file a locally installed binary reads its key and server from. */
export const AGENT_ENV_FILENAME = "dpm-agent.env"

/** The systemd unit the local binary is installed under. */
export const AGENT_SERVICE_FILENAME = "dpm-agent.service"

export const AGENT_BINARY_AMD64_FILENAME = "dpm-agent-linux-amd64"
export const AGENT_BINARY_ARM64_FILENAME = "dpm-agent-linux-arm64"

const RELEASE_DOWNLOAD = "https://github.com/alaramus/dataplayer-monitor-agent/releases/latest/download"

export const AGENT_BINARY_AMD64_URL = `${RELEASE_DOWNLOAD}/${AGENT_BINARY_AMD64_FILENAME}`
export const AGENT_BINARY_ARM64_URL = `${RELEASE_DOWNLOAD}/${AGENT_BINARY_ARM64_FILENAME}`

/** Run where compose.yml was downloaded to: the name is why no `-f` is needed. */
export const AGENT_COMPOSE_START = [
  `# In the folder the downloaded ${AGENT_COMPOSE_FILENAME} is in.`,
  "docker compose up -d",
  "",
].join("\n")

/** Put the downloaded files where the service expects them, and start it. */
export function installInstructions(binaryFilename: string): string {
  return [
    "# In the folder the downloaded files are in.",
    `sudo install -m 0755 ${binaryFilename} /usr/local/bin/dpm-agent`,
    `sudo install -m 0600 ${AGENT_ENV_FILENAME} /etc/dpm-agent.env`,
    `sudo install -m 0644 ${AGENT_SERVICE_FILENAME} /etc/systemd/system/${AGENT_SERVICE_FILENAME}`,
    "sudo systemctl daemon-reload",
    "sudo systemctl enable --now dpm-agent",
    "",
  ].join("\n")
}

/** The agent repository's deploy/dpm-agent.service, as the binary runs it. */
export const AGENT_SYSTEMD_UNIT = [
  "# /etc/systemd/system/dpm-agent.service",
  "[Unit]",
  "Description=DataPlayer monitor agent",
  "After=network-online.target",
  "Wants=network-online.target",
  "",
  "[Service]",
  "EnvironmentFile=/etc/dpm-agent.env",
  "ExecStart=/usr/local/bin/dpm-agent",
  "Restart=always",
  "RestartSec=5",
  "DynamicUser=yes",
  "# Reading /proc of other users' processes needs this one capability, not root.",
  "AmbientCapabilities=CAP_SYS_PTRACE CAP_DAC_READ_SEARCH",
  "SupplementaryGroups=docker",
  "ProtectSystem=strict",
  "ProtectHome=read-only",
  "NoNewPrivileges=yes",
  "",
  "[Install]",
  "WantedBy=multi-user.target",
  "",
].join("\n")

const LOCAL_HOSTS = new Set(["localhost", "127.0.0.1", "::1", "[::1]"])

export interface SnippetRequest {
  key: string
  port: number
  /** The machine this server runs on, as the browser reaches it. */
  serverHost: string
  /** What the agent's host is called in every chart; empty for its own name. */
  hostname: string
}

function quoted(text: string): string {
  return JSON.stringify(text)
}

function serverAddress(request: SnippetRequest): string {
  // With the host's network, the machine this server runs on is itself.
  return `${LOCAL_HOSTS.has(request.serverHost) ? "127.0.0.1" : request.serverHost}:${String(request.port)}`
}

export function composeSnippet(request: SnippetRequest): string {
  const hostname = request.hostname.trim()
  const server = serverAddress(request)
  return [
    "services:",
    "  dpm-agent:",
    `    image: ${AGENT_IMAGE}`,
    "    restart: unless-stopped",
    "    pid: host",
    "    network_mode: host",
    "    environment:",
    `      DPM_SERVER: ${quoted(server)}`,
    `      DPM_KEY: ${quoted(request.key)}`,
    ...(hostname === "" ? [] : [`      DPM_HOSTNAME: ${quoted(hostname)}`]),
    "      DPM_PROC: /host/proc",
    "      DPM_SYS: /host/sys",
    "      DPM_ROOTFS: /host",
    "    volumes:",
    "      - /:/host:ro",
    "      - /var/run/docker.sock:/var/run/docker.sock:ro",
    "",
  ].join("\n")
}

/** The env file the local binary reads under systemd, for the same key and server. */
export function agentEnv(request: SnippetRequest): string {
  const hostname = request.hostname.trim()
  return [
    `DPM_SERVER=${quoted(serverAddress(request))}`,
    `DPM_KEY=${quoted(request.key)}`,
    ...(hostname === "" ? [] : [`DPM_HOSTNAME=${quoted(hostname)}`]),
    "",
  ].join("\n")
}

/** When an agent was last heard from, as a person reads it. */
export function lastHeardWording(lastHeardAt: string | null | undefined, nowMs: number): string {
  if (lastHeardAt === null || lastHeardAt === undefined) return t("dashboards.heard.never")
  const seconds = Math.max(0, Math.round((nowMs - Date.parse(lastHeardAt)) / 1000))
  if (seconds < 60) return t("dashboards.heard.seconds", { n: seconds })
  if (seconds < 3600) return t("dashboards.heard.minutes", { n: Math.floor(seconds / 60) })
  if (seconds < 86400) return t("dashboards.heard.hours", { n: Math.floor(seconds / 3600) })
  return t("dashboards.heard.days", { n: Math.floor(seconds / 86400) })
}
