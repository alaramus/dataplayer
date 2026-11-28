import { useMutation, useQuery, useQueryClient } from "@tanstack/vue-query"
import { computed, toValue, watch } from "vue"
import type { MaybeRefOrGetter } from "vue"

import { QueriesService } from "@/client"
import type {
  EstimateStart,
  DeleteEverything,
  DeleteOlderThan,
  DeleteSelected,
  ExplainStart,
  GenerateQueryRequest,
  TransactionStart,
  PrepareRequest,
  QueryMetadataRequest,
  RehearsalStart,
  RunStart,
  SchemaEffect,
  SnapshotDownloadRequest,
  SnapshotPageRequest,
} from "@/client"

import { useSourceChangesStore } from "@/stores/sourceChanges"

import { invalidationsFor } from "./structure"

/** One, several, older than a day, or the lot — and nothing else. */
export type RunDeletion =
  | ({ kind: "selected" } & DeleteSelected)
  | ({ kind: "older" } & DeleteOlderThan)
  | ({ kind: "all" } & DeleteEverything)

/**
 * Running something, watching it, and reading what it captured.
 *
 * A run is server state like everything else (D6), with one difference worth
 * naming: it changes on its own, so the console polls the route, which is the
 * authority (D64).
 */

export const runKey = (runId: string) => ["queries", "runs", runId] as const
export const historyKey = (documentId: string | null, search: string) =>
  ["queries", "history", documentId ?? "any", search] as const
export const resultKey = (resultId: string, view: unknown, offset: number, limit: number) =>
  ["queries", "results", resultId, JSON.stringify(view), offset, limit] as const

/** States a run may still leave; anything else is over. */
const LIVE = new Set(["accepted", "running", "cancelling"])

export function usePrepareQuery() {
  return useMutation({
    mutationFn: async (body: PrepareRequest) =>
      (await QueriesService.prepareText({ body })).data,
  })
}

export function useQueryProfile(connectorId: MaybeRefOrGetter<string | null>) {
  const id = computed(() => toValue(connectorId))
  return useQuery({
    queryKey: computed(() => ["queries", "profile", id.value ?? "none"] as const),
    queryFn: async () =>
      (await QueriesService.readProfile({ path: { connector_id: id.value as string } }))
        .data,
    enabled: computed(() => id.value !== null),
    retry: false,
    staleTime: 5 * 60 * 1000,
  })
}

/** Waited for by the tour (D355). */
export const startRunKey = ["queries", "start-run"] as const

export function useStartRun() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationKey: startRunKey,
    mutationFn: async (body: RunStart) =>
      (await QueriesService.startRun({ body })).data,
    onSuccess: async (run) => {
      queryClient.setQueryData(runKey(run.id), run)
      await queryClient.invalidateQueries({ queryKey: ["queries", "history"] })
    },
  })
}

/**
 * One run, re-read while it is still going.
 *
 * The poll is the only way a finished run reaches the console: nothing here
 * listens to the `queries.runs` topic. vue-query skips an interval tick while
 * the page is hidden, which left a run that finished behind a background tab
 * or a hidden pane on screen as pending, so this one polls in the background
 * too. The interval stops as soon as the run is over.
 */
export function useRun(runId: MaybeRefOrGetter<string | null>) {
  const id = computed(() => toValue(runId))
  const queryClient = useQueryClient()
  const run = useQuery({
    queryKey: computed(() => runKey(id.value ?? "none")),
    queryFn: async () =>
      (await QueriesService.readRun({ path: { run_id: id.value as string } })).data,
    enabled: computed(() => id.value !== null),
    refetchInterval: (query) =>
      LIVE.has(query.state.data?.status ?? "") ? 1000 : false,
    refetchIntervalInBackground: true,
  })
  // The history shows each run's status and is not polled, so the end of one
  // is told to it here. Compared by the run's own id: when the key moves to
  // another run the data moves with it, and a live run followed by a finished
  // one is not an end.
  watch(run.data, async (now, before) => {
    if (now === undefined || before === undefined || now.id !== before.id) return
    if (LIVE.has(before.status) && !LIVE.has(now.status)) {
      await queryClient.invalidateQueries({ queryKey: ["queries", "history"] })
    }
  })
  return run
}

