import { useQuery, useQueryClient } from "@tanstack/vue-query"
import { computed, reactive } from "vue"

import { NotesService } from "@/client"
import type { NotePublic } from "@/client"
import { useCurrentUser } from "@/shared/auth/currentUser"
import { statusOf } from "@/shared/api/errors"
import { serverStorageKey } from "@/shared/servers/context"
import { useAuthStore } from "@/stores/auth"

export interface Note {
  id: string
  title: string
  body: string
  updatedAt: number
  revision: number
}

export function noteHeading(note: Pick<Note, "title" | "body">): string {
  return note.title.trim() || note.body.trim().split("\n")[0]?.slice(0, 80) || ""
}

function fromPublic(note: NotePublic): Note {
  return {
    id: note.id,
    title: note.title,
    body: note.body,
    updatedAt: Date.parse(note.updated_at),
    revision: note.revision,
  }
}

const keyOf = (scope: string) => ["notes", scope] as const

interface SaveQueue {
  scope: string
  id: string
  latest: Note
  attempt: Note | null
  revision: number
  dirty: boolean
  deleting: boolean
  timer: ReturnType<typeof setTimeout> | null
  running: Promise<void> | null
  canSend: () => boolean
}

// Queues outlive the window. Closing or switching notes cannot drop a pending save.
const queues = new Map<string, SaveQueue>()
const failures = reactive(new Map<string, { scope: string; id: string; conflict: boolean }>())
const queueKey = (scope: string, id: string) => JSON.stringify([scope, id])

if (typeof window !== "undefined") {
  window.addEventListener("beforeunload", (event) => {
    if ([...queues.values()].some((queue) => queue.dirty || queue.running !== null)) {
      event.preventDefault()
      event.returnValue = ""
    }
  })
}

export function useNotes() {
  const user = useCurrentUser()
  const auth = useAuthStore()
  const client = useQueryClient()
  const scope = computed(() => auth.isLoggedIn && user.data.value
    ? serverStorageKey(`dataplayer-notes:${user.data.value.id}`)
    : null)
  const query = useQuery({
    queryKey: computed(() => keyOf(scope.value ?? "")),
    enabled: computed(() => scope.value !== null),
    staleTime: Infinity,
    queryFn: async () => (await NotesService.listNotes()).data.items.map(fromPublic),
  })
  const notes = computed(() => query.data.value ?? [])
  const failure = computed(() => [...failures.values()].find((item) => item.scope === scope.value) ?? null)

  function changeCache(at: string, update: (items: Note[]) => Note[]) {
    client.setQueryData<Note[]>(keyOf(at), (items) => update(items ?? []))
  }

  function stopTimer(queue: SaveQueue) {
    if (queue.timer !== null) clearTimeout(queue.timer)
    queue.timer = null
  }

  async function drain(queue: SaveQueue) {
    const key = queueKey(queue.scope, queue.id)
    while (queue.dirty && !queue.deleting && queue.canSend()) {
      // Retry the exact request whose response was lost before sending newer
      // edits. The server can acknowledge an already committed revision.
      const snapshot = queue.attempt ?? { ...queue.latest }
      queue.attempt = snapshot
      queue.dirty = false
      try {
        const saved = (await NotesService.saveNote({
          path: { note_id: queue.id },
          body: { title: snapshot.title, body: snapshot.body, revision: queue.revision },
        })).data
        queue.revision = saved.revision
        queue.attempt = null
        queue.dirty = queue.latest.title !== snapshot.title || queue.latest.body !== snapshot.body
        changeCache(queue.scope, (items) => items.map((item) => item.id === queue.id
          ? { ...item, revision: saved.revision, ...(!queue.dirty ? { updatedAt: Date.parse(saved.updated_at) } : {}) }
          : item))
        failures.delete(key)
      } catch (cause) {
        queue.dirty = true
        const status = statusOf(cause)
        // A rejected payload never reached storage. A retry may use the
        // corrected contents instead of repeating the rejected snapshot.
        if (status === 422) queue.attempt = null
        failures.set(key, { scope: queue.scope, id: queue.id, conflict: status === 409 || status === 404 })
        return
      }
    }
  }

  function run(queue: SaveQueue) {
    stopTimer(queue)
    if (queue.running || queue.deleting || !queue.canSend()) return
    queue.running = drain(queue).finally(() => {
      queue.running = null
      if (!queue.dirty && !queue.deleting) queues.delete(queueKey(queue.scope, queue.id))
    })
  }

  function save(note: Note) {
    const at = scope.value
    if (at === null) return
    const key = queueKey(at, note.id)
    const cached = notes.value.find((item) => item.id === note.id)
    if (!cached && !note.title.trim() && !note.body.trim()) return
    let queue = queues.get(key)
    if (!queue) {
      const token = auth.token
      queue = {
        scope: at, id: note.id, latest: note, attempt: null, revision: cached?.revision ?? note.revision,
        dirty: true, deleting: false, timer: null, running: null,
        canSend: () => auth.token === token && scope.value === at,
      }
      queues.set(key, queue)
    }
    if (queue.deleting) return
    queue.latest = { ...note }
    queue.dirty = true
    changeCache(at, (items) => [
      { ...note, revision: queue.revision },
      ...items.filter((item) => item.id !== note.id),
    ])
    stopTimer(queue)
    if (!failures.has(key)) queue.timer = setTimeout(() => run(queue), 400)
  }

  function flush() {
    const at = scope.value
    for (const queue of queues.values()) {
      if (queue.scope === at && !failures.has(queueKey(queue.scope, queue.id))) run(queue)
    }
  }

  function retry(id: string) {
    if (scope.value === null) return
    const key = queueKey(scope.value, id)
    const queue = queues.get(key)
    if (!queue) return
    failures.delete(key)
    run(queue)
  }

  async function reload(id: string): Promise<Note | null> {
    const at = scope.value
    if (at === null) return null
    const key = queueKey(at, id)
    const queue = queues.get(key)
    if (queue) {
      stopTimer(queue)
      if (queue.running) await queue.running
    }
    const remote = (await NotesService.listNotes()).data.items.find((item) => item.id === id)
    const note = remote ? fromPublic(remote) : null
    queues.delete(key)
    failures.delete(key)
    changeCache(at, (items) => [...items.filter((item) => item.id !== id), ...(note ? [note] : [])])
    return note
  }

  async function remove(ids: ReadonlySet<string>) {
    const at = scope.value
    if (at === null) return
    const pending = [...ids].flatMap((id) => {
      const queue = queues.get(queueKey(at, id))
      return queue ? [queue] : []
    })
    for (const queue of pending) {
      queue.deleting = true
      stopTimer(queue)
    }
    await Promise.all(pending.map((queue) => queue.running))
    try {
      const all = [...ids]
      for (let start = 0; start < all.length; start += 1000) {
        const batch = all.slice(start, start + 1000)
        await NotesService.deleteNotes({ body: { ids: batch } })
        const removed = new Set(batch)
        changeCache(at, (items) => items.filter((item) => !removed.has(item.id)))
        for (const id of batch) {
          queues.delete(queueKey(at, id))
          failures.delete(queueKey(at, id))
        }
      }
    } finally {
      for (const queue of pending) {
        queue.deleting = false
        if (queues.has(queueKey(at, queue.id)) && !failures.has(queueKey(at, queue.id))) run(queue)
      }
    }
  }

  return {
    notes, failure, save, remove, flush, retry, reload,
    ready: computed(() => scope.value !== null && query.isSuccess.value),
    loading: query.isPending,
    loadError: query.isError,
    reloadList: query.refetch,
  }
}
