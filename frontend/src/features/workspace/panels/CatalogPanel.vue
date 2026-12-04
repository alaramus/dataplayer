<script setup lang="ts">
import { appIcons } from "@/shared/ui"
import { computed, inject, nextTick, onBeforeUnmount, onDeactivated, ref, toRef, useId, watch } from "vue"

import type { DetectedFramework, NodeMatch } from "@/client"
import CatalogActions from "@/features/catalog/CatalogActions.vue"
import CatalogList from "@/features/catalog/CatalogList.vue"
import KeyspaceTree from "@/features/catalog/KeyspaceTree.vue"
import { useLiveChanges } from "@/features/catalog/liveChanges"
import { madeBy, markableOf, openedBy, reloadedBy, replacementsOf, tickableKindsOf, ticksAfter } from "@/features/catalog/actions"
import type { ActionOutcome } from "@/features/catalog/actions"
import { useCatalogLoader, useNodeActions, useNodePathLoader, useNodeSearcher } from "@/features/catalog/api"
import type { SearchScope } from "@/features/catalog/api"
import { rememberAnswer, shouldAsk } from "@/features/catalog/contentSearch"
import { POINTING_MS, useFadingMark } from "@/features/catalog/fadingMark"
import { frameworksOf, toggleFrameworkFilter } from "@/features/catalog/frameworks"
import { rememberGroups, rememberedGroups } from "@/features/catalog/groupsMemory"
import { isPathTrail, locationOf } from "@/features/catalog/location"
import { listPlace, treePlace } from "@/features/catalog/place"
import type { Location } from "@/features/catalog/location"
import { locationFromAncestors, revealPlan } from "@/features/catalog/reveal"
import type { CatalogHolding } from "@/features/catalog/reveal"
import { foundNodes, searchSummary } from "@/features/catalog/search"
import type { FoundNodes } from "@/features/catalog/search"
import { useSearchHistory } from "@/features/catalog/useSearchHistory"
import { adapterIcon } from "@/features/connectors/adapters"
import {
  connectorColorOf,
  useAdapterTypes,
  useConnectionFreshness,
  useConnectors,
} from "@/features/connectors/api"
import { useCatalogLevel } from "@/features/catalog/useCatalogLevel"
import { groupTitle, levelPath, showsPath, toListNodes } from "@/features/catalog/nodes"
import type { ListNode } from "@/features/catalog/nodes"
import { useSearchIndexWindow } from "@/features/searchIndex/searchIndexWindow"
import BackupsDialog from "@/features/services/BackupsDialog.vue"
import SourceErrorBanner from "@/features/sshKeys/SourceErrorBanner.vue"
import PanelCommands from "@/features/workspace/PanelCommands.vue"
import { offerSettle, publishSide } from "@/features/workspace/catalogSides"
import { workspaceKey } from "@/shared/workspace"
import type { CatalogSide } from "@/features/workspace/catalogSides"
import { useReloadable } from "@/features/workspace/reloadable"
import { useWorkspaceActions } from "@/features/workspace/state"
import type { RevealTarget } from "@/features/workspace/state"
import { messageOf, statusOf } from "@/shared/api/errors"
import { copyText } from "@/shared/clipboard"
import { useCurrentUser } from "@/shared/auth/currentUser"
import { t } from "@/shared/i18n"
import {
  AppBanner,
  AppButton,
  AppCopyButton,
  AppIconButton,
  AppInput,
  AppMenu,
  AppSelect,
  AppSpinner,
  AppToolbarRule,
  AppTooltip,
  useConfirm,
  useToast,
} from "@/shared/ui"
import { panelColorStyle } from "@/shared/ui/panelColor"
import { useSourceChangesStore } from "@/stores/sourceChanges"
import { diagramNodes, MAX_RELATIONS } from "@/features/relationships/model"

const props = defineProps<{
  panelId: string
  connectorId: string
  title: string
  adapterType: string
  /** The card the connection was made from (D264). */
  face?: string
  /** Where the tab was left: a list's level, a tree's open branches. */
  startAt?: string
  open?: string[]
}>()

const toast = useToast()
const confirm = useConfirm()
const workspace = useWorkspaceActions()
const connectorId = computed(() => props.connectorId)
const rootLabel = computed(() => props.title)
const level = useCatalogLevel(connectorId, rootLabel)
// The level's vocabulary, the same question the menu asks and so one request:
// a tick box is drawn only for a kind some command of the menu acts on.
const vocabulary = useNodeActions(
  connectorId,
  computed(() => (level.currentId.value === null || level.currentId.value === "" ? null : [level.currentId.value]))
)
// No actions at all is the source's answer rather than the level's, kept once
// heard so the next level does not draw boxes while it asks again.
const noActions = ref(false)
watch(
  () => vocabulary.error.value,
  (cause) => {
    if (statusOf(cause) === 501) noActions.value = true
  }
)
const tickable = computed(() => tickableKindsOf(vocabulary.data.value, noActions.value, level.items.value))
// A source nothing can be done to has no tick column at all, not one filled in.
const ticks = computed(() => !noActions.value || (tickable.value?.size ?? 0) > 0)

/**
 * The colour of the connection this catalog belongs to, if it was given one.
 *
 * Only the mark that points at a row uses it: that mark is the answer to a
 * press on the tab of a table, and the tab it came from is drawn in this
 * colour. Read out of the list rather than carried on the panel, so saving or
 * resetting a colour reaches a catalog that is already open.
 */
const connectors = useConnectors()
const color = computed(() => connectorColorOf(connectors.data.value, props.connectorId))

const frameworks = computed(() => frameworksOf(level.groups.value, level.selectedGroups.value))

function filterFramework(framework: DetectedFramework) {
  level.clearSearch()
  level.filter.value = toggleFrameworkFilter(level.filter.value, framework)
  historyOpen.value = false
}

const me = useCurrentUser()
const history = useSearchHistory(
  computed(() => me.data.value?.id ?? null),
  connectorId,
  level.filter
)
const historyOpen = ref(false)
const historyId = useId()
const historyItems = computed(() =>
  history.entries.value.map((query) => ({
    name: query,
    label: query,
    removeLabel: t("workspace.catalog.remove_from_history", { query }),
  }))
)
watch(history.entries, (entries) => {
  if (entries.length === 0) historyOpen.value = false
})
onDeactivated(() => { historyOpen.value = false })

function showHistory() {
  historyOpen.value = history.entries.value.length > 0
}

function leaveFilter() {
  history.remember()
  // Keyboard users may move from the field into the popup's removal buttons.
  if (!document.getElementById(historyId)?.contains(document.activeElement)) {
    historyOpen.value = false
  }
}

function selectHistory(query: string) {
  clearFound()
  history.select(query)
}

/**
 * What a diagram would be drawn of: the ticks, or everything the filter left.
 *
 * A line of the actions menu like Details, so the scope is the same question
 * the rest of the menu asks — and the line is disabled, not hidden, while the
 * set is empty or larger than one diagram holds (D97).
 */
