import { describe, expect, it } from "vitest"

import { adapterIcon, categoryIcon, connectorIcon, UNKNOWN_CATEGORY_ICON, UNKNOWN_ADAPTER_ICON } from "./adapters"

describe("the icon of a source type", () => {
  it("tells the types apart", () => {
    const drawn = ["postgres", "mongodb", "redis", "zookeeper", "kafka", "rabbitmq", "binance", "bybit", "okx", "coinbase", "file", "ssh"].map(adapterIcon)
    expect(new Set(drawn).size).toBe(drawn.length)
  })

  it("names a file under the icons served with the app", () => {
    expect(adapterIcon("postgres")).toBe("img:/icons/services/postgresql.svg")
  })

  it("draws MariaDB as itself, though it is a card of the mysql type (D264)", () => {
    expect(adapterIcon("mariadb")).toBe("img:/icons/services/mariadb.svg")
    expect(adapterIcon("mariadb")).not.toBe(adapterIcon("mysql"))
  })

  it("draws ScyllaDB as itself, though it is a card of the cassandra type (D340)", () => {
    expect(adapterIcon("scylladb")).toBe("img:/icons/services/scylladb.svg")
    expect(adapterIcon("cassandra")).toBe("img:/icons/services/cassandra.svg")
  })

  it("draws each product card of stage one as itself, a hosted one as its cloud (D377)", () => {
    const own = ["timescaledb", "citus", "paradedb", "alloydb", "supabase", "neon", "percona", "valkey", "keydb", "redpanda"]
    for (const key of own) expect(adapterIcon(key)).not.toBe(UNKNOWN_ADAPTER_ICON)
    expect(new Set(own.map(adapterIcon)).size).toBe(own.length)
    expect(adapterIcon("aws-rds-postgres")).toBe(adapterIcon("aws-rds-mysql"))
    expect(adapterIcon("azure-postgres")).toBe(adapterIcon("azure-mysql"))
    expect(adapterIcon("cloudsql-postgres")).toBe(adapterIcon("cloudsql-mysql"))
  })

  it("draws each AWS service as its own icon, not the one AWS logo (D510)", () => {
    const services = ["aws-rds-postgres", "aws-aurora-postgres", "aws-documentdb", "aws-keyspaces", "s3", "cloudwatch-logs", "eks", "dynamodb"]
    expect(new Set(services.map(adapterIcon)).size).toBe(services.length)
    expect(adapterIcon("aws-aurora-mysql")).toBe(adapterIcon("aws-aurora-postgres"))
    expect(adapterIcon("cloudwatch-metrics")).toBe(adapterIcon("cloudwatch-logs"))
    for (const key of services) expect(adapterIcon(key)).not.toBe("img:/icons/services/aws.svg")
  })

  it("draws Dragonfly and TiDB as themselves (D378)", () => {
    expect(adapterIcon("dragonfly")).toBe("img:/icons/services/dragonfly.svg")
    expect(adapterIcon("tidb")).toBe("img:/icons/services/tidb.svg")
  })

  it("draws the S3 cards as their providers, Amazon S3 as its own service (D382, D510)", () => {
    const own = [
      "minio",
      "rustfs",
      "cloudflare-r2",
      "backblaze-b2",
      "wasabi",
      "digitalocean-spaces",
      "yandex-object-storage",
      "vk-cloud",
      "selectel",
      "hetzner",
    ]
    for (const key of own) expect(adapterIcon(key)).not.toBe(UNKNOWN_ADAPTER_ICON)
    expect(new Set(own.map(adapterIcon)).size).toBe(own.length)
    expect(adapterIcon("s3")).toBe("img:/icons/services/aws-s3.svg")
  })

  it("draws FTP apart from the other sources of files (D386)", () => {
    const files = ["file", "ssh", "s3", "ftp"].map(adapterIcon)

    expect(adapterIcon("ftp")).not.toBe(UNKNOWN_ADAPTER_ICON)
    expect(new Set(files).size).toBe(files.length)
  })

  it("falls back for a type the backend gained since this build", () => {
    expect(adapterIcon("zeromq")).toBe(UNKNOWN_ADAPTER_ICON)
  })
})

describe("the glyph of a category", () => {
  it("gives each group its own", () => {
    const drawn = ["sql", "document", "keyvalue", "stream", "market", "files"].map(categoryIcon)
    expect(new Set(drawn).size).toBe(drawn.length)
  })

  it("falls back for a group the backend gained since this build", () => {
    expect(categoryIcon("timeseries")).toBe(UNKNOWN_CATEGORY_ICON)
  })
})

describe("connectorIcon", () => {
  it("draws a connection as the card it was made from, and its type when it names none (D264)", () => {
    expect(connectorIcon({ adapter_type: "cassandra", face: "scylladb" })).toBe("img:/icons/services/scylladb.svg")
    expect(connectorIcon({ adapter_type: "mysql", face: "mariadb" })).toBe("img:/icons/services/mariadb.svg")
    expect(connectorIcon({ adapter_type: "mysql", face: null })).toBe("img:/icons/services/mysql.svg")
    expect(connectorIcon({ adapter_type: "postgres" })).toBe("img:/icons/services/postgresql.svg")
  })
})