/**
 * What a run would cost, asked of a source that charges by the byte before
 * it starts (D484). A mutation because it is asked at Run, once, and its
 * answer is not one to keep: the source prices the run again when it starts.
 */
export function useEstimateRun() {
  return useMutation({
    mutationFn: async (input: { connectorId: string; body: EstimateStart }) =>
      (
        await QueriesService.estimateQuery({
          path: { connector_id: input.connectorId },
          body: input.body,
        })
      ).data,
  })
}

/**
 * Try a structure change out and undo it, before anybody runs it (D66).
 *
 * A mutation although the source is left exactly as it was: it opens a
 * transaction, does the work and rolls back, so it is a command rather than
 * a question with a cached answer.
 */
export function useRehearseChange() {
  return useMutation({
    mutationFn: async (body: RehearsalStart) =>
      (await QueriesService.rehearseChange({ body })).data,
  })
}

/**
 * Forget what a committed structure change made untrue.
 *
 * The source said which nodes; this only turns them into the keys they are
 * cached under. Nothing here reads the SQL, and nothing here takes a node id
 * apart (D66).
 */
export function useSchemaInvalidation() {
  const queryClient = useQueryClient()
  const changes = useSourceChangesStore()
  return async (connectorId: string, effect: SchemaEffect | null | undefined) => {
    const keys = invalidationsFor(effect, connectorId)
    if (keys.length === 0) return
    await Promise.all(
      keys.map((queryKey) => queryClient.invalidateQueries({ queryKey }))
    )
    // And a word for the panels that do not read through the cache: the
    // catalog column holds its own list, and it is somewhere else on screen.
    changes.announce(connectorId)
  }
}

export function useCancelRun() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (runId: string) =>
      (await QueriesService.cancelRun({ path: { run_id: runId } })).data,
    onSuccess: (run) => queryClient.setQueryData(runKey(run.id), run),
  })
}

export function useResultPage(
  resultId: MaybeRefOrGetter<string | null>,
  request: MaybeRefOrGetter<SnapshotPageRequest>
) {
  const id = computed(() => toValue(resultId))
  const body = computed(() => toValue(request))
  return useQuery({
    queryKey: computed(() =>
      resultKey(id.value ?? "none", body.value.view, body.value.offset ?? 0, body.value.limit ?? 100)
    ),
    queryFn: async () =>
      (
        await QueriesService.readResultPage({
          path: { result_id: id.value as string },
          body: body.value,
        })
      ).data,
    enabled: computed(() => id.value !== null),
    // A snapshot does not change. Re-reading it would only cost a round trip.
    staleTime: Infinity,
    retry: false,
  })
}

export function useDownloadResult() {
  return useMutation({
    mutationFn: async (request: { resultId: string; body: SnapshotDownloadRequest }) => {
      const response = await QueriesService.downloadResult({
        path: { result_id: request.resultId },
        body: request.body,
        responseType: "blob",
      })
      return {
        blob: response.data as unknown as Blob,
        disposition: response.headers["content-disposition"] as string | undefined,
      }
    },
  })
}

/** The same CSV, kept among the caller's own files rather than handed over (D28). */
export function useKeepResult() {
  return useMutation({
    mutationFn: async (request: { resultId: string; body: SnapshotDownloadRequest }) =>
      (
        await QueriesService.keepResult({
          path: { result_id: request.resultId },
          body: request.body,
        })
      ).data,
  })
}

/**
 * What this connection holds, for completion and for conservative marks.
 *
 * Kept for as long as the source says its catalog is worth keeping, and asked
 * again when the console names a relation it has not asked about yet — which
 * is what "progressive" means here (D65).
 */