const diagramSelection = computed(() => diagramNodes(level.checkedNodes.value, level.items.value))
const drawableNodes = computed(() =>
  !level.loading.value &&
  diagramSelection.value.length > 0 &&
  diagramSelection.value.length <= MAX_RELATIONS
)
function showRelationships() {
  if (!drawableNodes.value) return
  workspace.openRelationships({ connectorId: props.connectorId, connectorName: props.title, adapterType: props.adapterType, nodes: diagramSelection.value })
}

/** A tree has no relation-level picker, so draw its table nodes directly. */
async function showTreeRelationships() {
  try {
    const tables = toListNodes((await loadChildren(props.connectorId, treeLevelId.value)).nodes)
      .filter((node) => node.kind === "table" && node.describable)
    if (tables.length === 0) {
      toast.info(t("workspace.catalog.no_tables_to_draw"))
      return
    }
    workspace.openRelationships({
      connectorId: props.connectorId,
      connectorName: props.title,
      adapterType: props.adapterType,
      nodes: tables.slice(0, MAX_RELATIONS).map(({ id, label }) => ({ id, label })),
    })
  } catch (cause) {
    toast.error(messageOf(cause, t("workspace.catalog.read_failed")))
  }
}

/**
 * Whether the first level has come back.
 *
 * What the head shows follows from what the level holds, and before the first
 * answer it holds nothing — which reads the same as a level with nothing to
 * filter by. Deciding then would draw the path for one round trip and take it
 * away again on every source that does have groupings. `loading` cannot stand
 * in for this: it goes up on every later reload too, and the head would blink
 * each time.
 */
const answered = ref(false)

// The level that is on screen, not the root: the path and the ticks are where
// the user put them, and going back to the top is navigation rather than a
// refresh.
async function reloadHere() {
  await level.reload(level.path.value[level.path.value.length - 1]?.id ?? null)
}

useReloadable(() => props.panelId, reloadHere)

// Whether this connection keeps anything at all, and for how long: the badge
// is about data that may be older than the read, so a source that is always
// read live has no badge rather than a permanent one (D105).
const { keepsAnswers, cacheWindow } = useConnectionFreshness(
  toRef(props, "connectorId")
)

/**
 * Something else changed this connection, so this list is out of date (D66).
 *
 * A console dropping a table is in another panel, and this one holds its rows
 * rather than reading them through the query cache. Which nodes changed does
 * not have to be known here: the level re-reads where it is standing, which
 * is the only thing on screen.
 */
const changes = useSourceChangesStore()
let ownChangeAt = 0
watch(
  () => changes.lastChange(props.connectorId),
  async (at, before) => {
    if (at === 0 || at === before || at === ownChangeAt) return
    await level.reload(level.path.value[level.path.value.length - 1]?.id ?? null)
    const made = [...changes.madeBy(props.connectorId, at)]
    if (made.length === 0) return
    if (asTree.value) void tree.value?.mark(made)
    else markMade(made)
  }
)

/**
 * The rows this catalog points at: the node it was told to point at, or what
 * an action has just made on the level it stands on (D536).
 *
 * Taken from the workspace rather than passed in: the panel may have been
 * opened by the very press that asked for the pointing, so `immediate` is what
 * catches the target that was set before this existed.
 *
 * Where the node lives is asked of the source, which is the only party that
 * knows what its own ids are made of — see D21. Nothing here takes one apart.
 */
// Destructured so the template reads the ref directly: a ref reached through
// an object is not unwrapped there.
const {
  value: revealedNode,
  show: showRevealed,
  clear: clearReveal,
} = useFadingMark<ReadonlySet<string>>(POINTING_MS)

function point(nodeId: string) {
  showRevealed(new Set([nodeId]))
}

const loadPath = useNodePathLoader()
const loadChildren = useCatalogLoader()

/**
 * Stand where the node lives, then point at it — unless standing there would
 * wipe what this catalog holds, when another catalog does it instead (D205).
 *
 * The path is asked for every time rather than only when the node is out of
 * sight: one road through the code, and the answer is cached. The mark is set
 * a tick later, because putting the trail in place is itself a change of
 * level, and a change of level is what takes a mark off.
 */
async function reveal(target: RevealTarget) {
  const { nodeId, label } = target
  try {
    // Whether this is a tree is the type's to say, and a catalog opened by
    // this very press may not have heard yet.
    if (sourceType.value === undefined) await adapterTypes.suspense()
    const location = await whereIs(target)
    if (location === null) {
      // The source cannot walk back up and the pointer names no way down.
      // That is a fact about it rather than an event, so nothing is said: the
      // node is marked if it happens to be on the level already, which is all
      // this could do before D21.
      point(nodeId)
      return
    }
    if (asTree.value) {
      await revealInTree(location, nodeId)
      return
    }
    const plan = revealPlan(holding(), location, nodeId)
    if (plan === "elsewhere") {
      workspace.duplicateCatalog(props.panelId, location.parentId, {
        nodeId,
        label,
        ...(target.ancestors === undefined ? {} : { ancestors: target.ancestors }),
      })
      return
    }
    if (plan === "leave-search") leaveSearchFor(nodeId)
    else if (plan === "walk") await level.showLocation(location)
    await nextTick()
    point(nodeId)
  } catch (cause) {
    const status = statusOf(cause)
    if (status === 404) {
      // A tab outlives the table it shows. Worth a word: without one the
      // press looks like it did nothing.
      toast.info(t("workspace.catalog.node_gone", { name: label }))
      return
    }
    toast.error(messageOf(cause, t("workspace.catalog.find_failed")))
  }
}

/**
 * Where the node lives, as its source says, or — for a tree whose source has
 * no node path, a Redis key — as the hit that found it said. Null when nobody
 * can say.
 */
async function whereIs(target: RevealTarget): Promise<Location | null> {
  try {
    return locationOf(await loadPath(props.connectorId, target.nodeId))
  } catch (cause) {
    if (statusOf(cause) !== 501) throw cause
    // A tree stands at the top of its connection, so the groupings it offers
    // are the ones an ancestor can be.
    if (target.ancestors === undefined || !asTree.value) return null
    return locationFromAncestors(target.ancestors, level.groups.value.map((group) => group.id))
  }
}

function holding(): CatalogHolding {
  return {
    currentId: level.currentId.value,
    selectedGroups: level.selectedGroups.value,
    searched: level.found.value !== null,
    filter: level.filter.value,
    ticked: level.checked.value.length,
    shown: level.items.value.map((node) => node.id),
  }
}

/**
 * Back from search results to the level they were searched from. The words
 * stay a filter, as Back leaves them, unless they would hide the very row
 * being pointed at: then they were the search's and go with it.
 */
function leaveSearchFor(nodeId: string) {
  level.clearSearch()
  if (!level.items.value.some((node) => node.id === nodeId)) level.filter.value = ""
}

/**
 * A tree is not walked into a folder, as a list is: it is rooted in the one
 * grouping that is on, and the folders on the way are branches it opens.
 * Walked, the level had no groupings, and the tree was rooted in nothing —
 * every database at once.
 */
