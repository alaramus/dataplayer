/**
 * What the list of connections shows, beyond the connections themselves.
 *
 * The list's own view settings: which connections are on it, and whether
 * they stand under their type's heading. An inactive connection — switched
 * off, failed at its last check, or not checked yet — is still a connection:
 * dimmed or dotted in the list, editable from its window. Hiding it is the
 * reader's choice here, not a fact about the connection.
 *
 * Grouped by the type (`adapter_type`), not by the card it was made from
 * (`face`, D264): every PostgreSQL card — plain, TimescaleDB, RDS — is one
 * type, and splitting them by card would scatter the list the grouping is
 * meant to tidy.
 */
export interface ConnectorListSettings {
  onlyActive: boolean
  groupByType: boolean
  showDataNetwork: boolean
}

export interface ConnectorTypeGroup<T> {
  adapterType: string
  title: string
  connectors: T[]
}

/**
 * The connections the settings leave on the list, in the order they arrived.
 * Whether one is active is the caller's to say — it reads the state the dot
 * is drawn from — so this stays a plain filter over that answer.
 */
export function shownConnectors<T>(
  rows: readonly T[],
  settings: Pick<ConnectorListSettings, "onlyActive" | "groupByType">,
  isActive: (connector: T) => boolean
): T[] {
  return settings.onlyActive ? rows.filter(isActive) : [...rows]
}

/**
 * Connections under their type's heading, groups in the order their first
 * connection arrived. A type nobody can title — not loaded yet, or gone —
 * stands under its own name rather than under nothing.
 */
export function groupConnectorsByType<T extends { adapter_type: string }>(
  rows: readonly T[],
  titleOf?: (adapterType: string) => string | undefined
): ConnectorTypeGroup<T>[] {
  const groups: ConnectorTypeGroup<T>[] = []
  for (const connector of rows) {
    const group = groups.find((one) => one.adapterType === connector.adapter_type)
    if (group === undefined) {
      groups.push({
        adapterType: connector.adapter_type,
        title: titleOf?.(connector.adapter_type) ?? connector.adapter_type,
        connectors: [connector],
      })
    } else {
      group.connectors.push(connector)
    }
  }
  return groups
}
