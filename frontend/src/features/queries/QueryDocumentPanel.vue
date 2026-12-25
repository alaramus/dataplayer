<script setup lang="ts">
import { appIcons } from "@/shared/ui"
import { computed, onBeforeUnmount, onMounted, ref, shallowRef, useTemplateRef, watch } from "vue"

import type { ExplainResult, PreparedScript, QueryMetadata, StatementPublic } from "@/client"
import { connectorNameOf, useConnectors } from "@/features/connectors/api"
import CodeEditor from "@/features/content/CodeEditor.vue"
import { MAX_EDITOR_FONT_SIZE, MIN_EDITOR_FONT_SIZE } from "@/features/content/editorFontSize"
import { useEditorFontSize } from "@/features/content/useEditorFontSize"
import {
  useCreateQueryDocument,
  useQueryDocument,
  useSaveQueryDocument,
} from "@/features/queries/api"
import {
  bindingsOf,
  elapsed,
  parameterForm,
  ready,
  targetFor,
  unreadable,
  toRemember,
  wholeDocument,
} from "@/features/queries/console"
import type { ParameterEntry, RunTarget } from "@/features/queries/console"
import {
  changed,
  clearDraft,
  clearShadow,
  copyTitle,
  draftOf,
  emptyDraft,
  keepMine,
  readDraft,
  readShadow,
  recoverable,
  saveFor,
  writeDraft,
  writeShadow,
} from "@/features/queries/draft"
import type { DraftState, SaveState } from "@/features/queries/draft"
import ExplainView from "@/features/queries/ExplainView.vue"
import { takeFilling } from "@/features/queries/filling"
import ParameterForm from "@/features/queries/ParameterForm.vue"
import TransactionBar from "@/features/queries/TransactionBar.vue"
import RunOutcome from "@/features/queries/RunOutcome.vue"
import {
  marks,
  metadataStatus,
  parameterPrefix,
  relationsInUse,
  schemasInUse,
  suggestions,
} from "@/features/queries/intelligence"
import {
  useCancelRun,
  useEndTransaction,
  useExplainQuery,
  useFormatQuery,
  useOpenTransaction,
  useEstimateRun,
  useRehearseChange,
  useSchemaInvalidation,
  useTransaction,
  usePrepareQuery,
  useQueryMetadata,
  useQueryProfile,
  useRun,
  useStartRun,
} from "@/features/queries/runs"
import {
  blockedReason,
  needsRehearsal,
  rehearsalReport,
  cannotBeTriedOut,
} from "@/features/queries/structure"
import PanelCommands from "@/features/workspace/PanelCommands.vue"
import DictateButton from "@/features/speech/DictateButton.vue"
import ReadAloudButton from "@/features/speech/ReadAloudButton.vue"
import { useDictation } from "@/features/speech/dictation"
import TranslateButton from "@/features/translate/TranslateButton.vue"
import { useClosable } from "@/features/workspace/closable"
import { useWorkspaceActions } from "@/features/workspace/state"
import { messageOf, statusOf } from "@/shared/api/errors"
import { t } from "@/shared/i18n"
import type { MessageKey } from "@/shared/i18n"
import { useServerLeaveGuard } from "@/shared/servers/leaving"
import {
  AppBanner,
  AppButton,
  AppIconButton,
  AppInput,
  AppSpinner,
  AppToolbarRule,
  AppTooltip,
  useConfirm,
  useToast,
  useTrackedWork,
} from "@/shared/ui"
import { newId } from "@/shared/ids"

/**
 * One console: a document above, what it produced below (D65).
 *
 * Run follows the convention without importing an IDE shell. Ctrl+Enter runs
 * the selection or the statement under the caret and never falls back to the
 * whole document; Ctrl+Shift+Enter is the deliberately different command that
 * runs all of it. Where the statements are is the source's answer rather than
 * this screen's — the browser does not split SQL (D62).
 */

/**
 * A console is opened outside the library and put into it on request.
 *
 * `documentId` once somebody has pressed Remember, `draftId` until then. The
 * text of an unremembered one lives in this browser tab and nowhere else, so
 * opening a console — from the plus, from a table, from a run in the history —
 * writes nothing anybody has to tidy up afterwards (D65).
 */
const props = defineProps<{
  panelId: string
  documentId?: string
  draftId?: string
  connectorId?: string
  connectorName?: string | null
}>()

const workspace = useWorkspaceActions()
const toast = useToast()
const confirm = useConfirm()
const document = useQueryDocument(computed(() => props.documentId ?? null))
const save = useSaveQueryDocument()
const create = useCreateQueryDocument()
const prepare = usePrepareQuery()
const startRun = useStartRun()
const cancelRun = useCancelRun()
const formatting = useFormatQuery()
const explaining = useExplainQuery()
const openTransaction = useOpenTransaction()
const endTransaction = useEndTransaction()
const rehearse = useRehearseChange()
const estimate = useEstimateRun()
const forgetStale = useSchemaInvalidation()

/** How long typing has to stop before a save is worth spending a revision on. */
const AUTOSAVE_PAUSE = 800
/** And before asking the source where the statements are. */
const PREPARE_PAUSE = 400

const draft = ref<DraftState>({ body: "", title: null, wrap: false, split: 0.6 })
const state = ref<SaveState>("saved")
const shadowOffer = ref<{ body: string; title: string | null } | null>(null)
const failure = ref("")
const selection = ref({ from: 0, to: 0 })
const script = ref<PreparedScript | null>(null)
const parameters = ref<ParameterEntry[]>([])
const runId = ref<string | null>(null)
const keptRunId = ref<string | null>(null)
const pinned = ref(false)
const startedAt = ref(0)
const now = ref(0)
const plan = ref<ExplainResult | null>(null)
/**
 * Whether statements run in a manually held transaction. Permissions are
 * resolved from the connection on every request, not chosen by this editor.
 */
const manualTransaction = ref(false)
const transactionId = ref<string | null>(null)
const frame = useTemplateRef<HTMLElement>("frame")
/** The editor itself, which is where words spoken go (D138). */
const code = useTemplateRef<InstanceType<typeof CodeEditor>>("code")
const dictation = useDictation((heard) => code.value?.writeSpeech(heard))
/** The selection CodeMirror holds, for the translate button (D556). */
function selectedText(): string {
  return code.value?.selectedText?.() ?? ""
}