async function revealInTree(location: Location, nodeId: string) {
  // Pointed at from elsewhere: the whole tree, or the row may be hidden.
  clearTreeSearch()
  level.filter.value = ""
  const group = location.groups[0]
  if (group !== undefined && treeRoot.value !== group) await level.setGroups([group])
  await nextTick()
  const branches = location.crumbs.flatMap((crumb) => (crumb.id === null ? [] : [crumb.id]))
  await tree.value?.reveal(branches, nodeId)
}

/**
 * One chain for everything that moves the level.
 *
 * The first read and a pointing that arrived together with the panel would
 * otherwise race, and whichever lost would leave the catalog somewhere the
 * user did not ask for — the pointing is what opened the panel, so the two
 * start in the same breath. They run in the order they are queued here, which
 * is why the first read is queued in setup rather than on mount.
 */
let work: Promise<void> = Promise.resolve()

function queue(job: () => Promise<void>): Promise<void> {
  work = work.then(job, job)
  return work
}

void queue(async () => {
  try {
    // What was ticked here last time, when anybody has said. The default rule
    // is for a connection nobody has an opinion about yet.
    const groups = rememberedGroups(props.connectorId)
    if (!(await openWhereLeft(groups))) await level.load(groups)
  } finally {
    answered.value = true
    keepPlace()
  }
})

/**
 * Stand on the level the tab kept, read straight away rather than after the
 * top. False when there is none, or it is gone or cannot be read: the place
 * is not said, and the catalog opens at the top instead.
 */
async function openWhereLeft(rootGroups: string[] | undefined): Promise<boolean> {
  if (!props.startAt) return false
  try {
    const path = await loadPath(props.connectorId, props.startAt)
    const current = path[path.length - 1]
    if (current === undefined) return false
    const location = locationOf(path)
    return await level.openAt({
      ...location,
      crumbs: [...location.crumbs, { id: current.id, label: current.name, kind: current.kind }],
      parentId: current.id,
    }, rootGroups)
  } catch {
    return false
  }
}

/**
 * Write where a list stands into its tab, so a reload opens it there. A tree
 * reports its open branches itself, and a source not yet known could be
 * either, so nothing is written for it: a list's place would wipe a tree's.
 */
function keepPlace() {
  if (!answered.value || sourceType.value === undefined || asTree.value) return
  workspace.placeCatalog(props.panelId, listPlace(level.currentId.value))
}

watch(
  workspace.revealTarget,
  () => {
    const target = workspace.takeReveal(props.connectorId, props.panelId)
    if (target !== null) void queue(() => reveal(target))
  },
  { immediate: true }
)

// Pointing says "here it is", which stops being true the moment the level is
// no longer the one it was said about — sooner than the few seconds, if the
// user walks away in the meantime.
watch(
  () => level.path.value.map((crumb) => crumb.id).join("/"),
  () => {
    clearReveal()
  }
)

/**
 * What the level offers to look at, and what each one says about itself.
 *
 * The caption goes into the label because this control has nowhere else to
 * put one: "db3" and "db3 · 110 keys" are the difference between guessing
 * which database holds the data and being told.
 */
const groupOptions = computed(() =>
  level.groups.value.map((group) => ({
    label: group.caption === undefined ? group.label : `${group.label} · ${group.caption}`,
    value: group.id,
  }))
)

const showPath = computed(
  () => answered.value && showsPath(level.path.value.length, level.groups.value)
)

/** Whether this level has a path to copy at all: see `isPathTrail`. */
// And only where folders are the source's own, as a storage's are: Kafka's
// Topics is a folder the catalog draws, and neither `/topics` nor its root's
// `/` names anything a reader can paste elsewhere.
const pathIsCopyable = computed(
  () =>
    isPathTrail(level.path.value) &&
    (tickable.value === null || tickable.value.has("directory"))
)

/** What the level is called, for a form that acts on the level itself. */
const levelLabel = computed(
  () => level.path.value[level.path.value.length - 1]?.label ?? props.title
)

/**
 * Where something new would be made, as the server names it.
 *
 * The groupings that are ticked, because their contents are what the list is
 * showing: a table is loaded into a schema, and a schema is a grouping here
 * rather than a folder one walks into. A source that offers no groupings — a
 * personal directory — puts new things in the level itself.
 */
const places = computed<(string | null)[]>(() =>
  level.selectedGroups.value.length > 0 ? [...level.selectedGroups.value] : [level.currentId.value]
)

const placeLabel = computed(() => {
  const chosen = level.groups.value.filter((group) => level.selectedGroups.value.includes(group.id))
  return chosen.length === 0 ? levelLabel.value : chosen.map((group) => group.label).join(", ")
})

/**
 * Every grouping this level offers, for a form that asks for one.
 *
 * All of them and not only what is ticked: moving a table means naming a
 * schema other than the one it is in, and the ticked ones are the schemas
 * being looked at.
 */
const groupings = computed(() =>
  level.groups.value.map((group) => ({
    id: group.id,
    label: group.label,
    system: group.system,
    ...(group.term === undefined ? {} : { term: group.term }),
  }))
)

const selectedGroupNodes = computed(() =>
  level.groups.value
    .filter((group) => level.selectedGroups.value.includes(group.id))
    .map((group) => ({ id: group.id, label: group.label, kind: group.kind }))
)

/** What is ticked, in one phrase, for a form that acts on the ticked nodes. */
const checkedLabel = computed(() => {
  const ticked = level.checkedNodes.value
  if (ticked.length === 1) return ticked[0]?.label ?? ""
  return t("workspace.catalog.items", { n: ticked.length }, ticked.length)
})

/**
 * The one ticked node the source will describe, or nothing.
 *
 * One, because a summary is about a node rather than about a selection. Which
 * nodes have one is the source's own answer, carried on the node (D75), so a
 * source that describes none never draws the line and a database's tables do
 * not offer a details tab that would answer 501.
 */
const describedNode = computed(() => {
  const ticked = level.checkedNodes.value
  if (ticked.length !== 1) return null
  const node = ticked[0]
  return node !== undefined && node.summarizable ? node : null
})

// Said by the type, so Details is on every level, greyed until a node is
// ticked, and not only where a level happens to hold one it describes.
const describesNodes = computed(
  () =>
    sourceType.value?.capabilities.some((one) => one.code === "details") === true ||
    level.items.value.some((node) => node.summarizable)
)

/**
 * Where we are, in the clipboard.
 *
 * The source's own name for this level and not the trail as it is drawn: the
 * crumbs are labels a reader follows, while the id is the string that names
 * the place — for a file source, the path below the root, which is what the
 * root's owner types elsewhere. Written from the root, so the root itself is
 * "/" rather than nothing to copy: see `levelPath` in `nodes.ts`.
 */
async function copyPath() {
  try {
    await copyText(levelPath(level.currentId.value), { from: "catalog" })
    toast.success(t("workspace.catalog.path_copied"))
  } catch {
    toast.error(t("workspace.catalog.path_copy_refused"))
  }
}

/** The connection whose backups are being looked at, when they are. */
const backingUp = ref<{ id: string; name: string } | null>(null)

