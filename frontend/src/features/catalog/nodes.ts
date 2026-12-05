import type { FeedNode, connectorsReadCatalogResponses } from "@/client"
import type { DetectedFramework, FetchColumn, NodeRepresentation } from "@/client"
import { t } from "@/shared/i18n"
import { formatFixed } from "@/shared/i18n/format"

/** One catalog node as the API returns it: a union discriminated by `kind`. */
export type CatalogNode = connectorsReadCatalogResponses[200][number]

/**
 * A node somebody chose somewhere else, with the connection it lives in.
 *
 * The connection travels with it because whatever was picked has to be opened,
 * read or stored against a source that is not the one the screen is standing
 * in — bringing rows in (D43), drawing a reference (D106).
 */
export interface PickedNode {
  connectorId: string
  connectorName: string
  adapterType: string
  node: CatalogNode
  /** What the source calls its columns, read as one page of it. */
  columns: FetchColumn[]
}

/**
 * What the catalog does with a node, decided by its kind.
 *
 * This table is the whole reason the screen never asks what type of source it
 * is looking at. A schema is a grouping rather than a place — it belongs in
 * the filter above the list, not in the list — while a directory is a place
 * one walks into, and a table is something to open. Adding a source type that
 * brings databases or namespaces means adding a line here, not a branch.
 */
export type NodeRole = "group" | "container" | "leaf"

/**
 * Whether a node of this kind is a place in a tree of files: a folder, or a
 * store's bucket (D381), whose id is its path as a folder's is.
 */
export function isFolderKind(kind: string | undefined): boolean {
  return kind === "directory" || kind === "bucket"
}

const ROLES: Record<CatalogNode["kind"], NodeRole> = {
  schema: "group",
  // A key-value database is a grouping for the same reason a schema is: the
  // one named by the connection says where to start, and the others are
  // beside it in the same control rather than one folder down (D91).
  database: "group",
  directory: "container",
  // A store's top folder, walked into as a folder is (D381).
  bucket: "container",
  table: "leaf",
  view: "leaf",
  file: "leaf",
  dataset: "leaf",
  entry: "leaf",
  // A report is opened; the section holding them has children, so the rule
  // below turns that one into a place to walk into (D55).
  report: "leaf",
  // A key is opened and read as whatever it holds. The namespace above it is
  // a directory, because that is what a namespace is.
  key: "leaf",
  // Opened for its data and walked into for its children, as a workbook is
  // (D298); the rule below makes one with nothing to open a place instead.
  znode: "leaf",
  // Opened for its messages and its positions; the levels above them are
  // directories (D305).
  topic: "leaf",
  consumer_group: "leaf",
  // Opened for their bindings or a stream's messages; the levels above them
  // are directories (D326).
  amqp_queue: "leaf",
  amqp_stream: "leaf",
  exchange: "leaf",
  // A symbol is walked into for its feeds until it has a view of its own;
  // the rule below makes a leaf with nothing to open a place (D317).
  symbol: "leaf",
  feed: "leaf",
  // These nodes open as their preferred representation; any source-owned
  // pages are offered by that representation rather than by a catalog level.
  container: "leaf",
  image: "leaf",
  volume: "leaf",
  network: "leaf",
  // Any object of a cluster, of whatever kind it serves (D465).
  k8s_object: "leaf",
  // Read as the statement that makes them; the folder above is a directory (D486).
  routine: "leaf",
  ml_model: "leaf",
  // A copy a database keeps in its own instance, opened as its view (D540).
  backup: "leaf",
  // When the source backs a database up by itself, opened as its view (D542).
  backup_schedule: "leaf",
}