/** The same selection, as this panel already tracks it for formatting. */
const selected = computed(() => {
  const text = draft.value.body
  const from = Math.min(selection.value.from, text.length)
  const to = Math.min(selection.value.to, text.length)
  return from <= to ? text.slice(from, to) : ""
})
/** The reader's text size, the file editor's own (D48): one choice for all. */
const { editorFontSize, largerText, smallerText } = useEditorFontSize()

let pending: ReturnType<typeof setTimeout> | null = null
let preparing: ReturnType<typeof setTimeout> | null = null
// The text the statements below were found in. Run compares against it rather
// than trusting whatever the last debounced answer happened to be: pressing
// Run a moment after typing must not run yesterday's parse.
let preparedFor: string | null = null
let ticking: ReturnType<typeof setInterval> | null = null
let loadedId = ""

const server = computed(() => document.data.value)
/** Whether this console is in the library at all. */
const remembered = computed(() => props.documentId !== undefined)
useServerLeaveGuard(async () => {
  if (save.isPending.value || create.isPending.value) {
    toast.info(t("queries.console.wait_for_save"))
    return false
  }
  if (!remembered.value && props.draftId !== undefined) {
    writeDraft(props.draftId, draft.value)
    const stored = readDraft(props.draftId)
    if (stored?.body === draft.value.body && stored.title === draft.value.title) return true
    return await confirm({
      title: t("queries.console.leave_draft_title"),
      message: t("queries.console.leave_draft_message"),
      confirmLabel: t("queries.console.discard_draft"),
      danger: true,
    })
  }
  if (["saved", "unremembered"].includes(state.value)) return true
  // A shadow cannot promise recovery after a remote revision changes. Ask
  // explicitly instead of silently treating it as a durable saved document.
  return await confirm({
    title: t("queries.console.leave_unsaved_title"),
    message: t("queries.console.leave_unsaved_message"),
    confirmLabel: t("queries.console.switch_anyway"),
    danger: true,
  })
})
const connectorId = computed(
  () => server.value === undefined ? props.connectorId ?? null : server.value.connector_id
)
const profile = useQueryProfile(connectorId)
// The source says what its text is: MongoDB is written in the shell's syntax,
// which highlights as JavaScript (D296).
const editorLanguage = computed(() => profile.data.value?.editor_language ?? "sql")
const transaction = useTransaction(transactionId)
/**
 * What this connection holds, asked for progressively (D65).
 *
 * The schemas of the context first; the columns of a relation once the text
 * names one. Nothing here reads a database to fill a dropdown.
 */
const metadata = useQueryMetadata(connectorId, () => ({
  search_path: [
    ...(server.value?.search_path ?? []),
    ...schemasInUse(script.value),
  ].slice(0, 32),
  relations: relationsInUse(script.value).slice(0, 50),
}))
const offered = computed(() =>
  suggestions(
    metadata.data.value,
    script.value,
    parameterPrefix(profile.data.value?.parameter_syntax)
  )
)
/**
 * The last answer the connection gave about what it holds, kept while the next
 * one is on its way.
 *
 * Naming another relation starts a request of its own (D65), and that request
 * has no answer yet while the previous one still does. Saying the connection is
 * being read again on every pause in typing moved the row that note sits in; it
 * is now said only before the first answer, when there is nothing to keep.
 */
const known = shallowRef<{ connector: string; metadata: QueryMetadata } | null>(null)
watch(
  [connectorId, () => metadata.data.value] as const,
  ([connector, answer]) => {
    if (connector !== null && answer !== undefined) {
      known.value = { connector, metadata: answer }
    }
  },
  { immediate: true }
)
const knowledge = computed(() => {
  const kept = known.value
  if (connectorId.value === null) return ""
  const waiting =
    profile.data.value?.supports_metadata !== false && !metadata.isError.value
  return metadataStatus(
    kept?.connector === connectorId.value ? kept.metadata : undefined,
    waiting
  )
})
const run = useRun(runId)
const kept = useRun(keptRunId)
/**
 * What this console's connection is called now, not when it opened. The list
 * is asked first; the label the document carries is the fallback.
 *
 * Under confirmation this is the word a person types back, and the server
 * compares it with the name the connection has now (D66). A document that has
 * arrived answers on its own, null included: null states that the context is
 * gone (D63), and the name the tab opened with must not put a deleted
 * connection back on screen.
 */
const connectors = useConnectors()
const connection = computed(() =>
  connectors.data.value?.data.find((item) => item.id === connectorId.value)
)
/** Whether the source runs a change on its own, committed as it runs. */
const supportsWrites = computed(() => profile.data.value?.statement_modes.includes("auto_commit") ?? true)
/** Whether this connection lets this person change anything at all. */
const connectionWritable = computed(() =>
  connection.value !== undefined &&
  connection.value.execution_policy !== "read_only" &&
  connection.value.access !== "read"
)
const canUseTransaction = computed(() =>
  profile.data.value?.statement_modes.includes("manual") === true && connectionWritable.value
)
/**
 * Whether a change on screen would run as a change rather than as a read:
 * Run's own mode, with what the connection allows. The server stays the
 * authority — a finer grant is still its refusal at Run — but the editor
 * stops warning about what would not happen.
 */
const canWriteChanges = computed(
  () => manualTransaction.value || (supportsWrites.value && connectionWritable.value)
)
const editorMarks = computed(() =>
  marks(
    script.value,
    metadata.data.value,
    canWriteChanges.value,
    profile.data.value?.runs_unclassified === true
  )
)
const connectorLabel = computed(() => {
  const listed = connectorNameOf(connectors.data.value, connectorId.value)
  if (listed !== null) return listed
  const loaded = server.value
  return loaded === undefined ? props.connectorName ?? null : loaded.connector_label
})
const searchPath = computed(() => server.value?.search_path ?? [])
/** The text this console was opened before is still on its way (D537). */
const filling = ref(false)
const fillFailure = ref("")
const error = computed(() =>
  document.isError.value
    ? messageOf(document.error.value, t("queries.console.open_failed"))
    : fillFailure.value
)
/**
 * Only states needing attention appear beside the editor commands: dirty
 * and saving are the ordinary autosave cycle, and saying them would flash
 * on every edit.
 */