function showBackups() {
  backingUp.value = { id: props.connectorId, name: props.title }
}

const searchIndexWindow = useSearchIndexWindow()

function showSearchIndex() {
  // The level the catalog stands in is the folder offered for its files' text
  // (D217); the server refuses one that is not a folder.
  const here = level.currentId.value
  searchIndexWindow.open({
    id: props.connectorId,
    name: props.title,
    folder: here ? { id: here, label: levelLabel.value } : null,
  })
}

function showDetails() {
  const node = asTree.value ? treeDescribed.value : describedNode.value
  if (node === null) return
  workspace.openSummary({
    connectorId: props.connectorId,
    nodeId: node.id,
    title: node.label,
    connectorName: props.title,
    adapterType: props.adapterType,
  })
}

/**
 * Whether this source can be searched at all.
 *
 * Read off the code the type catalog publishes, not off its name and not off
 * the wording of a capability: a title is written to be read, a code is a
 * promise (D76). The answer never changes while the app runs, so the query
 * behind it is fetched once.
 */
const adapterTypes = useAdapterTypes()
const sourceType = computed(() =>
  (adapterTypes.data.value ?? []).find((type) => type.name === props.adapterType)
)
const canSearch = computed(
  () => sourceType.value?.capabilities.some((one) => one.code === "search") === true
)

/**
 * Whether this source draws the structure of what it holds at all.
 *
 * The same promise, asked of the type and not of the rows in front of us. The
 * question used to be put to the level — does anything listed here describe
 * itself — and a level with nothing on it answered no: with no schema ticked,
 * or one that is empty, the line left the menu altogether instead of standing
 * there disabled with the rest of them (D97).
 */
const drawsNodes = computed(
  () => sourceType.value?.capabilities.some((one) => one.code === "relationship_graph") === true
)

/**
 * Whether this source can be searched inside its files as well.
 *
 * Its own code, because it is its own promise: a database lists names and
 * cannot be grepped, and offering the gesture there would be offering a 501
 * (D76).
 */
const canSearchContents = computed(
  () => sourceType.value?.capabilities.some((one) => one.code === "content_search") === true
)

/**
 * Whether this catalog is expanded where it stands rather than walked.
 *
 * The source says which (D91), and this reads the answer rather than asking
 * "is this Redis". Everything the head offers —
 * a path, a set of groupings, a search — belongs to a level, so a tree shows
 * none of it and the menu is fed from the selection instead.
 */
const asTree = computed(() => sourceType.value?.catalog_shape === "tree")

// Below `sourceType` and not beside keepPlace: a watch over a const not yet
// declared throws while the panel is set up.
watch([() => level.currentId.value, sourceType], keepPlace)

/** Whether the line starts with where we are: a path or a choice of groupings. */
const showsLocation = computed(
  () => (showPath.value && !asTree.value) || groupOptions.value.length > 0
)

/** What the tree has selected, which is one node or none. */
const picked = ref<ListNode | null>(null)
const pickedIsPlace = computed(
  () => picked.value !== null && picked.value.role !== "leaf"
)

/**
 * Where the tree is rooted: the one grouping that is on, or the top.
 *
 * The same choice a list makes with its schemas, made in the same control —
 * which is the point of D91's grouping being a grouping and not a folder.
 */
const treeRoot = computed<string | null>(
  () => level.selectedGroups.value[0] ?? null
)

/** Schemas, databases — the source's own word, read off the kind (D91). */
const groupsLabel = computed(() => groupTitle(level.groups.value))

/**
 * Whether the level's groupings are looked at one at a time.
 *
 * A tree has one root. Several schemas listed together are one list with a
 * column saying where each row came from; several key spaces expanded together
 * would be one tree with no such column, and nothing joins them anyway.
 */
const oneGroupOnly = computed(() => asTree.value)

/** The one grouping a tree stands in, named as the source names it. */
const groupLabel = computed(
  () =>
    level.groups.value.find((group) => group.id === treeRoot.value)?.label ??
    props.title
)

/** One control, whichever shape it is in: a list of ids either way. */
function pickGroups(chosen: unknown) {
  const ids = Array.isArray(chosen) ? (chosen as string[]) : [chosen as string]
  const wanted = ids.filter((id) => id !== null && id !== undefined)
  rememberGroups(props.connectorId, wanted)
  void level.setGroups(wanted)
}

/**
 * Where something new would be made in a tree.
 *
 * The selected branch, or the root of the tree when a leaf is selected or
 * nothing is: a client cannot derive the branch a leaf hangs under, because an
 * id is the source's own string and is never taken apart here (D21).
 */
const treeLevelId = computed(() =>
  pickedIsPlace.value ? (picked.value?.id ?? null) : treeRoot.value
)
const treeChecked = computed(() =>
  picked.value !== null && !pickedIsPlace.value ? [picked.value] : []
)
/** Whether the tree's source describes its nodes: Details is offered, greyed until one is picked. */
const treeDescribes = ref(false)
/** The selected node of a tree, when the source will describe it (D75): a znode (D298). */
const treeDescribed = computed(() => {
  const node = treeChecked.value[0]
  return node !== undefined && node.summarizable ? node : null
})
const tree = ref<InstanceType<typeof KeyspaceTree> | null>(null)

// A source that tells changes refreshes what is on screen by itself (D303):
// the levels open in the tree, or the level a list stands on (D414), and the
// tabs open on this connection.
useLiveChanges({
  connectorId: () => props.connectorId,
  live: () => sourceType.value?.capabilities.some((one) => one.code === "live_changes") === true,
  shown: () => [
    ...(asTree.value
      ? [treeRoot.value, ...(tree.value?.expandedIds() ?? [])]
      : [level.currentId.value]),
    ...(workspace.nodesOpenOn?.(props.connectorId) ?? []),
  ],
  onChange: (event) => {
    if (asTree.value) {
      if (event.everything) void tree.value?.reload()
      else void tree.value?.refreshLevels(event.levels)
    } else if (event.everything || event.levels.includes(level.currentId.value)) {
      void level.reload(level.currentId.value)
    }
    const levels = event.levels.filter((one): one is string => one !== null)
    workspace.reloadNodes?.(props.connectorId, [...event.nodes, ...levels], event.everything)
  },
})

/** Where this catalog stands and what is ticked, for a pair to read (D167). */
const side = computed<CatalogSide>(() => asTree.value
  ? {
      connectorId: props.connectorId,
      place: treeLevelId.value,
      placeLabel: picked.value && pickedIsPlace.value ? picked.value.label : groupLabel.value,
      ticked: treeChecked.value.map((node) => node.id),
      tickedLabel: treeChecked.value[0]?.label ?? "",
      searchFrom: treeRoot.value,
    }
  : {
      connectorId: props.connectorId,
      place: places.value.length === 1 ? places.value[0] ?? null : null,
      placeLabel: placeLabel.value,
      ticked: [...level.checked.value],
      tickedLabel: checkedLabel.value,
      searchFrom: level.currentId.value,
    })
