/**
 * Ways to start an agent, written for one key (D128): the Compose file, and
 * the static binary with its env file and systemd unit, or on an OpenWrt
 * router with the procd init script in the unit's place.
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

export const AGENT_INIT_FILENAME = "dpm-agent.init"

const RELEASE_DOWNLOAD = "https://github.com/alaramus/dataplayer-monitor-agent/releases/latest/download"

export interface AgentBinary {
  /** The name `uname -m` is translated to, for the button a person picks by. */
  arch: string
  filename: string
  url: string
}

function agentBinary(arch: string): AgentBinary {
  const filename = `dpm-agent-linux-${arch}`
  return { arch, filename, url: `${RELEASE_DOWNLOAD}/${filename}` }
}

/**
 * The Linux binaries of the agent's latest release, named for their
 * architecture, split by the machine each is offered for: amd64 and arm64
 * are servers. arm (ARMv7), mips and mipsle are the flavours a router's
 * system-on-chip comes in, and arm64 is also the aarch64 routers
 * (MediaTek Filogic and its kin) — so arm64 is offered in both places,
 * and amd64, which no router system-on-chip has, only for a server.
 */
export const AGENT_LINUX_BINARIES: readonly AgentBinary[] = ["amd64", "arm64"].map(agentBinary)
export const AGENT_ROUTER_BINARIES: readonly AgentBinary[] = ["arm64", "arm", "mips", "mipsle"].map(agentBinary)
export const AGENT_BINARIES: readonly AgentBinary[] = ["amd64", "arm64", "arm", "mips", "mipsle"].map(agentBinary)

/** The binary the install commands name until one is chosen: the server's. */
export const AGENT_DEFAULT_BINARY_FILENAME = AGENT_LINUX_BINARIES[0]?.filename ?? "dpm-agent-linux-amd64"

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

/**
 * Put the downloaded files on the router and install them there. A router
 * has no `install` command and is reached over ssh, so the files travel by
 * scp to /tmp first; 192.168.1.1 is OpenWrt's default address.
 */
export function openwrtInstallInstructions(binaryFilename: string): string {
  return [
    "# From your computer, in the folder the downloaded files are in.",
    "# Replace 192.168.1.1 with the router's address if it is not the OpenWrt default.",
    `scp ${binaryFilename} ${AGENT_ENV_FILENAME} ${AGENT_INIT_FILENAME} root@192.168.1.1:/tmp/`,
    "# On the router:",
    `cp /tmp/${binaryFilename} /usr/bin/dpm-agent`,
    "chmod 0755 /usr/bin/dpm-agent",
    `cp /tmp/${AGENT_ENV_FILENAME} /etc/dpm-agent.env`,
    "chmod 0600 /etc/dpm-agent.env",
    `cp /tmp/${AGENT_INIT_FILENAME} /etc/init.d/dpm-agent`,
    "chmod 0755 /etc/init.d/dpm-agent",
    "/etc/init.d/dpm-agent enable",
    "/etc/init.d/dpm-agent start",
    "",
  ].join("\n")
}

/**
 * The agent repository's deploy/openwrt/dpm-agent.init, as the router runs
 * it. The env file is parsed line by line, never sourced: a shell must not
 * evaluate a quoted value in it, and a typed host name is user input.
 */
export const AGENT_OPENWRT_INIT = [
  "#!/bin/sh /etc/rc.common",
  "# /etc/init.d/dpm-agent -- DataPlayer monitor agent on OpenWrt, under procd.",
  "START=99",
  "STOP=10",
  "USE_PROCD=1",
  "",
  "PROG=/usr/bin/dpm-agent",
  "ENV_FILE=/etc/dpm-agent.env",
  "",
  "start_service() {",
  '\tif [ ! -f "$ENV_FILE" ]; then',
  '\t\tlogger -t dpm-agent "$ENV_FILE is missing; the agent is not started"',
  "\t\treturn 1",
  "\tfi",
  "\tprocd_open_instance",
  '\tprocd_set_param command "$PROG"',
  "\t# The env file is parsed, never sourced: a quoted value in it is data,",
  "\t# and a shell must not evaluate it -- a typed host name is user input.",
  "\twhile IFS='=' read -r name value; do",
  '\t\tcase "$name" in',
  "\t\tDPM_SERVER | DPM_KEY | DPM_HOSTNAME | DPM_COLLECTORS | DPM_NET_EXCLUDE | DPM_LOG_LEVEL)",
  "\t\t\tvalue=${value#\\\"}",
  "\t\t\tvalue=${value%\\\"}",
  '\t\t\t[ -n "$value" ] && procd_append_param env "$name=$value"',
  "\t\t\t;;",
  "\t\tesac",
  '\tdone <"$ENV_FILE"',
  "\tprocd_set_param respawn 3600 5 5",
  "\tprocd_set_param stdout 1",
  "\tprocd_set_param stderr 1",
  "\tprocd_close_instance",
  "}",
  "",
].join("\n")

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

/** The DPMA/1 contract an external agent sends by, in the agent repository. */
export const AGENT_PROTOCOL_URL = "https://github.com/alaramus/dataplayer-monitor-agent/blob/main/PROTOCOL.md"

/**
 * What an agent of someone else's making needs to be received: where to
 * send, how its datagrams are signed and what a body holds. The key itself
 * is the one shown above the install ways; this text carries none.
 */
export function externalAgentText(request: SnippetRequest): string {
  return [
    `Send to: ${serverAddress(request)} (UDP)`,
    "kid: the first 16 hex characters of SHA-256 of the agent key above",
    "signature: base64url without padding of HMAC-SHA256 with that key over the body's bytes",
    "Datagram: DPMA/1 <kid> <signature>\\n<body>",
    'Body header: {"v":1,"agent":{"version":"1.0.0","instance":"<a random id per process>","started":<unix seconds>},' +
      '"host":{"name":"<the host reported>","boot":"<its boot id>"},"seq":<from 1, increasing>,"time":<unix seconds>}',
    'Metrics: {"kind":"metrics","samples":[["cpu","utilization","total","%",12.5]]}',
    'Host description: {"kind":"host","info":{"os":"…","kernel":"…","arch":"…","cpus":8,"cpu_model":"…","memory":0,"boot_time":0}}',
    "Samples are [metric, field, label, unit, value]; a unit is %, B, B/s, /s, s or empty.",
    "A body is refused whole when its time is over ten minutes old or over two minutes ahead, or its seq was already accepted.",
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