const STATE_LABELS: Record<SaveState, MessageKey | null> = {
  unremembered: null,
  saved: null,
  dirty: null,
  saving: null,
  conflict: "queries.console.state.conflict",
  unsynchronised: "queries.console.state.unsynchronised",
}
const stateLabel = computed(() => {
  const key = STATE_LABELS[state.value]
  return key === null ? "" : t(key)
})

const runnable = computed(
  () => connectorId.value !== null && profile.data.value !== undefined
)
const going = computed(() =>
  ["accepted", "running", "cancelling"].includes(run.data.value?.status ?? "")
)
const canRun = computed(
  () =>
    runnable.value &&
    !going.value &&
    ready(parameters.value)
)
/**
 * What the result area shows.
 *
 * While a run is going the one before it stays readable; a pinned result
 * stays whatever happens next (D65). Only the pinned one is labelled
 * previous: in flight, the label would flash on every fast run.
 */
const shown = computed(() => {
  if (pinned.value && kept.data.value !== undefined) return kept.data.value
  if (going.value && kept.data.value !== undefined) return kept.data.value
  return run.data.value
})
const showingPrevious = computed(
  () => shown.value !== undefined && shown.value.id !== run.data.value?.id
)
const running = computed(() =>
  going.value ? elapsed(Math.max(0, now.value - startedAt.value)) : ""
)

/**
 * The bar answers as soon as a run does, not at the next poll.
 *
 * The transaction is asked every five seconds because it also expires without
 * anybody touching it. But a run that has just finished is a change this
 * screen already knows about, and a commit preview still saying "0 changing
 * statements" under a statement that has visibly succeeded is the one moment
 * it must not be behind (D66).
 */
watch(going, async (now, before) => {
  if (before && !now && transactionId.value !== null) await transaction.refetch()
})

/**
 * What a finished run changed about the source stops being cached (D66).
 *
 * Only what the source itself issued, and only once: an auto-commit run's
 * effect arrives with the run because it committed with it, while a manual
 * run has nothing to issue until somebody commits the transaction.
 */
watch(
  () => run.data.value?.effect,
  async (effect) => {
    const connector = connectorId.value
    if (effect === null || effect === undefined || connector === null) return
    await forgetStale(connector, effect)
  }
)

/**
 * An open transaction is not left behind by closing the tab (D66).
 *
 * Two ways out rather than three: keeping it open, or rolling it back and
 * going. Committing is deliberately not offered here — a commit is a decision
 * made while looking at what it would commit, which is the bar above the
 * editor, and the tab closing is not where somebody decides that.
 */
useClosable(props.panelId, async () => {
  if (transactionId.value === null) return true
  const leaving = await confirm({
    title: t("queries.console.close_title"),
    message: t("queries.console.close_message"),
    confirmLabel: t("queries.console.roll_back_and_close"),
    cancelLabel: t("queries.console.keep_open"),
    danger: true,
  })
  if (!leaving) return false
  await endTheTransaction(false)
  return transactionId.value === null
})

/**
 * Fill the editor from the server, once per document.
 *
 * Once, and not on every answer: this panel is the writer of its own
 * document, so a later answer — including the one its own save produced — must
 * not replace text somebody is in the middle of typing.
 */
watch(
  server,
  (loaded) => {
    if (loaded === undefined || loaded.id === loadedId) return
    workspace.renameQueryDocument(loaded.id, loaded.title, loaded.connector_id)
    loadedId = loaded.id
    draft.value = draftOf(loaded)
    state.value = "saved"
    const shadow = readShadow(loaded.id)
    shadowOffer.value = recoverable(shadow, loaded)
      ? { body: shadow?.body ?? "", title: shadow?.title ?? null }
      : null
    if (shadow !== null && shadowOffer.value === null) clearShadow(loaded.id)
    schedulePrepare()
  },
  { immediate: true }
)

/**
 * A console nobody has kept fills itself from this browser tab.
 *
 * Whatever opened it — the plus, a table, a run in the history — left the text
 * there under this panel's draft id. A reload finds it again; a new browser
 * tab does not, and shows an empty console rather than somebody else's text.
 */
onMounted(() => {
  const draftId = props.draftId
  if (draftId === undefined || remembered.value) return
  draft.value = readDraft(draftId) ?? emptyDraft()
  state.value = "unremembered"
  const coming = takeFilling(draftId)
  if (coming !== undefined) void fill(coming)
  else schedulePrepare()
})

/** Opened before its text arrived (D537): waits in place, then takes it. */
async function fill(coming: NonNullable<ReturnType<typeof takeFilling>>): Promise<void> {
  filling.value = true
  try {
    const text = await coming.text
    draft.value = { ...draft.value, body: text }
  } catch (cause) {
    fillFailure.value = messageOf(cause, coming.failed)
  } finally {
    filling.value = false
    schedulePrepare()
  }
}

watch(
  draft,
  () => {
    const draftId = props.draftId
    if (!remembered.value) {
      // Nothing is sent anywhere: this one is not in the library, and the tab
      // is the only thing holding it.
      if (draftId !== undefined) writeDraft(draftId, draft.value)
      return
    }
    const loaded = server.value
    if (loaded === undefined || state.value === "conflict") return
    if (!changed(loaded, draft.value)) {
      if (state.value === "dirty") state.value = "saved"
      return
    }
    state.value = "dirty"
    schedule()
  },
  { deep: true }
)

watch(
  () => draft.value.body,
  () => schedulePrepare()
)

// The form follows what the source found, keeping whatever is already filled
// in and whatever the document remembers.
watch([script, server] as const, ([found, loaded]) => {
  parameters.value = parameterForm(
    found?.parameters ?? [],
    loaded?.parameters ?? {},
    parameters.value
  )
})

function schedule() {
  if (pending !== null) clearTimeout(pending)
  pending = setTimeout(() => {
    pending = null
    void autosave()
  }, AUTOSAVE_PAUSE)
}

