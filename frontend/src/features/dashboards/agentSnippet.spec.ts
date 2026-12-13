import { describe, expect, it } from "vitest"

import {
  AGENT_BINARIES,
  AGENT_COMPOSE_FILENAME,
  AGENT_COMPOSE_START,
  AGENT_DEFAULT_BINARY_FILENAME,
  AGENT_ENV_FILENAME,
  AGENT_INIT_FILENAME,
  AGENT_LINUX_BINARIES,
  AGENT_OPENWRT_INIT,
  AGENT_ROUTER_BINARIES,
  AGENT_SERVICE_FILENAME,
  AGENT_SYSTEMD_UNIT,
  agentEnv,
  composeSnippet,
  installInstructions,
  lastHeardWording,
  openwrtInstallInstructions,
} from "./agentSnippet"

describe("the Compose file of an agent", () => {
  const request = { key: "k3y-_x", port: 9999, serverHost: "dataplayer.example", hostname: "" }

  it("is downloaded as the file docker compose finds on its own", () => {
    expect(AGENT_COMPOSE_FILENAME).toBe("compose.yml")
  })

  it("is started by the command the window gives for the folder it was saved to", () => {
    expect(AGENT_COMPOSE_START).toContain("docker compose up -d")
    expect(AGENT_COMPOSE_START).toContain(AGENT_COMPOSE_FILENAME)
  })

  it("runs the agent against the host it reports, signing with the key", () => {
    const snippet = composeSnippet(request)

    expect(snippet).toContain("image: alaramus/dataplayer-monitor-agent:latest")
    expect(snippet).toContain('DPM_SERVER: "dataplayer.example:9999"')
    expect(snippet).toContain('DPM_KEY: "k3y-_x"')
    expect(snippet).toContain("pid: host")
    expect(snippet).toContain("network_mode: host")
    expect(snippet).toContain("- /:/host:ro\n")
    expect(snippet).not.toContain("DPM_HOSTNAME")
  })

  it("names the host only when a name is typed, and finds a local server on the host itself", () => {
    const snippet = composeSnippet({ ...request, serverHost: "localhost", hostname: " web-01 " })

    expect(snippet).toContain('DPM_SERVER: "127.0.0.1:9999"')
    expect(snippet).toContain('DPM_HOSTNAME: "web-01"')
  })
})

describe("the local binary and its env file", () => {
  const request = { key: "k3y-_x", port: 9999, serverHost: "dataplayer.example", hostname: "" }

  it("is downloaded from the agent's latest release, named for its architecture", () => {
    expect(AGENT_BINARIES.map((binary) => binary.filename)).toEqual([
      "dpm-agent-linux-amd64",
      "dpm-agent-linux-arm64",
      "dpm-agent-linux-arm",
      "dpm-agent-linux-mips",
      "dpm-agent-linux-mipsle",
    ])
    for (const binary of AGENT_BINARIES) {
      expect(binary.url).toContain(`/releases/latest/download/${binary.filename}`)
    }
    expect(AGENT_DEFAULT_BINARY_FILENAME).toBe("dpm-agent-linux-amd64")
    expect(AGENT_ENV_FILENAME).toBe("dpm-agent.env")
  })

  it("is offered per machine kind: servers amd64 and arm64, routers the chips they run on", () => {
    expect(AGENT_LINUX_BINARIES.map((binary) => binary.arch)).toEqual(["amd64", "arm64"])
    expect(AGENT_ROUTER_BINARIES.map((binary) => binary.arch)).toEqual(["arm64", "arm", "mips", "mipsle"])
  })

  it("carries the same server and key as the Compose file, quoting a typed host name", () => {
    expect(agentEnv(request)).toBe('DPM_SERVER="dataplayer.example:9999"\nDPM_KEY="k3y-_x"\n')
    expect(agentEnv({ ...request, serverHost: "localhost", hostname: " web-01 " })).toContain(
      'DPM_HOSTNAME="web-01"'
    )
    expect(agentEnv({ ...request, serverHost: "localhost" })).toContain('DPM_SERVER="127.0.0.1:9999"')
  })

  it("installs the chosen binary and env where the service expects them, and enables it", () => {
    const instructions = installInstructions(AGENT_DEFAULT_BINARY_FILENAME)
    expect(instructions).toContain("install -m 0755 dpm-agent-linux-amd64 /usr/local/bin/dpm-agent")
    expect(instructions).toContain("install -m 0600 dpm-agent.env /etc/dpm-agent.env")
    expect(instructions).toContain("systemctl enable --now dpm-agent")
    expect(installInstructions("dpm-agent-linux-arm64")).toContain(
      "install -m 0755 dpm-agent-linux-arm64 /usr/local/bin/dpm-agent"
    )
    expect(AGENT_SERVICE_FILENAME).toBe("dpm-agent.service")
    expect(AGENT_SYSTEMD_UNIT).toContain("ExecStart=/usr/local/bin/dpm-agent")
    expect(AGENT_SYSTEMD_UNIT).toContain("EnvironmentFile=/etc/dpm-agent.env")
  })
})

describe("the agent on an OpenWrt router", () => {
  it("copies the three files to the router and installs them under procd", () => {
    const instructions = openwrtInstallInstructions("dpm-agent-linux-mipsle")

    expect(AGENT_INIT_FILENAME).toBe("dpm-agent.init")
    expect(instructions).toContain(
      "scp dpm-agent-linux-mipsle dpm-agent.env dpm-agent.init root@192.168.1.1:/tmp/"
    )
    expect(instructions).toContain("cp /tmp/dpm-agent-linux-mipsle /usr/bin/dpm-agent")
    expect(instructions).toContain("chmod 0755 /usr/bin/dpm-agent")
    expect(instructions).toContain("cp /tmp/dpm-agent.env /etc/dpm-agent.env")
    expect(instructions).toContain("chmod 0600 /etc/dpm-agent.env")
    expect(instructions).toContain("cp /tmp/dpm-agent.init /etc/init.d/dpm-agent")
    expect(instructions).toContain("chmod 0755 /etc/init.d/dpm-agent")
    expect(instructions).toContain("/etc/init.d/dpm-agent enable")
    expect(instructions).toContain("/etc/init.d/dpm-agent start")
  })

  it("parses the env file instead of sourcing it, so a value is never evaluated", () => {
    expect(AGENT_OPENWRT_INIT).toContain("USE_PROCD=1")
    expect(AGENT_OPENWRT_INIT).toContain("ENV_FILE=/etc/dpm-agent.env")
    expect(AGENT_OPENWRT_INIT).toContain('procd_set_param command "$PROG"')
    expect(AGENT_OPENWRT_INIT).toContain("procd_append_param env")
    expect(AGENT_OPENWRT_INIT).toContain("procd_set_param respawn")
    expect(AGENT_OPENWRT_INIT).not.toContain('. "$ENV_FILE"')
    expect(AGENT_OPENWRT_INIT).not.toContain(". /etc/dpm-agent.env")
  })
})

describe("when an agent was last heard from", () => {
  const now = Date.parse("2026-09-13T07:30:00Z")

  it("says never, seconds, minutes, hours and days", () => {
    expect(lastHeardWording(null, now)).toBe("Never")
    expect(lastHeardWording("2026-09-13T07:29:30Z", now)).toBe("30 s ago")
    expect(lastHeardWording("2026-09-13T07:10:00Z", now)).toBe("20 min ago")
    expect(lastHeardWording("2026-09-13T04:00:00Z", now)).toBe("3 h ago")
    expect(lastHeardWording("2026-09-10T07:30:00Z", now)).toBe("3 d ago")
  })
})