export interface ListNode {
  id: string
  label: string
  caption?: string
  icon: string
  role: NodeRole
  kind: CatalogNode["kind"]
  /**
   * Whether opening this node has any view. Decided from the representations
   * rather than the source type: a directory has none, while a file may have
   * a native content viewer, a table projection, both, or neither yet.
   */
  readable: boolean
  /** Every representation, preferred one first, exactly as the source sent it. */
  representations: NodeRepresentation[]
  describable: boolean
  /** Whether the source will say what this node is: its facts and its format (D75). */
  summarizable: boolean
  /**
   * Where this row was found, in the source's own words.
   *
   * Only a search result has one: a level says where everything on it is by
   * being that level (D76).
   */
  location?: string
  /**
   * Why the caption says nothing was counted, where it says so.
   *
   * "N/A" is one word for two different facts, and the column has room for
   * neither of them: a table nobody has analysed has a count the server would
   * give if it were asked to look, and a view has no stored rows to count at
   * all. The word is the same on both rows; this says which one it is.
   */
  captionHint?: string
  rowEstimate?: number | null
  /**
   * Whether the source considers this part of its own machinery. Only used to
   * decide what is selected before the user has chosen anything: `pg_catalog`
   * is a real schema, and hiding it would be deciding for the user.
   */
  system: boolean
  /**
   * Whether the source says this is the grouping to open on.
   *
   * Only a grouping has one, and only where the source knows: a Redis
   * connection names the database it was written with, and opening on
   * whichever happens to be listed first would ignore what the user chose.
   */
  preferred: boolean
  /** Framework hints supplied by a schema, independent of its filtered rows. */
  frameworks?: DetectedFramework[]
  /**
   * What the source calls a schema, where it calls it a database (D229), a
   * keyspace (D341) or a dataset (D481).
   */
  term?: "database" | "keyspace" | "dataset"
  /** Which grouping this node came from, when several were listed at once. */
  group?: string
  /**
   * Whether this node holds nodes of its own as well as opening.
   *
   * A workbook does both: it opens as its first sheet, and the rest of them
   * are inside it. What opens it needs to know, so the tab it makes can offer
   * the others (D51).
   */
  holdsNodes: boolean
  /**
   * The actions this node admits, where its kind alone does not say: every
   * object of a Kubernetes cluster is one node kind (D467). Absent, the
   * vocabulary's `applies_to` decides.
   */
  actions?: string[]
  /**
   * Whether a container's process is up, drawn as a dot in place of its icon
   * (D407). The rest of what it is doing is its view's to say.
   */
  up?: boolean
}

/**
 * The icon of each kind, by a ligature supported by Symbols Outlined.
 *
 * Exported so a test can check every name against the set that actually ships:
 * an unsupported name is not a missing picture but a broken row, because
 * `q-icon` draws the literal word and it overflows its box.
 */
export const ICONS: Record<CatalogNode["kind"], string> = {
  schema: "folder",
  table: "table_chart",
  view: "visibility",
  directory: "folder_open",
  bucket: "inventory_2",
  file: "draft",
  dataset: "grid_on",
  entry: "draft",
  // Names from the installed font. An unsupported name renders as a word, which
  // overflows its 18px box and covers the row's tick box — the icon is drawn
  // over the control beside it, and the row cannot be ticked.
  report: "analytics",
  database: "storage",
  key: "vpn_key",
  znode: "data_object",
  topic: "view_stream",
  consumer_group: "groups",
  amqp_queue: "inbox",
  amqp_stream: "view_stream",
  exchange: "alt_route",
  symbol: "currency_exchange",
  feed: "table_rows",
  container: "deployed_code",
  image: "layers",
  volume: "hard_drive",
  network: "lan",
  k8s_object: "widgets",
  routine: "function",
  ml_model: "model_training",
  backup: "settings_backup_restore",
  backup_schedule: "event_repeat",
}