function schedulePrepare() {
  if (preparing !== null) clearTimeout(preparing)
  preparing = setTimeout(() => {
    preparing = null
    void askWhereStatementsAre()
  }, PREPARE_PAUSE)
}

async function askWhereStatementsAre() {
  const connector = connectorId.value
  const text = draft.value.body
  if (connector === null || text.trim() === "") {
    script.value = null
    preparedFor = null
    return
  }
  try {
    script.value = await prepare.mutateAsync({ connector_id: connector, text })
    preparedFor = text
  } catch {
    // Nothing is said: a source that cannot be asked right now is a Run that
    // will say so when it is pressed, not a red mark while somebody types.
    script.value = null
    preparedFor = null
  }
}

/** The statements in what is on screen now, asking again if that has moved. */
async function currentScript(): Promise<PreparedScript | null> {
  if (script.value === null || preparedFor !== draft.value.body) {
    await askWhereStatementsAre()
  }
  return script.value
}

async function autosave() {
  const loaded = server.value
  if (loaded === undefined) return
  const update = saveFor(loaded, draft.value)
  if (update === null) return
  state.value = "saving"
  failure.value = ""
  try {
    const saved = await save.mutateAsync({ documentId: loaded.id, body: update })
    clearShadow(saved.id)
    // Somebody may have typed while the request was in flight; the state says
    // what is true now rather than what was true when it was sent.
    state.value = changed(saved, draft.value) ? "dirty" : "saved"
    if (state.value === "dirty") schedule()
    if (saved.title !== loaded.title) {
      workspace.renameQueryDocument(saved.id, saved.title)
    }
  } catch (cause) {
    if (statusOf(cause) === 409) {
      state.value = "conflict"
      await document.refetch()
      return
    }
    // The server could not be reached. The text stays on screen, is marked as
    // unsynchronised and is kept in this tab so a reload does not lose it.
    state.value = "unsynchronised"
    failure.value = messageOf(cause, t("queries.console.save_failed"))
    writeShadow({
      documentId: loaded.id,
      revision: loaded.revision,
      body: draft.value.body,
      title: draft.value.title,
    })
  }
}

/** Run what Ctrl+Enter means: the selection, or the statement under the caret. */
/**
 * A run asks the server several things before it starts — where the
 * statements are, what they cost — and from Ctrl+Enter there is no button
 * pressed to say so. Run says it for both ways in (D537).
 */
const launchHere = useTrackedWork()
const launchAll = useTrackedWork()
function runFromKeys(): Promise<void> {
  return launchHere.track(runHere())
}
function runScriptFromKeys(): Promise<void> {
  return launchAll.track(runEverything())
}

async function runHere() {
  const current = await currentScript()
  if (current === null) return
  await go(targetFor(current, draft.value.body, selection.value))
}

/** Run the document, said explicitly. */
async function runEverything() {
  const current = await currentScript()
  if (current === null) return
  await go(wholeDocument(current, draft.value.body))
}

/**
 * The source's answer for exactly the text being run, which may have another
 * class than the rest of the document; a fragment it does not read as a
 * statement gives way to the statement around it (D65).
 */
async function settle(
  target: RunTarget,
  connector: string
): Promise<{ target: RunTarget; script: PreparedScript } | null> {
  try {
    const script = await prepare.mutateAsync({ connector_id: connector, text: target.text })
    if (target.enclosing === undefined || !unreadable(script)) return { target, script }
    return await settle(target.enclosing, connector)
  } catch (cause) {
    toast.error(messageOf(cause, t("queries.console.prepare_failed")))
    return null
  }
}

async function go(target: RunTarget | null) {
  const loaded = server.value
  const connector = connectorId.value
  // A run needs a connection and a statement, not a document: what ran is
  // recorded by the run itself, so a console nobody has kept runs and appears
  // in the history exactly like one they have (D63).
  if (target === null || connector === null) return
  if (!ready(parameters.value)) {
    toast.info(t("queries.console.fill_parameters"))
    return
  }
  const settled = await settle(target, connector)
  if (settled === null) return
  target = settled.target
  const selectedScript = settled.script
  const statements = selectedScript.statements
  const unclassified = statements.some((one) => one.kind === "unknown")
  // Asking to confirm what the source will refuse anyway would be a question
  // with one answer (D383).
  if (unclassified && profile.data.value?.runs_unclassified !== true) {
    toast.error(t("queries.marks.unreadable"))
    return
  }
  // What the run would cost, where the source charges by the byte (D484):
  // refused here above its ceiling, and asked about in the one question below.
  let spendBytes: number | null = null
  let costQuestion = ""
  if (profile.data.value?.supports_cost_estimate === true) {
    try {
      const cost = await estimate.mutateAsync({
        connectorId: connector,
        body: { text: target.text, parameters: bindingsOf(parameters.value) },
      })
      if (cost.refusal) {
        toast.error(cost.refusal)
        return
      }
      if (cost.question) {
        costQuestion = cost.question
        spendBytes = cost.bytes
      }
    } catch (cause) {
      toast.error(messageOf(cause, t("queries.console.estimate_failed")))
      return
    }
  }
  const mutating = statements.some((one) => one.changes)
  const risky = mutating && (statements.length > 1 || statements.some((one) => one.kind === "ddl" || one.risk === "high"))
  const policyConfirm = mutating && supportsWrites.value && (connection.value?.execution_policy ?? "confirm_writes") === "confirm_writes"
  const mode = manualTransaction.value ? "manual" : mutating && supportsWrites.value ? "auto_commit" : "read"
  // The connection's confirmation policy and dangerous changes ask at Run,
  // not through an independent permission switch in the editor (D160).
  if ((risky && supportsWrites.value) || policyConfirm) {
    const triable = profile.data.value?.supports_rehearsal === true
    const rehearsed = risky && triable && needsRehearsal(selectedScript) ? await tryItOut(target) : null
    if (rehearsed === "blocked") return
    const tried =
      rehearsed === null || rehearsed === ""
        ? ""
        : `\n\n${t("queries.console.tried_out")}\n${rehearsed}`
    const untried =
      risky && cannotBeTriedOut(selectedScript, profile.data.value?.supports_rehearsal)
        ? `\n\n${t("queries.console.not_tried")}`
        : ""
    const unread = unclassified ? `\n\n${t("queries.console.unclassified_note")}` : ""
    const accepted = await confirm({
      title: risky ? t("queries.console.risky_title") : t("queries.console.write_title"),
      message:
        (connectorLabel.value === null
          ? t("queries.console.changes_source")
          : t("queries.console.changes_named", { name: connectorLabel.value })) +
        " " +
        (mode === "manual"
          ? t("queries.console.manual_note")
          : t("queries.console.auto_note")) +
        tried +
        untried +
        unread +
        (costQuestion ? `\n\n${costQuestion}` : ""),
      confirmLabel: t("queries.console.run_it"),
      danger: true,
    })
    if (!accepted) return
  } else if (costQuestion) {
    const accepted = await confirm({
      title: t("queries.console.cost_title"),
      message: costQuestion,
      confirmLabel: t("queries.console.run_it"),
    })
    if (!accepted) return
  }
  // A transaction is opened when the first statement needs one, not when the
  // mode is chosen: an empty transaction would hold a connection for nothing.
  if (mode === "manual" && transactionId.value === null) {
    try {
      const opened = await openTransaction.mutateAsync({
        connector_id: connector,
        document_id: loaded?.id ?? null,
      })
      transactionId.value = opened.id
    } catch (cause) {
      toast.error(messageOf(cause, t("queries.console.open_transaction_failed")))
      return
    }
  }
  // What is on screen now becomes what stays on screen while the next runs.
  if (run.data.value !== undefined && !pinned.value) keptRunId.value = run.data.value.id
  try {
    const started = await startRun.mutateAsync({
      run_id: newId(),
      connector_id: connector,
      document_id: loaded?.id ?? null,
      document_revision: loaded?.revision ?? null,
      text: target.text,
      range_start: target.start,
      range_end: target.end,
      scope: target.scope,
      mode,
      transaction_id: mode === "manual" ? transactionId.value : null,
      confirm_write: policyConfirm,
      confirm_high_risk: risky,
      spend_bytes: spendBytes,
      parameters: bindingsOf(parameters.value),
    })
    plan.value = null
    runId.value = started.id
    startedAt.value = Date.now()
    now.value = Date.now()
    await rememberValues()
  } catch (cause) {
    toast.error(messageOf(cause, t("queries.console.not_run")))
  }
}