watch(side, (value) => publishSide(props.panelId, value), { immediate: true })
onBeforeUnmount(() => publishSide(props.panelId, null))
offerSettle(props.panelId, (outcome) => {
  if (outcome === null) untick()
  else settleTicks(outcome)
})
onBeforeUnmount(() => offerSettle(props.panelId, null))

/**
 * Already one side of a pair, where offering it to another means nothing.
 * Its actions menu and ×2 are hidden there too: in a pair, what is done is
 * done from the pair's bar (D167).
 */
const engine = inject(workspaceKey, null)
const paired = computed(() =>
  engine?.detached.value.some((entry) => entry.panelId === props.panelId && entry.group !== undefined) ?? false
)

/**
 * In a window of any kind. ×2 and Pair open a catalog beside this one in the
 * column, or tear it off into a pair; from a window there is no beside, and
 * the window is already the tearing off.
 */
const floating = computed(() =>
  engine?.detached.value.some((entry) => entry.panelId === props.panelId) ?? false
)

/** What Pair says here, with whatever is waiting for a second catalog (D167). */
const pairing = computed(() =>
  workspace.pairCommandOf?.(props.panelId) ?? { tooltip: t("workspace.pair.with_another"), refused: false }
)

/** Offered once there is something to look for, exactly as a filter is. */
const canRunSearch = computed(() => canSearch.value && level.filter.value.trim() !== "")

/** The button says what the second gesture does; nothing else would. */
const searchTooltip = computed(() =>
  asTree.value
    ? t("workspace.catalog.search_tree", { name: groupLabel.value })
    : canSearchContents.value
      ? t("workspace.catalog.search_names")
      : t("workspace.catalog.search_below")
)

/**
 * A tree's search, beside the level's rather than inside it: a level is
 * walked and a tree is rooted, and the matches are drawn by the tree in the
 * folders they lie in (D91).
 */
const searchTree = useNodeSearcher()
const treeFound = ref<{ summary: FoundNodes; matches: NodeMatch[] } | null>(null)
const treeSearching = ref(false)

async function runTreeSearch() {
  const query = level.filter.value.trim()
  treeSearching.value = true
  try {
    const result = await searchTree(props.connectorId, treeRoot.value, query)
    treeFound.value = { summary: foundNodes(query, result), matches: result.matches ?? [] }
    if (result.error_kind != null) toast.error(result.notice ?? t("workspace.catalog.search_stopped"))
  } catch (cause) {
    toast.error(messageOf(cause, t("workspace.catalog.search_failed")))
  } finally {
    treeSearching.value = false
  }
}

function clearTreeSearch() {
  treeFound.value = null
}
watch([() => props.connectorId, treeRoot], clearTreeSearch)

/** What a search left on screen, whichever shape the catalog is. */
const found = computed(() => asTree.value ? treeFound.value?.summary ?? null : level.found.value)
const searching = computed(() => asTree.value ? treeSearching.value : level.searching.value)
function clearFound() {
  if (asTree.value) clearTreeSearch()
  else level.clearSearch()
}

const foundText = computed(() => found.value === null ? "" : searchSummary(found.value))

/**
 * Search, by name or — held down — inside the files themselves.
 *
 * Shift on the same button rather than a second one: it is the same words in
 * the same field looked for in a second place, and a source that cannot read
 * its files simply never sees the difference.
 */
async function runSearch(event?: MouseEvent | KeyboardEvent) {
  historyOpen.value = false
  history.remember(true)
  if (!canRunSearch.value) return
  if (asTree.value) {
    await runTreeSearch()
    return
  }
  const scope: SearchScope =
    event?.shiftKey === true && canSearchContents.value ? "contents" : "names"
  if (scope === "contents" && !(await agreedToRead())) return
  lastScope = scope
  await level.search(scope)
}

// What the shown results were asked as, so unlocking a key part way through a
// search asks it again rather than reloading the folder under it (D147).
let lastScope: SearchScope = "names"

async function afterUnlock() {
  if (level.found.value === null) await reloadHere()
  else await level.search(lastScope)
}

/**
 * Ask once before reading everything below the folder.
 *
 * Minutes rather than milliseconds, and a keypress is a small gesture for it,
 * so the first one explains itself and offers to stop explaining. The answer
 * is this browser's — see `contentSearch.ts`.
 */
async function agreedToRead(): Promise<boolean> {
  if (!shouldAsk(localStorage)) return true
  return await confirm({
    title: t("workspace.catalog.search_inside_title"),
    message: t("workspace.catalog.search_inside_message"),
    confirmLabel: t("workspace.catalog.search_inside"),
    rememberLabel: t("workspace.catalog.do_not_ask"),
    onRemember: () => {
      rememberAnswer(localStorage, false)
    },
  })
}

/**
 * Open what a search found.
 *
 * A folder is walked into, which means standing where it lives first: the
 * trail has to say where we are, and only the source knows the way down to it
 * (D21). A file opens its tab and the results stay, because finding six of
 * them and being thrown back to a folder after the first is not a search.
 */
async function openFound(node: ListNode) {
  history.remember()
  if (node.role !== "container") {
    onOpen(node)
    return
  }
  try {
    await level.showLocation(locationOf(await loadPath(props.connectorId, node.id)))
    await level.enter(node)
  } catch (cause) {
    toast.error(messageOf(cause, t("workspace.catalog.open_failed", { name: node.label })))
  }
}

/** A click opens what can be read and walks into what cannot. */
function onOpen(node: ListNode) {
  // Remember before navigation can clear the field ahead of its blur event.
  history.remember()
  if (node.role === "container") {
    void level.enter(node)
    return
  }
  if (node.readable) {
    workspace.openRepresentation({
      connectorId: props.connectorId,
      nodeId: node.id,
      title: node.label,
      connectorName: props.title,
      adapterType: props.adapterType,
      representations: node.representations,
      describable: node.describable,
      // A node that opens and also holds nodes is a container of tables — a
      // workbook — so the tab it makes can offer the rest of them (D51).
      containerId: node.holdsNodes ? node.id : undefined,
    })
    return
  }
  // Said rather than left silent: a picture opens no tab, and without a word
  // the click looks like it did nothing at all.
  toast.info(t("workspace.catalog.no_viewer", { name: node.label }))
}

function onToggle(id: string, on: boolean) {
  level.checked.value = on
    ? [...level.checked.value, id]
    : level.checked.value.filter((other) => other !== id)
}

/**
 * An action has been carried out: its ticks go, but for what it failed on.
 * A tree's pick is where it stands rather than a tick, and stays.
 */
function settleTicks(outcome: ActionOutcome) {
  if (!asTree.value) level.checked.value = ticksAfter(level.checked.value, outcome)
}

function untick() {
  if (!asTree.value) level.checked.value = []
}

/** Open what an action read, walking the source's own path to it (D21). */
async function openRead(nodeId: string) {
  try {
    const path = await loadPath(props.connectorId, nodeId)
    const last = path[path.length - 1]
    if (last !== undefined) onOpen(toListNodes([last])[0]!)
  } catch (cause) {
    toast.error(messageOf(cause, t("workspace.catalog.open_failed", { name: nodeId })))
  }
}