export function useQueryMetadata(
  connectorId: MaybeRefOrGetter<string | null>,
  request: MaybeRefOrGetter<QueryMetadataRequest>
) {
  const id = computed(() => toValue(connectorId))
  const body = computed(() => toValue(request))
  return useQuery({
    queryKey: computed(
      () => ["queries", "metadata", id.value ?? "none", JSON.stringify(body.value)] as const
    ),
    queryFn: async () =>
      (
        await QueriesService.readMetadata({
          path: { connector_id: id.value as string },
          body: body.value,
        })
      ).data,
    enabled: computed(() => id.value !== null),
    retry: false,
    staleTime: 5 * 60 * 1000,
  })
}

/**
 * Plan one statement without running it (D65).
 *
 * A request of its own rather than a run: there is nothing to cancel and
 * nothing is captured, so there is no lifecycle to watch.
 */
/**
 * Where a person stands on writing through one connection.
 *
 * Keyed under the connection rather than under the queries, as the grants on
 * it are: the answer is made of the owner's policy and this person's level,
 * both facts about the connection. Under `queries` it was not among the caches
 * dropped when a connection changes, so editing one left an open console
 * judging it by the policy it used to have (D66).
 */
/**
 * One open transaction, re-read while it is open.
 *
 * The interval is what makes the countdown honest: the lease is the server's,
 * and a console that guessed at it would show a promise it cannot keep (D66).
 */
export function useTransaction(transactionId: MaybeRefOrGetter<string | null>) {
  const id = computed(() => toValue(transactionId))
  return useQuery({
    queryKey: computed(() => ["queries", "transactions", id.value ?? "none"] as const),
    queryFn: async () =>
      (
        await QueriesService.readTransaction({
          path: { transaction_id: id.value as string },
        })
      ).data,
    enabled: computed(() => id.value !== null),
    refetchInterval: 5000,
    retry: false,
  })
}

export function useOpenTransaction() {
  return useMutation({
    mutationFn: async (body: TransactionStart) =>
      (await QueriesService.openTransaction({ body })).data,
  })
}

export function useEndTransaction() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (request: { transactionId: string; commit: boolean }) =>
      request.commit
        ? (
            await QueriesService.commitTransaction({
              path: { transaction_id: request.transactionId },
            })
          ).data
        : (
            await QueriesService.rollbackTransaction({
              path: { transaction_id: request.transactionId },
            })
          ).data,
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["queries", "runs"] })
      await queryClient.invalidateQueries({ queryKey: ["queries", "transactions"] })
    },
  })
}

export function useExplainQuery() {
  return useMutation({
    mutationFn: async (request: { connectorId: string; body: ExplainStart }) =>
      (
        await QueriesService.explainQuery({
          path: { connector_id: request.connectorId },
          body: request.body,
        })
      ).data,
  })
}

export function useFormatQuery() {
  return useMutation({
    mutationFn: async (request: { connectorId: string; text: string }) =>
      (
        await QueriesService.formatQuery({
          path: { connector_id: request.connectorId },
          body: { text: request.text },
        })
      ).data,
  })
}

export function useGenerateQuery() {
  return useMutation({
    mutationFn: async (request: {
      connectorId: string
      body: GenerateQueryRequest
    }) =>
      (
        await QueriesService.generateQuery({
          path: { connector_id: request.connectorId },
          body: request.body,
        })
      ).data,
  })
}

export function useRunHistory(
  documentId: MaybeRefOrGetter<string | null>,
  search: MaybeRefOrGetter<string>
) {
  const id = computed(() => toValue(documentId))
  const needle = computed(() => toValue(search))
  return useQuery({
    queryKey: computed(() => historyKey(id.value, needle.value)),
    queryFn: async () =>
      (
        await QueriesService.listRuns({
          query: {
            ...(id.value === null ? {} : { document_id: id.value }),
            search: needle.value,
          },
        })
      ).data,
  })
}

export function useRunText() {
  return useMutation({
    mutationFn: async (runId: string) =>
      (await QueriesService.readRunText({ path: { run_id: runId } })).data,
  })
}

export function useDeleteRuns() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (body: RunDeletion) =>
      (await QueriesService.deleteRuns({ body })).data,
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: ["queries", "history"] }),
  })
}