/** Keep the values whose row says to keep them, and never a secret one. */
async function rememberValues() {
  const loaded = server.value
  if (loaded === undefined) return
  const wanted = toRemember(parameters.value)
  if (JSON.stringify(wanted) === JSON.stringify(loaded.parameters ?? {})) return
  try {
    await save.mutateAsync({
      documentId: loaded.id,
      body: { revision: loaded.revision, parameters: wanted },
    })
  } catch {
    // Remembering is a convenience; failing at it is not worth interrupting a
    // run that has already started.
  }
}

/**
 * Plan what would be run, without running it.
 *
 * The same statement Run would take — the selection, or the one under the
 * caret — because a plan of something else would answer a question nobody
 * asked (D65).
 */
async function explain() {
  const current = await currentScript()
  const loaded = server.value
  const connector = connectorId.value
  if (current === null || connector === null) return
  const asked = targetFor(current, draft.value.body, selection.value)
  if (asked === null) return
  const settled = await settle(asked, connector)
  if (settled === null) return
  const target = settled.target
  try {
    plan.value = await explaining.mutateAsync({
      connectorId: connector,
      body: {
        text: target.text,
        document_id: loaded?.id ?? null,
        parameters: bindingsOf(parameters.value),
      },
    })
  } catch (cause) {
    toast.error(messageOf(cause, t("queries.console.plan_failed")))
  }
}

/**
 * Lay the document, or just what is selected, out again.
 *
 * The source formats it, because how a dialect looks is the dialect's. One
 * replacement, so one undo takes it back, and autosave never does this on
 * anybody's behalf (D65).
 */
async function format(scope: "document" | "selection") {
  const connector = connectorId.value
  if (connector === null) return
  const selected =
    scope === "selection" && selection.value.to > selection.value.from
      ? { from: selection.value.from, to: selection.value.to }
      : null
  const text =
    selected === null
      ? draft.value.body
      : draft.value.body.slice(selected.from, selected.to)
  if (text.trim() === "") return
  try {
    const laid = await formatting.mutateAsync({ connectorId: connector, text })
    draft.value = {
      ...draft.value,
      body:
        selected === null
          ? laid.text
          : draft.value.body.slice(0, selected.from) +
            laid.text +
            draft.value.body.slice(selected.to),
    }
  } catch (cause) {
    toast.error(messageOf(cause, t("queries.console.format_failed")))
  }
}

/** End the transaction, and say what became of what it did. */
async function endTheTransaction(commit: boolean) {
  const id = transactionId.value
  const connector = connectorId.value
  if (id === null) return
  try {
    const answer = await endTransaction.mutateAsync({ transactionId: id, commit })
    transactionId.value = null
    toast.success(answer.message)
    // A commit is when what its statements changed became true, so it is when
    // what was read before them stops being an answer (D66).
    if (connector !== null) await forgetStale(connector, answer.effect)
    if (run.data.value !== undefined) await run.refetch()
  } catch (cause) {
    toast.error(messageOf(cause, t("queries.console.end_failed")))
  }
}

/**
 * Carry the change out on the source and undo it, before asking (D66).
 *
 * The answer is the source's own — which dependants a cascade would take,
 * whether the drop would be refused at all — rather than a sentence this
 * screen composed about SQL it read. A rehearsal that could not take its
 * locks stops the run: nothing was learnt, so there is nothing to agree to.
 */
async function tryItOut(target: RunTarget): Promise<string | "blocked" | null> {
  const connector = connectorId.value
  const loaded = server.value
  if (connector === null) return null
  try {
    const rehearsal = await rehearse.mutateAsync({
      connector_id: connector,
      text: target.text,
      document_id: loaded?.id ?? null,
      transaction_id: manualTransaction.value ? transactionId.value : null,
      parameters: bindingsOf(parameters.value),
    })
    const blocked = blockedReason(rehearsal)
    if (blocked !== null) {
      toast.error(blocked)
      return "blocked"
    }
    return rehearsalReport(rehearsal)
  } catch (cause) {
    // The rehearsal is what the person reads before answering, not a gate:
    // the checks that decide whether this may run are the server's, and they
    // are about to be made again by the run itself.
    toast.info(messageOf(cause, t("queries.console.try_failed")))
    return null
  }
}