async function afterAction(outcome: ActionOutcome) {
  for (const replacement of replacementsOf(outcome)) {
    level.replaceNode(replacement)
    workspace.replaceNode(props.connectorId, replacement)
  }
  settleTicks(outcome)
  const opened = openedBy(outcome)
  if (opened !== undefined) void openRead(opened)
  const branches = reloadedBy(outcome)
  if (branches.length > 0) ownChangeAt = changes.announce(props.connectorId)
  if (asTree.value) {
    // A tree has one reading rather than a level: which branches changed is
    // still the server's answer, and re-reading the whole of a bounded
    // catalog is cheaper than keeping a map of what is open in step with it.
    //
    // The level goes first even though nothing of it is drawn as a list. It
    // is what forgets the branches — a loader answering from a fresh cache
    // would hand back exactly what was asked to be replaced — and it is also
    // what re-reads the groupings, so a database that has just gained its
    // first key stops saying it is empty.
    if (branches.length > 0) {
      await level.reloadMany(branches)
      await tree.value?.reload()
    }
    void tree.value?.mark(madeBy(outcome))
    return
  }
  if (branches.length > 0) await level.reloadMany(branches)
  markMade(madeBy(outcome))
}

/**
 * Point at what an action made, once the level it landed on has been read
 * again: marked before, the outline would fall on rows not drawn yet (D536).
 * Only on the rows this level draws; nothing walks, searches or clears a
 * filter to show the rest.
 */
function markMade(made: string[]) {
  const marked = markableOf(made, level.items.value.map((node) => node.id))
  if (marked !== null) showRevealed(marked)
}
</script>