/** A market's feeds drawn by what they hold (D317). */
export const FEED_ICONS: Record<FeedNode["feed"], string> = {
  tickers: "monitoring",
  symbols: "table_rows",
  candles: "candlestick_chart",
  trades: "receipt_long",
  order_book: "format_list_bulleted",
  balances: "account_balance_wallet",
  positions: "stacked_line_chart",
  open_orders: "pending_actions",
  orders: "history",
  my_trades: "swap_horiz",
  deposits: "call_received",
  withdrawals: "call_made",
  market: "show_chart",
}

/** A znode with no data of its own, and one this connection may not read. */
export const ZNODE_BRANCH_ICON = "account_tree"
export const ZNODE_LOCKED_ICON = "lock"

/** The section of reports, which is a report with children rather than a folder. */
export const REPORT_SECTION_ICON = "dns"

/**
 * A relation Timescale made, drawn as the extension that made it.
 *
 * A hypertable and a continuous aggregate both: a table with chunks, policies
 * and a compression state behind it is not the table glyph it was drawn as,
 * and neither is a view whose rows Timescale keeps and refreshes. What kind of
 * relation each one is, the list still says the way it says it for every other
 * row — a hypertable is a table and an aggregate is a view.
 *
 * A file rather than a glyph, for the same reason a source type's logo is one:
 * no icon font has a product's mark.
 */
export const TIMESCALE_ICON = "img:/icons/services/timescale.svg"

/**
 * A view whose rows are stored, drawn as the table it keeps rather than as the
 * window it is.
 *
 * The kind of a node is what its icon says, and every other kind says it that
 * way and only that way. A word beside the eye was the one row in a catalog
 * that named itself twice.
 */
export const MATERIALIZED_VIEW_ICON = "backup_table"

/**
 * What a source's groupings are called, above the control that picks them.
 *
 * A table rather than a question about the type of the source: "Schemas" over
 * a list of Redis databases would give one word two meanings, and the kind of
 * the node already says which word it is.
 */
const GROUP_TITLES: Partial<Record<CatalogNode["kind"], "schemas" | "databases">> = {
  schema: "schemas",
  database: "databases",
}

/** The word for the groupings on a level, or none when it offers no kind. */
export function groupTitle(groups: ListNode[]): string {
  const kind = groups[0]?.kind
  const term = groups[0]?.term
  const title =
    term === "database"
      ? "databases"
      : term === "keyspace"
        ? "keyspaces"
        : term === "dataset"
          ? "datasets"
          : kind === undefined
            ? undefined
            : GROUP_TITLES[kind]
  return t(`catalog.nodes.${title ?? "groups"}`)
}

/**
 * Whether a source calls its schemas databases, as MySQL does (D229): the
 * windows that pick one say "database" rather than a word the person never
 * sees anywhere else for it.
 */
export function callsDatabases(nodes: readonly { kind?: string; term?: string }[]): boolean {
  return nodes.some((node) => node.kind === "schema" && node.term === "database")
}

/**
 * How each representation is drawn, wherever it is drawn.
 *
 * One table rather than one per screen. The catalog draws a node by what
 * opening it shows, and the tab that opening it produced has to agree — a
 * `.csv` drawn as a grid in the list and as a folder in its own tab is the
 * same node saying two different things about itself.
 */
export const REPRESENTATION_ICONS: Record<NodeRepresentation["kind"], string> = {
  table: "grid_on",
  text: "description",
  json: "data_object",
  jsonl: "format_list_numbered",
  image: "image",
  markdown: "article",
  audio: "graphic_eq",
  video: "movie",
  pdf: "picture_as_pdf",
  sql: "code",
  database: "storage",
  tree: "account_tree",
  documents: "data_object",
  market: "show_chart",
  view: "info",
  cards: "view_agenda",
  row_cards: "view_agenda",
}

/**
 * What stands in the counted column of a relation nothing was counted for.
 *
 * Said rather than left blank. A column filled on some rows and empty on
 * others reads as a column somebody forgot to fill, and the reader cannot tell
 * "no rows" from "no answer" — which is the one thing an estimate must never
 * be confused with.
 */