async function stop() {
  const active = run.data.value
  if (active === undefined) return
  try {
    await cancelRun.mutateAsync(active.id)
  } catch (cause) {
    toast.error(messageOf(cause, t("queries.console.stop_failed")))
  }
}

/**
 * Pinning snapshots the run on screen: keptRunId is otherwise only set as a
 * run starts, so after the first run there is no kept result to pin yet.
 */
function togglePin() {
  if (!pinned.value && shown.value !== undefined) keptRunId.value = shown.value.id
  pinned.value = !pinned.value
}

function promote(statement: StatementPublic) {
  if (statement.result_id === null || statement.result_id === undefined) return
  workspace.openQueryResult({
    resultId: statement.result_id,
    connectorId: shown.value?.connector_id ?? undefined,
    title: draft.value.title ?? t("queries.console.result_title"),
  })
}

async function resolveKeepMine() {
  const remote = server.value
  if (remote === undefined) return
  state.value = "saving"
  try {
    const saved = await save.mutateAsync({
      documentId: remote.id,
      body: keepMine(remote, draft.value),
    })
    clearShadow(saved.id)
    state.value = "saved"
    workspace.renameQueryDocument(saved.id, saved.title)
  } catch (cause) {
    state.value = "conflict"
    failure.value = messageOf(cause, t("queries.console.save_failed"))
  }
}

function resolveUseRemote() {
  const remote = server.value
  if (remote === undefined) return
  draft.value = draftOf(remote)
  clearShadow(remote.id)
  state.value = "saved"
  failure.value = ""
}

/**
 * Put this console into the library, which is what the library is.
 *
 * Until this is pressed the text is in the tab and nowhere else, so nothing a
 * person opened and closed leaves a row behind. Afterwards it is an ordinary
 * document and saves itself as it is typed, which is what a thing somebody
 * asked to keep should do (D65).
 */
async function remember() {
  const connector = connectorId.value
  const draftId = props.draftId
  if (connector === null || remembered.value) return
  state.value = "saving"
  failure.value = ""
  try {
    const kept = await create.mutateAsync({
      connector_id: connector,
      title: draft.value.title,
      body: draft.value.body,
    })
    if (draftId !== undefined) clearDraft(draftId)
    // The same tab, now about a document: it keeps its place in the strip and
    // its results, and the panel is named by what it now holds.
    workspace.rememberedQuery(props.panelId, {
      documentId: kept.id,
      title: kept.title,
      connectorName: kept.connector_label,
    })
    toast.success(t("queries.console.kept"))
  } catch (cause) {
    state.value = "unremembered"
    failure.value = messageOf(cause, t("queries.console.keep_failed"))
  }
}

async function resolveSaveACopy() {
  const remote = server.value
  if (remote === undefined || remote.connector_id === null) return
  try {
    const copy = await create.mutateAsync({
      connector_id: remote.connector_id,
      title: copyTitle(draft.value.title),
      body: draft.value.body,
      search_path: remote.search_path,
    })
    clearShadow(remote.id)
    resolveUseRemote()
    workspace.openQueryDocument({
      documentId: copy.id,
      connectorId: copy.connector_id ?? undefined,
      title: copy.title,
      connectorName: copy.connector_label,
    })
    toast.success(t("queries.console.copy_kept"))
  } catch (cause) {
    toast.error(messageOf(cause, t("queries.console.copy_failed")))
  }
}

function takeShadow() {
  const offer = shadowOffer.value
  if (offer === null) return
  draft.value = { ...draft.value, body: offer.body, title: offer.title }
  shadowOffer.value = null
}

function dropShadow() {
  shadowOffer.value = null
  if (props.documentId !== undefined) clearShadow(props.documentId)
}

/** Drag the line between the two halves; where it ends up is remembered. */
function startResize(event: PointerEvent) {
  const host = frame.value
  if (host === null) return
  const box = host.getBoundingClientRect()
  const move = (moved: PointerEvent) => {
    const ratio = (moved.clientY - box.top) / box.height
    draft.value = { ...draft.value, split: Math.min(0.9, Math.max(0.1, ratio)) }
  }
  const stopResizing = () => {
    window.removeEventListener("pointermove", move)
    window.removeEventListener("pointerup", stopResizing)
  }
  window.addEventListener("pointermove", move)
  window.addEventListener("pointerup", stopResizing)
  event.preventDefault()
}

onMounted(() => {
  ticking = setInterval(() => {
    now.value = Date.now()
  }, 200)
})

onBeforeUnmount(() => {
  dictation.stop()
  if (pending !== null) clearTimeout(pending)
  if (preparing !== null) clearTimeout(preparing)
  if (ticking !== null) clearInterval(ticking)
})
</script>