<template>
  <div
    class="catalog-panel"
    data-testid="catalog-panel"
    :data-connector-id="connectorId"
  >
    <div class="catalog-panel__head">
      <div class="catalog-panel__bar">
        <!-- Where we are, on the same line as the menu, not a stack of
             lines. Starting at a home button rather than at the name of the
             connection — the name is on the tab above, and what the first step
             of a path means is "back to the top". Whether it is drawn at all
             follows from what the level holds and never from the type of the
             source: see `showsPath` in `nodes.ts`. -->
        <div
          v-if="showPath && !asTree"
          class="catalog-panel__crumbs"
          data-testid="catalog-path"
        >
          <AppIconButton
            :icon="appIcons.home"
            :tooltip="t('workspace.catalog.top')"
            :disable="level.path.value.length < 2"
            data-testid="catalog-home"
            @click="level.goTo(0)"
          />
          <!-- The trail scrolls and the home button does not: a path deep
               enough to run out of the column must not carry away the one
               step that always gets back. -->
          <div class="catalog-panel__trail">
            <template
              v-for="(crumb, index) in level.path.value.slice(1)"
              :key="index"
            >
              <q-icon
                name="chevron_right"
                size="var(--dp-icon-sm)"
                class="catalog-panel__chevron"
              />
              <span
                class="catalog-panel__crumb"
                :class="{ 'catalog-panel__crumb--last': index === level.path.value.length - 2 }"
                role="button"
                tabindex="0"
                @click="level.goTo(index + 1)"
                @keydown.enter="level.goTo(index + 1)"
              >{{ crumb.label }}</span>
            </template>
          </div>
          <!-- Outside the trail, like the home button and for the same
               reason: a path deep enough to scroll must not carry away the
               one control that takes it somewhere. -->
          <AppCopyButton
            v-if="pathIsCopyable"
            class="catalog-panel__copy-path"
            compact
            :tooltip="t('workspace.catalog.copy_path')"
            data-testid="catalog-copy-path"
            @click="copyPath"
          />
        </div>

        <!-- Beside the path and not under it. The line answers one question —
             where we are inside this source — and the answer takes the shape
             the level's own nodes give it: a path for a directory, a set of
             groupings for a database. Which of the two shows follows from the
             nodes, never from the type of the source. -->
        <!-- Named inside the field while nothing is picked, never beside it:
             a narrow column wrapped the name onto two lines and squeezed the
             field to an empty box. A chosen schema says its own name. -->
        <!-- The id is on a plain wrapper rather than on the field: Quasar
             forwards it onto the field's own input, which for several choices
             in a toolbar is an empty native element the summary replaces — out
             of sight and out of clicking reach. -->
        <div
          v-if="groupOptions.length"
          class="catalog-panel__groups"
          data-testid="catalog-groups"
        >
          <AppSelect
            class="catalog-panel__groups-field"
            :model-value="oneGroupOnly ? treeRoot : level.selectedGroups.value"
            :options="groupOptions"
            :label="groupsLabel"
            :placeholder="groupsLabel"
            label-hidden
            :summary-noun="groupsLabel"
            :multiple="!oneGroupOnly"
            compact
            framed
            @update:model-value="pickGroups"
          />
        </div>

        <!-- A tree has no path and, without groupings, nothing else for this
             line to say; it still says where we are, so the line keeps its
             shape rather than leaving a hole before the commands. -->
        <div
          v-if="answered && !showsLocation"
          class="catalog-panel__crumbs catalog-panel__place"
          data-testid="catalog-place"
        >
          <q-icon
            :name="appIcons.accountTree"
            size="var(--dp-icon-sm)"
            class="catalog-panel__place-icon"
          />
          <span class="catalog-panel__place-text">{{ t("workspace.catalog.whole_tree") }}</span>
        </div>

        <!-- The commands in groups with a line between two, as the grid's are:
             this tab, a second catalog beside it, and the menu of what can be
             done last, where a row of commands usually keeps it. A group draws
             the line on its left, so one that is not shown takes its line
             away; the menu draws its own, as it may have nothing to offer. -->
        <div class="catalog-panel__commands">
          <AppToolbarRule v-if="showsLocation || answered" />
          <!-- The catalog is the way to a node and not a view of one, so it
               offers no "show in catalog" of its own (D112). Its reload carries
               how old this level is — the whole level, including the groupings
               ticked into it — where the source keeps anything at all (D105). -->
          <PanelCommands
            :panel-id="panelId"
            :freshness="!asTree && keepsAnswers ? level.freshness.value : undefined"
            :cache-ttl-seconds="cacheWindow"
          />
          <template v-if="!floating">
            <AppToolbarRule class="catalog-panel__beside" />
            <AppIconButton
              class="catalog-panel__beside"
              :icon="appIcons.duplicate"
              :tooltip="t('workspace.catalog.duplicate')"
              data-testid="catalog-duplicate"
              @click="workspace.duplicateCatalog(panelId, level.currentId.value)"
            />
            <AppIconButton
              v-if="workspace.pairCatalog"
              class="catalog-panel__beside"
              :icon="appIcons.pair"
              :tooltip="pairing.tooltip"
              :disable="pairing.refused"
              data-testid="catalog-pair"
              @click="workspace.pairCatalog?.(panelId)"
            />
          </template>

          <!-- One menu, fed from wherever the selection lives: a level's ticks
               or a tree's one selected node. What an action may do to them is
               still the server's answer about those nodes. -->
          <CatalogActions
            v-if="asTree && !paired"
            :connector-id="connectorId"
            :level-id="treeLevelId"
            :level-label="picked?.label ?? groupLabel"
            :places="[treeLevelId]"
            :selected-groups="[]"
            :groupings="[]"
            :checked-ids="treeChecked.map((node) => node.id)"
            :checked-nodes="treeChecked.map((node) => ({ label: node.label, kind: node.kind, actions: node.actions }))"
            :place-label="picked && pickedIsPlace ? picked.label : groupLabel"
            :checked-label="treeChecked[0]?.label ?? ''"
            :describes-nodes="treeDescribes"
            :described-node="treeDescribed"
            :draws-nodes="drawsNodes"
            :drawable-nodes="true"
            :adapter-type="adapterType"
            @done="afterAction"
            @untick="untick"
            @source-changed="changes.announce($event)"
            @connector="workspace.createConnector"
            @details="showDetails"
            @relationships="showTreeRelationships"
            @backups="showBackups"
            @search-index="showSearchIndex"
          >
            <!-- Beside the menu: only a tree has branches to close. -->
            <template #lead>
              <AppIconButton
                :icon="appIcons.unfoldLess"
                :tooltip="t('workspace.catalog.collapse_all')"
                data-testid="catalog-collapse-all"
                @click="tree?.collapseAll()"
              />
            </template>
          </CatalogActions>
          <!-- A paired catalog has no menu, and a tree in it still closes. -->
          <template v-else-if="asTree">
            <AppToolbarRule />
            <AppIconButton
              :icon="appIcons.unfoldLess"
              :tooltip="t('workspace.catalog.collapse_all')"
              data-testid="catalog-collapse-all"
              @click="tree?.collapseAll()"
            />
          </template>
          <CatalogActions
            v-else-if="!paired"
            :connector-id="connectorId"
            :level-id="level.currentId.value"
            :level-label="levelLabel"
            :places="places"
            :selected-groups="selectedGroupNodes"
            :groupings="groupings"
            :checked-ids="level.checked.value"
            :checked-nodes="level.checkedNodes.value.map((node) => ({ label: node.label, kind: node.kind, actions: node.actions }))"
            :place-label="placeLabel"
            :checked-label="checkedLabel"
            :describes-nodes="describesNodes"
            :described-node="describedNode"
            :draws-nodes="drawsNodes"
            :drawable-nodes="drawableNodes"
            :adapter-type="adapterType"
            @done="afterAction"
            @untick="untick"
            @source-changed="changes.announce($event)"
            @connector="workspace.createConnector"
            @details="showDetails"
            @relationships="showRelationships"
            @backups="showBackups"
            @search-index="showSearchIndex"
          />
        </div>
      </div>

      <!-- On a line of its own: a filter is something a user types into, and
           typing needs the width. The same words are what a search looks for,
           so the button appears beside them rather than somewhere else with a
           field of its own (D76). -->
      <AppInput
        v-model="level.filter.value"
        class="catalog-panel__filter"
        :placeholder="canSearch ? t('workspace.catalog.filter_or_search') : t('workspace.catalog.filter')"
        compact
        clearable
        autocomplete="off"
        :aria-label="t('workspace.catalog.filter_label')"
        aria-haspopup="menu"
        :aria-controls="historyOpen ? historyId : undefined"
        data-testid="catalog-filter"
        @focus="showHistory"
        @click="showHistory"
        @blur="leaveFilter"
        @keydown.esc="historyOpen = false"
        @keydown.tab="historyOpen = false"
        @keyup.enter="runSearch"
      >
        <AppMenu
          :id="historyId"
          v-model="historyOpen"
          :items="historyItems"
          no-parent-event
          no-focus
          no-refocus
          fit
          anchor="bottom left"
          self="top left"
          data-testid="catalog-search-history"
          @mousedown.prevent
          @select="selectHistory"
          @remove="history.remove"
        />
        <!-- Beside the field rather than under it. The head of a catalog is
             one height whatever the source puts in it, and a row of its own
             for what one kind of source happens to detect moved the list
             every time somebody stepped between two connections. -->
        <template
          v-if="canRunSearch || frameworks.length"
          #after
        >
          <span
            v-if="frameworks.length"
            class="catalog-panel__frameworks"
            role="group"
            :aria-label="t('workspace.catalog.frameworks')"
            data-testid="catalog-frameworks"
          >
            <AppButton
              v-for="framework in frameworks"
              :key="framework.id"
              :label="framework.title"
              :variant="level.filter.value === framework.table_filter ? 'current' : 'quiet'"
              class="catalog-panel__framework"
              :aria-pressed="level.filter.value === framework.table_filter"
              :data-testid="`catalog-framework-${framework.id}`"
              size="sm"
              @click="filterFramework(framework)"
            >
              <AppTooltip>
                {{ level.filter.value === framework.table_filter
                  ? t('workspace.catalog.clear_table_filter')
                  : t('workspace.catalog.framework_hint') }}
              </AppTooltip>
            </AppButton>
          </span>
          <AppIconButton
            v-if="canRunSearch"
            :icon="appIcons.search"
            :tooltip="searchTooltip"
            :loading="searching"
            data-testid="catalog-search"
            @click="runSearch"
          />
        </template>
      </AppInput>
    </div>

    <!-- A level is not a query, so unlocking the key reads it again from
         here rather than with the queries that failed — or, while results
         are shown, searches again (D147). -->
    <SourceErrorBanner
      v-if="level.error.value"
      :connector-id="connectorId"
      :error-kind="level.errorKind.value"
      data-testid="catalog-error"
      @unlocked="afterUnlock"
    >
      {{ level.error.value }}
    </SourceErrorBanner>

    <!-- While this is here the list is not a level, so it says what it is
         showing and offers the way back to the folder. -->
    <div
      v-if="found"
      class="catalog-panel__found"
      data-testid="catalog-search-summary"
    >
      <q-icon
        name="search"
        size="var(--dp-icon-sm)"
      />
      <span class="catalog-panel__found-text">{{ foundText }}</span>
      <AppIconButton
        :icon="appIcons.close"
        :tooltip="asTree ? t('workspace.catalog.back_to_tree') : t('workspace.catalog.back_to_folder')"
        data-testid="catalog-search-close"
        @click="clearFound"
      />
    </div>

    <AppBanner
      v-if="found?.notice"
      tone="info"
      data-testid="catalog-search-notice"
    >
      {{ found.notice }}
    </AppBanner>

    <!-- Not before the first level has come back: the root is the grouping
         chosen last time, and a tree read from the top first would spend the
         branches the tab kept on a root it is about to leave. -->
    <KeyspaceTree
      v-if="asTree && answered"
      ref="tree"
      class="catalog-panel__body"
      :style="panelColorStyle(color)"
      :connector-id="connectorId"
      :root-id="treeRoot"
      :filter="level.filter.value"
      :found="treeFound?.matches ?? null"
      :opened="open"
      @select="picked = $event"
      @open="onOpen"
      @describes="treeDescribes = $event"
      @opened="workspace.placeCatalog(panelId, treePlace($event))"
    />
    <AppSpinner v-else-if="asTree" />

    <CatalogList
      v-else
      class="catalog-panel__body"
      :style="panelColorStyle(color)"
      :items="level.items.value"
      :checked="level.checked.value"
      :tickable="tickable"
      :no-ticks="!ticks"
      :source-icon="adapterIcon(face ?? adapterType)"
      :loading="level.loading.value || !answered"
      :show-group="level.selectedGroups.value.length > 1"
      :has-parent="level.path.value.length > 1"
      :revealed="revealedNode"
      @open="level.found.value ? openFound($event) : onOpen($event)"
      @up="level.up"
      @toggle="onToggle"
      @toggle-all="level.toggleAll($event, (node) => tickable === null || tickable.has(node.kind))"
    />

    <BackupsDialog v-model:connector="backingUp" />
  </div>