function notCounted(): string {
  return t("catalog.nodes.not_counted")
}

const UNITS = ["b", "kb", "mb", "gb", "tb"] as const

/** File size in the shortest form that still says which unit it is. */
export function formatSize(bytes: number): string {
  let size = bytes
  let unit = 0
  while (size >= 1024 && unit < UNITS.length - 1) {
    size /= 1024
    unit += 1
  }
  const rounded = unit === 0 ? String(size) : formatFixed(size, 1)
  return t(`catalog.size.${UNITS[unit] ?? "tb"}`, { n: rounded })
}

/**
 * What the catalog does with one node. The kind decides, with one exception it
 * cannot express: a file that says it has children is walked into, because an
 * archive holds files (D53) — unless it also says how it opens, and then that
 * wins, or a workbook would be a spreadsheet behind a filing cabinet.
 */
export function roleOf(node: CatalogNode): NodeRole {
  const role = ROLES[node.kind]
  if (role !== "leaf" || !node.has_children) return role
  return node.representations.length > 0 ? "leaf" : "container"
}

export function iconOf(node: CatalogNode): string {
  if (node.kind === "report") {
    return node.has_children ? REPORT_SECTION_ICON : ICONS.report
  }
  if (node.kind === "table" && node.specialization?.kind === "timescale_hypertable") {
    return TIMESCALE_ICON
  }
  if (node.kind === "znode") {
    if (node.readable === false) return ZNODE_LOCKED_ICON
    return node.data_length === 0 && node.has_children ? ZNODE_BRANCH_ICON : ICONS.znode
  }
  if (node.kind === "feed") return FEED_ICONS[node.feed]
  if (node.kind === "view") {
    if (node.specialization?.kind === "timescale_continuous_aggregate") {
      return TIMESCALE_ICON
    }
    return node.is_materialized === true ? MATERIALIZED_VIEW_ICON : ICONS.view
  }
  // A file and a member of one are drawn the same way: by what opening them
  // shows, and as a folder when they are walked into instead.
  if (node.kind !== "file" && node.kind !== "entry") return ICONS[node.kind]
  const preferred = node.representations[0]
  if (preferred === undefined) {
    return node.has_children ? ICONS.directory : ICONS[node.kind]
  }
  return REPRESENTATION_ICONS[preferred.kind] ?? ICONS[node.kind]
}

function captionOf(node: CatalogNode): string | undefined {
  switch (node.kind) {
    case "table":
      return node.row_count_estimate === null || node.row_count_estimate === undefined
        ? notCounted()
        : t("catalog.nodes.estimate", { n: node.row_count_estimate }, node.row_count_estimate)
    // In the same column as a table's estimate, because it is the same
    // question asked of the same kind of thing. The answer is that there is
    // nothing stored to count.
    case "view":
      return notCounted()
    case "report":
      // The source's own line about what the report answers. Nothing here
      // rewrites it: only the source knows what its statement is for.
      return node.description ?? undefined
    case "file":
      return formatSize(node.size_bytes)
    case "dataset":
      return datasetCaption(node)
    case "entry":
      return entryCaption(node)
    case "key":
      return keyCaption(node)
    case "znode":
      return znodeCaption(node)
    case "topic":
      return topicCaption(node)
    case "consumer_group":
      return groupCaption(node)
    case "amqp_queue":
      return queueCaption(node)
    case "amqp_stream":
      return streamCaption(node)
    case "exchange":
      return node.internal === true
        ? `${node.exchange_type} · ${t("catalog.nodes.internal")}`
        : node.exchange_type
    case "symbol":
      return `${node.base} / ${node.quote}`
    case "container":
      return containerCaption(node)
    case "image":
      return imageCaption(node)
    case "volume":
      return usedCaption(node.driver, node.containers)
    case "k8s_object":
      // The first columns of the cluster's own table: "1/1 · Running" (D465).
      return node.summary ?? undefined
    case "routine":
    case "ml_model":
    case "backup":
    case "backup_schedule":
      // What the source says it is: "Function · SQL" (D486), "bk_google · READY" (D540),
      // "bk_google · 0 3 * * * UTC" (D542).
      return node.summary ?? undefined
    case "network":
      return usedCaption(
        `${node.driver} · ${t(`catalog.nodes.network_${node.network_kind ?? "user"}`)}`,
        node.containers
      )
    case "database":
      // Said even when it is nothing: a database with no keys in it is a fact
      // about the server, and an empty caption reads as one nobody counted.
      return node.keys === null || node.keys === undefined
        ? undefined
        : node.keys === 0
          ? t("catalog.nodes.empty")
          : counted(node.keys, "key")
    default:
      return undefined
  }
}