<template>
  <div class="query-panel">
    <div
      class="query-panel__bar dp-scroll-edges"
      data-testid="query-bar"
    >
      <AppInput
        :model-value="draft.title ?? ''"
        :placeholder="t('queries.common.untitled')"
        compact
        class="query-panel__title"
        data-testid="query-title"
        @update:model-value="draft.title = $event.trim() === '' ? null : $event"
      />
      <!-- The connection's name is on the tab's tooltip; the bar says only
           that it has gone. Rendered even when empty: it is the spring that
           keeps the commands at the right edge. -->
      <span
        class="query-panel__context"
        data-testid="query-context"
      >
        <template v-if="connectorLabel === null">{{ t("queries.common.connection_unavailable") }}</template>
        <template v-if="connectorLabel === null && searchPath.length > 0"> · </template>
        {{ searchPath.join(", ") }}
      </span>
      <span
        v-if="knowledge"
        class="query-panel__knowledge"
        data-testid="query-knowledge"
      >{{ knowledge }}</span>
      <span
        v-if="stateLabel"
        class="query-panel__state"
        :data-state="state"
        data-testid="query-state"
      >{{ stateLabel }}</span>

      <span
        v-if="going"
        class="query-panel__elapsed"
        data-testid="query-elapsed"
      >{{ running }}</span>
      <!-- The commands keep the size they asked for. The status beside them
           is on screen only while the first read of the connection lasts, and
           a row that gave it room out of the buttons wrapped their labels onto
           two lines for as long as it was there. -->
      <div class="query-panel__actions">
        <!-- The run commands lead the row, a rule between each group after
             them: the text size is the reader's (D48), the same one the
             file editor keeps, and reading and dictation stand together
             as they do there (D138). -->
        <AppButton
          v-if="canUseTransaction || transactionId !== null"
          :variant="manualTransaction ? 'current' : 'quiet'"
          layout="toolbar"
          size="sm"
          :label="manualTransaction ? t('queries.console.manual_on') : t('queries.console.manual_off')"
          :aria-pressed="manualTransaction"
          :disable="transactionId !== null"
          class="query-panel__manual-button"
          data-testid="query-manual-transaction"
          @click="manualTransaction = !manualTransaction"
        >
          <AppTooltip>
            {{
              manualTransaction
                ? t("queries.console.manual_on_hint")
                : t("queries.console.manual_off_hint")
            }}
          </AppTooltip>
        </AppButton>
        <AppButton
          v-if="going"
          variant="secondary"
          size="sm"
          :label="t('queries.common.cancel')"
          data-testid="query-cancel"
          @click="stop"
        />
        <template v-else>
          <AppButton
            variant="primary"
            size="sm"
            :label="t('queries.console.run')"
            :disable="!canRun || launchAll.busy.value"
            :loading="launchHere.busy.value"
            data-testid="query-run"
            @click="runFromKeys"
          />
          <AppButton
            v-if="profile.data.value?.supports_explain === true"
            variant="secondary"
            size="sm"
            :label="t('queries.console.explain')"
            :disable="!canRun || explaining.isPending.value"
            data-testid="query-explain"
            @click="explain"
          />
          <AppButton
            variant="secondary"
            size="sm"
            :label="t('queries.console.run_script')"
            :disable="!canRun || launchHere.busy.value"
            :loading="launchAll.busy.value"
            data-testid="query-run-script"
            @click="runScriptFromKeys"
          />
        </template>
        <AppToolbarRule />
        <AppIconButton
          :icon="appIcons.textDecrease"
          :tooltip="t('content.editor.smaller_text')"
          :disable="editorFontSize <= MIN_EDITOR_FONT_SIZE"
          data-testid="query-text-smaller"
          @click="smallerText"
        />
        <AppIconButton
          :icon="appIcons.textIncrease"
          :tooltip="t('content.editor.larger_text')"
          :disable="editorFontSize >= MAX_EDITOR_FONT_SIZE"
          data-testid="query-text-larger"
          @click="largerText"
        />
        <AppToolbarRule />
        <ReadAloudButton
          :text="draft.body"
          :listen-label="t('content.sql.listen')"
          testid="query-listen"
        />
        <DictateButton
          :dictation="dictation"
          :disable="going"
          testid="query-dictate"
          @start="code?.startSpeech()"
        />
        <TranslateButton
          :get-selection="selectedText"
          :selection="selected"
          :disable="going"
          testid="query-translate"
        />

        <AppToolbarRule />
        <AppIconButton
          v-if="profile.data.value?.supports_formatting === true"
          :icon="appIcons.formatAlignLeft"
          :tooltip="
            selection.to > selection.from
              ? t('queries.console.format_selection')
              : t('queries.console.format_document')
          "
          :disable="formatting.isPending.value"
          data-testid="query-format"
          @click="format(selection.to > selection.from ? 'selection' : 'document')"
        />
        <AppIconButton
          :icon="appIcons.wrapText"
          :tooltip="t('queries.console.wrap')"
          :aria-pressed="draft.wrap"
          data-testid="query-wrap"
          @click="draft.wrap = !draft.wrap"
        />
        <!-- The one command that puts this console into the library. Until it
             is pressed the text is in this tab and nowhere else, which is why
             it is called Remember rather than "Save". Icon alone: the word
             stays the button's name and its tooltip, undrawn. -->
        <AppButton
          variant="quiet"
          layout="toolbar"
          size="sm"
          icon-only
          :icon="appIcons.bookmarkAdd"
          :label="remembered ? t('queries.console.remembered') : t('queries.console.remember')"
          :disable="remembered || connectorId === null || create.isPending.value"
          data-testid="query-remember"
          @click="remember"
        >
          <AppTooltip>
            {{ remembered ? t("queries.console.remembered") : t("queries.console.remember") }}
          </AppTooltip>
        </AppButton>
        <AppToolbarRule />
        <PanelCommands :panel-id="panelId" />
      </div>
    </div>

    <AppBanner
      v-if="error"
      tone="error"
      class="query-panel__banner"
      data-testid="query-error"
    >
      {{ error }}
    </AppBanner>

    <AppBanner
      v-else-if="state === 'conflict'"
      tone="warning"
      class="query-panel__banner"
      data-testid="query-conflict"
    >
      <div class="query-panel__resolve">
        <span>{{ t("queries.console.conflict") }}</span>
        <div class="query-panel__choices">
          <AppButton
            variant="secondary"
            size="sm"
            :label="t('queries.console.keep_mine')"
            data-testid="conflict-keep-mine"
            @click="resolveKeepMine"
          />
          <AppButton
            variant="secondary"
            size="sm"
            :label="t('queries.console.use_theirs')"
            data-testid="conflict-use-remote"
            @click="resolveUseRemote"
          />
          <AppButton
            variant="secondary"
            size="sm"
            :label="t('queries.console.save_copy')"
            data-testid="conflict-save-a-copy"
            @click="resolveSaveACopy"
          />
        </div>
      </div>
    </AppBanner>

    <AppBanner
      v-else-if="state === 'unsynchronised'"
      tone="warning"
      class="query-panel__banner"
      data-testid="query-unsynchronised"
    >
      {{ failure }} {{ t("queries.console.kept_in_tab") }}
    </AppBanner>

    <AppBanner
      v-if="shadowOffer !== null"
      tone="info"
      class="query-panel__banner"
      data-testid="query-shadow"
    >
      <div class="query-panel__resolve">
        <span>{{ t("queries.console.shadow") }}</span>
        <div class="query-panel__choices">
          <AppButton
            variant="secondary"
            size="sm"
            :label="t('queries.console.put_back')"
            data-testid="shadow-restore"
            @click="takeShadow"
          />
          <AppButton
            variant="quiet"
            size="sm"
            :label="t('queries.common.discard')"
            data-testid="shadow-discard"
            @click="dropShadow"
          />
        </div>
      </div>
    </AppBanner>

    <TransactionBar
      v-if="transaction.data.value !== undefined"
      :transaction="transaction.data.value"
      :busy="endTransaction.isPending.value || going"
      @commit="endTheTransaction(true)"
      @rollback="endTheTransaction(false)"
    />

    <ParameterForm
      v-if="parameters.length > 0"
      :entries="parameters"
      :syntax="profile.data.value?.parameter_syntax"
      class="query-panel__parameters"
      @update:entries="parameters = $event"
    />

    <!-- A console nobody has kept has no document to wait for: it is the text
         in this tab, and it is ready the moment the tab is. -->
    <AppSpinner
      v-if="(remembered && document.isPending.value) || filling"
      data-testid="query-filling"
    />
    <div
      v-else-if="!remembered || server !== undefined"
      ref="frame"
      class="query-panel__frame"
      data-testid="query-frame"
    >
      <div
        class="query-panel__editor"
        :style="{ flex: `${draft.split} 1 0` }"
        data-testid="query-editor-pane"
      >
        <CodeEditor
          ref="code"
          :model-value="draft.body"
          :filename="editorLanguage === 'javascript' ? 'query.js' : 'query.sql'"
          :language-hint="editorLanguage"
          :wrap="draft.wrap"
          :font-size="editorFontSize"
          :suggestions="offered"
          :marks="editorMarks"
          bare
          class="query-panel__code dp-panel-scroll"
          @update:model-value="draft.body = $event"
          @update:selection="selection = $event"
          @run="runFromKeys"
          @run-script="runScriptFromKeys"
        />
      </div>

      <div
        class="query-panel__separator"
        data-testid="query-split"
        @pointerdown="startResize"
      />

      <div
        class="query-panel__results"
        :style="{ flex: `${1 - draft.split} 1 0` }"
        data-testid="query-results-pane"
      >
        <ExplainView
          v-if="plan !== null"
          :plan="plan"
          @close="plan = null"
        />
        <RunOutcome
          v-else-if="shown !== undefined"
          :run="shown"
          :stale="pinned && showingPrevious"
          :pinned="pinned"
          @promote="promote"
          @toggle-pin="togglePin"
        />
        <div
          v-else
          class="query-panel__nothing"
          data-testid="query-nothing-run"
        >
          {{ t("queries.console.nothing_run") }}
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.query-panel {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-height: 0;
  gap: var(--dp-space-1);
  padding: var(--dp-space-1);
}
.query-panel__bar {
  flex: none;
  display: flex;
  align-items: center;
  gap: var(--dp-space-2);
  /* Scrolls sideways rather than folding anything away once even the commands
     no longer fit, as the grid's own row does. */
  overflow-x: auto;
}
.query-panel__actions {
  flex: none;
  display: flex;
  align-items: center;
  /* The same gap the bar sets, so the join is invisible. */
  gap: var(--dp-space-2);
}
.query-panel__manual-button {
  flex: none;
  height: var(--dp-form-control-height);
  width: 7.5rem;
}
.query-panel__title {
  flex: 0 1 200px;
  min-width: 152px;
}
.query-panel__context,
.query-panel__knowledge,
.query-panel__state,
.query-panel__elapsed {
  overflow: hidden;
  color: var(--dp-text-muted);
  font-size: var(--dp-font-size-xs);
  white-space: nowrap;
  text-overflow: ellipsis;
}
.query-panel__context {
  flex: 1 1 auto;
  min-width: 0;
}
/* The state gives way before the commands do. */
.query-panel__state {
  flex: 0 1 auto;
  min-width: 0;
}
/* Takes only the width its text needs and none when empty, so the row fits
   without scrolling once the read is done. */