</template>

<style scoped>
.catalog-panel__found {
  display: flex;
  align-items: center;
  gap: var(--dp-space-2);
  padding: var(--dp-space-half) var(--dp-space-1) var(--dp-space-half) var(--dp-space-2);
  font-size: var(--dp-font-size-xs);
  color: var(--dp-text-muted);
  border-bottom: 1px solid var(--dp-border-faint);
  flex: none;
}
.catalog-panel__found-text {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

/* The panel is a box of the height the section gave it: the head stays and
   only the list moves. See the spec, S10. */
.catalog-panel {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-height: 0;
}
.catalog-panel__head {
  flex: none;
  padding: var(--dp-space-1);
}
.catalog-panel__filter :deep(.q-field__control) {
  box-shadow: inset 0 -1px 0 var(--dp-border-strong);
}
.catalog-panel__filter:focus-within :deep(.q-field__control) {
  box-shadow: inset 0 -2px 0 var(--dp-focus-border);
}
/* A row beside the filter, not under it: no wrapping and no padding of its
   own, so what a source detects costs the head no height. */
.catalog-panel__frameworks {
  display: flex;
  align-items: center;
  gap: var(--dp-space-1);
}
/* A chip, as a schema beside a row is: the filter it turns on is a fact about
   the list, and a button of the chrome's size stood as the loudest thing in
   the head (D187). */
.catalog-panel__framework {
  min-height: var(--dp-control-height-compact);
  padding: 0 var(--dp-space-1);
  border: 1px solid var(--dp-border);
  font-size: var(--dp-font-size-xs);
  font-weight: 400;
}
/* One line of one height, whatever the source puts in it.
   A button and the menu are 32px, a field is 40, and a source with no
   groupings puts neither — so the height is stated here rather than left to
   be whatever the tallest thing in it happens to be. Moving between two
   connections must not move the list under them, and a rule about the panel
   is the only kind that a source type added later cannot break: what it
   brings centres in this line instead of setting it. */
.catalog-panel__bar {
  display: flex;
  align-items: center;
  gap: var(--dp-space-1);
  height: var(--dp-toolbar-height);
  container: catalog-bar / inline-size;
}
.catalog-panel__crumbs {
  display: flex;
  align-items: center;
  gap: var(--dp-space-half);
  flex: 1;
  min-width: 0;
  border-radius: var(--dp-radius-pill);
  background: var(--dp-hover);
  font-size: var(--dp-font-size-sm);
}
/* Takes what the line has left, and gives it back rather than pushing the
   menu off the end: the choice of schemas is a list of names, and a long one
   must not cost the column its only menu. */
.catalog-panel__groups {
  flex: 1;
  min-width: 96px;
}
/* A narrow column keeps the choice of schemas readable and gives up the two
   commands that open another catalog beside this one, which a narrow column
   has no room for anyway: at 276px the choice had shrunk to its arrow, the
   commands taking 227px of the line. The bar is the column without the head
   padding, and the default column leaves it just above 280px — so the line
   hides below that, not at the default width. */
@container catalog-bar (max-width: 280px) {
  .catalog-panel__beside {
    display: none;
  }
}
/* A tree's commands leave its place too little for words, which squeezed to a
   letter say less than the icon alone. */
@container catalog-bar (max-width: 380px) {
  .catalog-panel__place {
    flex: none;
  }
  .catalog-panel__place-text {
    display: none;
  }
}
/* Narrower still — the catalog at 1024 pixels of screen — the choice gives up
   width before the menu is pushed past the edge: at 96px it put ⋮ outside
   the column (D187). */
@container catalog-bar (max-width: 240px) {
  .catalog-panel__groups {
    min-width: 64px;
  }
}
/* The field fills its wrapper, whose test id the scenarios click: the click
   lands on the visible field and opens its menu. */
.catalog-panel__groups-field {
  width: 100%;
}
/* The commands keep to the end of the line whether or not there is a path
   to push them there. */
.catalog-panel__commands {
  display: flex;
  align-items: center;
  align-self: stretch;
  gap: var(--dp-space-1);
  flex: none;
  margin-inline-start: auto;
}
/* The row already gaps its children, so the line stands on that gap rather
   than keeping margins of its own: two lines with margins cost the choice of
   schemas its room in a narrow column. */
.catalog-panel__commands .app-toolbar-rule {
  margin-inline: 0;
}
.catalog-panel__trail {
  display: flex;
  align-items: center;
  gap: var(--dp-space-half);
  flex: 1;
  min-width: 0;
  overflow-x: auto;
  white-space: nowrap;
  /* No bar: it would be thicker than the line it sits in. The path is
     scrolled by wheel or touch, and every step of it is also a click. */
  scrollbar-width: none;
}
.catalog-panel__trail::-webkit-scrollbar {
  display: none;
}
.catalog-panel__crumb,
.catalog-panel__chevron,
.catalog-panel__copy-path {
  flex: none;
}
/* Reserve the button's place so revealing it never shifts the path. Focusing
   a breadcrumb also reveals it before the keyboard reaches the button. */
.catalog-panel__copy-path {
  margin-inline-end: var(--dp-space-1);
  visibility: hidden;
}
.catalog-panel__crumbs:hover .catalog-panel__copy-path,
.catalog-panel__crumbs:focus-within .catalog-panel__copy-path {
  visibility: visible;
}
.catalog-panel__crumb {
  cursor: pointer;
  padding: var(--dp-space-half) var(--dp-space-half);
  color: var(--dp-link);
}
.catalog-panel__crumb--last {
  cursor: default;
  font-weight: 500;
  color: var(--dp-text);
}
.catalog-panel__place {
  min-height: var(--dp-control-height);
  padding: 0 var(--dp-space-2);
  gap: var(--dp-space-1);
  color: var(--dp-text-muted);
}
.catalog-panel__place-icon {
  color: var(--dp-text-faint);
}
.catalog-panel__place-text {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.catalog-panel__chevron {
  color: var(--dp-text-faint);
}
.catalog-panel__body {
  flex: 1;
  min-height: 0;
}
</style>