/**
 * Why a relation's count is missing, for the reader who wonders.
 *
 * Only a relation has one: every other kind either states its measure or is
 * not measured at all, and a hint on a row whose column is filled would be a
 * tooltip about nothing.
 */
function captionHintOf(node: CatalogNode): string | undefined {
  if (node.kind === "view") {
    return t("catalog.nodes.view_hint")
  }
  if (node.kind !== "table") return undefined
  if (node.row_count_estimate !== null && node.row_count_estimate !== undefined) {
    return undefined
  }
  return t("catalog.nodes.not_analysed")
}

/** What a sheet says about itself before it is opened. */
function datasetCaption(node: Extract<CatalogNode, { kind: "dataset" }>): string | undefined {
  const parts: string[] = []
  if (node.row_count !== null && node.row_count !== undefined) {
    parts.push(counted(node.row_count, "row"))
  }
  if (node.column_count !== null && node.column_count !== undefined) {
    parts.push(counted(node.column_count, "column"))
  }
  // A sheet hidden in the spreadsheet is still listed: hiding is presentation
  // rather than permission, and saying so is what keeps that honest.
  if (node.hidden === true) parts.push(t("catalog.nodes.hidden"))
  return parts.length === 0 ? undefined : parts.join(" · ")
}

/**
 * What one of a key holds is called, which is not the same word for each.
 *
 * "11 items" about a string of eleven characters is a number with the wrong
 * noun on it, and the noun is the part that says what was counted.
 */
const KEY_UNITS: Partial<Record<string, Noun>> = {
  string: "character",
  hash: "field",
  list: "item",
  set: "member",
  zset: "member",
  stream: "entry",
}

/**
 * What a key says about itself before it is opened.
 *
 * Its type, how much is in it, and how long it has left. The expiry was read
 * when the level was listed and is already out of date by the time it is
 * drawn, which is why it is a caption and never something a decision is made
 * from.
 */
function keyCaption(node: Extract<CatalogNode, { kind: "key" }>): string | undefined {
  const parts: string[] = [node.data_type]
  if (node.length !== null && node.length !== undefined) {
    parts.push(counted(node.length, KEY_UNITS[node.data_type] ?? "item"))
  }
  if (node.ttl_seconds !== null && node.ttl_seconds !== undefined) {
    parts.push(t("catalog.nodes.expires_in", { duration: formatDuration(node.ttl_seconds) }))
  }
  return parts.join(" · ")
}

/** What a znode says about itself before it is opened: its data and its children. */
function znodeCaption(node: Extract<CatalogNode, { kind: "znode" }>): string | undefined {
  if (node.readable === false) return t("catalog.nodes.no_access")
  const parts: string[] = []
  if ((node.data_length ?? 0) > 0) parts.push(formatSize(node.data_length ?? 0))
  if ((node.children ?? 0) > 0) parts.push(counted(node.children ?? 0, "child"))
  if (node.ephemeral === true) parts.push(t("catalog.nodes.ephemeral"))
  return parts.length === 0 ? undefined : parts.join(" · ")
}