.query-panel__knowledge {
  flex: 0 0 auto;
  min-width: 0;
  max-width: var(--dp-width-name);
}
/* Outside the group of commands, and so does not carry them along as the
   count of digits in it changes. */
.query-panel__elapsed {
  flex: none;
}
.query-panel__state[data-state="conflict"],
.query-panel__state[data-state="unsynchronised"] {
  color: var(--dp-tone-warning-text);
}
.query-panel__banner,
.query-panel__parameters {
  flex: none;
}
.query-panel__resolve {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--dp-space-3);
}
.query-panel__choices {
  display: flex;
  gap: var(--dp-space-2);
}
.query-panel__frame {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
}
.query-panel__editor,
.query-panel__results {
  min-height: 0;
  display: flex;
  flex-direction: column;
}
/* Clipped a padding's width outside its box rather than at it, so the rows
   below can reach the card's edge. */
.query-panel__results {
  overflow: clip;
  overflow-clip-margin: var(--dp-space-1);
}
/* The result's rows reach the card's edge, as a table tab's do; see
   .dp-panel-scroll. Reached into because the grid keeps its pager in the same
   box. */
.query-panel__results :deep(.data-grid__scroll) {
  margin-inline-end: calc(-1 * var(--dp-space-1));
}
.query-panel__code {
  flex: 1;
  min-height: 0;
}
/* A wide pointer target around a one-pixel line, as everywhere else. */
.query-panel__separator {
  flex: none;
  height: 7px;
  /* Not row-resize: see WorkspaceSeparator. */
  cursor: ns-resize;
  background: linear-gradient(var(--dp-separator), var(--dp-separator)) center / 100% 1px
    no-repeat;
}
.query-panel__separator:hover {
  background: linear-gradient(var(--dp-separator-active), var(--dp-separator-active))
    center / 100% 1px no-repeat;
}
.query-panel__nothing {
  padding: var(--dp-space-4);
  color: var(--dp-text-muted);
  font-size: var(--dp-font-size-sm);
}
</style>