/** A topic's partitions and the messages they span (D305). */
function topicCaption(node: Extract<CatalogNode, { kind: "topic" }>): string | undefined {
  const parts = [counted(node.partitions ?? 0, "partition")]
  if (node.messages !== null && node.messages !== undefined) {
    parts.push(counted(node.messages, "message"))
  }
  return parts.join(" · ")
}

/** A group's state and how many are reading in it (D305). */
function groupCaption(node: Extract<CatalogNode, { kind: "consumer_group" }>): string | undefined {
  const parts = [t(`catalog.nodes.group_${node.state ?? "unknown"}`)]
  if ((node.members ?? 0) > 0) parts.push(counted(node.members ?? 0, "consumer"))
  return parts.join(" · ")
}

/**
 * A queue's type in RabbitMQ's own word, what waits in it, what is taken and
 * not yet acknowledged, and who takes it (D326).
 */
function queueCaption(node: Extract<CatalogNode, { kind: "amqp_queue" }>): string {
  const parts = [node.queue_type]
  if (node.ready !== null && node.ready !== undefined) parts.push(counted(node.ready, "message"))
  if ((node.unacknowledged ?? 0) > 0) {
    parts.push(t("catalog.nodes.unacknowledged", { n: node.unacknowledged ?? 0 }))
  }
  if ((node.consumers ?? 0) > 0) parts.push(counted(node.consumers ?? 0, "consumer"))
  return parts.join(" · ")
}

/** A stream's messages and its readers (D326). */
function streamCaption(node: Extract<CatalogNode, { kind: "amqp_stream" }>): string | undefined {
  const parts: string[] = []
  if (node.messages !== null && node.messages !== undefined) {
    parts.push(counted(node.messages, "message"))
  }
  if ((node.consumers ?? 0) > 0) parts.push(counted(node.consumers ?? 0, "consumer"))
  return parts.length === 0 ? undefined : parts.join(" · ")
}

/** A container's image and what it publishes; its state is the dot (D407). */
function containerCaption(node: Extract<CatalogNode, { kind: "container" }>): string | undefined {
  const parts: string[] = []
  if (node.image) parts.push(node.image)
  if ((node.ports ?? []).length > 0) parts.push((node.ports ?? []).join(", "))
  return parts.length === 0 ? undefined : parts.join(" · ")
}

/** The states in which a container's process is running, healthy or not (D407). */
const UP_STATES = new Set(["running", "healthy", "unhealthy", "starting"])

/** Whether a container's process is running, whatever its health says. */
export function isUp(node: Extract<CatalogNode, { kind: "container" }>): boolean {
  return UP_STATES.has(node.state ?? "unknown")
}

/** An image's size and how many containers use it (D407). */
function imageCaption(node: Extract<CatalogNode, { kind: "image" }>): string | undefined {
  const parts: string[] = []
  if (node.size_bytes !== null && node.size_bytes !== undefined) parts.push(formatSize(node.size_bytes))
  if ((node.containers ?? 0) > 0) parts.push(counted(node.containers ?? 0, "container"))
  return parts.length === 0 ? undefined : parts.join(" · ")
}

function usedCaption(what: string, containers: number | undefined): string {
  return (containers ?? 0) > 0 ? `${what} · ${counted(containers ?? 0, "container")}` : what
}

/** A number of seconds in the largest unit that still says something. */
export function formatDuration(seconds: number): string {
  if (seconds < 60) return t("catalog.duration.seconds", { n: seconds })
  if (seconds < 3600) return t("catalog.duration.minutes", { n: Math.round(seconds / 60) })
  if (seconds < 86400) return t("catalog.duration.hours", { n: Math.round(seconds / 3600) })
  return t("catalog.duration.days", { n: Math.round(seconds / 86400) })
}

/** What an entry of an archive says about itself before it is opened. */
function entryCaption(node: Extract<CatalogNode, { kind: "entry" }>): string | undefined {
  if (node.is_link === true) return t("catalog.nodes.link")
  if (node.is_encrypted === true) return t("catalog.nodes.encrypted")
  if (node.has_children) return undefined
  return node.size_bytes === null || node.size_bytes === undefined
    ? undefined
    : formatSize(node.size_bytes)
}

/** What a caption counts, each a plural message of its own. */
type Noun =
  | "row"
  | "column"
  | "key"
  | "character"
  | "field"
  | "item"
  | "member"
  | "entry"
  | "child"
  | "partition"
  | "message"
  | "consumer"
  | "container"

function counted(count: number, noun: Noun): string {
  return t(`catalog.count.${noun}`, { n: count }, count)
}

function isPreferred(node: CatalogNode): boolean {
  return node.kind === "database" && node.preferred === true
}

function isSystem(node: CatalogNode): boolean {
  switch (node.kind) {
    case "schema":
    case "table":
    case "view":
    case "znode":
    case "topic":
    case "exchange":
      return node.is_system ?? false
    default:
      return false
  }
}

export function isReadableNode(node: CatalogNode): boolean {
  // Kept as the rows-specific question used by the import dialog. Opening a
  // catalog node uses the preferred representation instead.
  return node.representations.some((representation) => representation.kind === "table")
}

/**
 * Map catalog nodes onto rows of the list.
 *
 * The switches narrow on `kind`, so a new node kind added on the backend
 * becomes a type error here rather than a silently missing caption or a row
 * nobody decided what to do with.
 */
export function toListNodes(nodes: CatalogNode[], group?: string): ListNode[] {
  return nodes.map((node) => {
    const hint = captionHintOf(node)
    return {
      id: node.id,
      label: node.name,
      caption: captionOf(node),
      ...(hint === undefined ? {} : { captionHint: hint }),
      icon: iconOf(node),
      role: roleOf(node),
      kind: node.kind,
      readable: node.representations.length > 0,
      representations: node.representations,
      system: isSystem(node),
      preferred: isPreferred(node),
      describable: node.describable === true,
      summarizable: node.summarizable === true,
      holdsNodes: node.has_children === true,
      ...(node.kind === "schema" && node.frameworks?.length
        ? { frameworks: node.frameworks }
        : {}),
      ...(node.kind === "schema" && node.term !== undefined && node.term !== "schema" ? { term: node.term } : {}),
      // Only a table knows roughly how many rows it holds. A file would have
      // to be read from end to end to answer, so the grid pages without a
      // total.
      rowEstimate: node.kind === "table" ? node.row_count_estimate : null,
      ...(group === undefined ? {} : { group }),
      ...((node.kind === "k8s_object" || node.kind === "file" || node.kind === "directory") && node.actions != null
        ? { actions: node.actions }
        : {}),
      ...(node.kind === "container" ? { up: isUp(node) } : {}),
    }
  })
}

/** The groupings among a level's children: what the filter above it offers. */
export function groupsOf(nodes: ListNode[]): ListNode[] {
  return nodes.filter((node) => node.role === "group")
}

/**
 * Whether the head of a level says where we are. Read off what the level
 * holds and never off the type of the source.
 *
 * A level that offers groupings already says one thing about itself on that
 * line; one that offers none has the line to itself. Drawing the path only
 * after the first step would make it appear and disappear while walking in
 * and out.
 */
export function showsPath(depth: number, groups: ListNode[]): boolean {
  return depth > 1 || groups.length === 0
}

/**
 * The path of the level standing on the node with this id.
 *
 * A level whose head draws a path is a level whose ids are paths below the
 * root of the connection, and a path is written from that root: "/" is the
 * root itself, which is a place like any other and not a level with nothing
 * to say. The same form the owner of the source stores as the folder their
 * connection points at, so what is copied here can be pasted there.
 */
export function levelPath(currentId: string | null): string {
  return `/${currentId ?? ""}`
}
