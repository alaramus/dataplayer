import { computed, onBeforeUnmount, ref, shallowRef, watch } from "vue"
import type { ComputedRef, Ref } from "vue"

/**
 * How long work may take before it is said to be under way (D537).
 *
 * Below it a local answer arrives before a spinner could be read, and one
 * drawn anyway only flickers; above it a remote one has left the screen still
 * long enough to look stuck.
 */
export const BUSY_DELAY_MS = 300

/**
 * True once `source` has stayed true for `delay`, false again the moment it is
 * not. What every waiting sign in the kit is drawn from, so the threshold is
 * said once rather than by each screen.
 */
export function useDelayedFlag(source: () => boolean, delay = BUSY_DELAY_MS): Ref<boolean> {
  const shown = ref(false)
  let timer: ReturnType<typeof setTimeout> | null = null
  function cancel(): void {
    if (timer !== null) clearTimeout(timer)
    timer = null
  }
  watch(
    source,
    (on) => {
      cancel()
      if (!on) {
        shown.value = false
        return
      }
      if (shown.value) return
      timer = setTimeout(() => {
        timer = null
        shown.value = true
      }, delay)
    },
    { immediate: true }
  )
  onBeforeUnmount(cancel)
  return shown
}

/** Questions open now, each waiting for a person rather than the server. */
const asking = ref(0)

/**
 * Say that a question is open: the work behind it waits for a person now.
 *
 * Called by the confirmation window when it opens. A press that asked it is
 * still refused, but no spinner turns behind a question nobody has answered:
 * it would say the server is working when the server has not been asked yet.
 * Every press is held, not only the one that asked — a question is often put
 * after the first round trip, where nothing ties it to the press any more,
 * and a person answering a question is not reading spinners elsewhere.
 * Returns what to call once it is answered.
 */
export function holdPressWhileAsking(): () => void {
  asking.value += 1
  let released = false
  return () => {
    if (released) return
    released = true
    asking.value -= 1
  }
}

function isThenable(value: unknown): value is PromiseLike<unknown> {
  return (
    value !== null &&
    (typeof value === "object" || typeof value === "function") &&
    typeof (value as { then?: unknown }).then === "function"
  )
}

/**
 * A mouse event, as screens read it: modifiers and the pointer's place. QBtn
 * also reports Enter and Space through the same listener; a keyboard event
 * carries the modifiers too, and no screen reads a coordinate from a press.
 */
export type PressHandler = (event: MouseEvent) => unknown

export interface PressState {
  /** Work is under way, from the press on: a second press is refused. */
  busy: ComputedRef<boolean>
  /** Work has been under way long enough to be drawn (BUSY_DELAY_MS). */
  shown: Ref<boolean>
  /** Returns the handler's promises, so Vue still reports one that fails. */
  press: (event: Event) => Promise<unknown> | undefined
}

/**
 * A button that knows when the work it started is over (D537).
 *
 * A handler that returns a promise keeps the button busy until it settles; one
 * that returns nothing leaves it free at once. `loading` from the caller says
 * the same for work the button did not start itself — a mutation pending
 * elsewhere, a form being saved. Either way the press is refused from the
 * first millisecond, and the spinner waits for the threshold.
 */
export function usePress(
  loading: () => boolean,
  handler: () => PressHandler | PressHandler[] | undefined
): PressState {
  const running = ref(0)
  const busy = computed(() => loading() || running.value > 0)
  const shown = useDelayedFlag(() => busy.value && asking.value === 0)

  function press(event: Event): Promise<unknown> | undefined {
    if (busy.value) {
      // A submit button would otherwise send its form a second time.
      event.preventDefault()
      return undefined
    }
    const found = handler()
    const handlers = found === undefined ? [] : Array.isArray(found) ? found : [found]
    const results = handlers.map((each) => each(event as MouseEvent))
    const pending = results.filter(isThenable)
    if (pending.length === 0) return undefined
    running.value += 1
    const all = Promise.all(pending)
    const done = () => {
      running.value -= 1
    }
    all.then(done, done)
    return all
  }

  return { busy, shown, press }
}

/**
 * Work started from somewhere that does not stay on screen — a line of a menu
 * — counted so the button that opened the menu can say it is under way
 * (D537). `track` hands the work back unchanged, so a caller can still await
 * it.
 */
export function useTrackedWork(): {
  busy: ComputedRef<boolean>
  /** Past the threshold and with no question open: what a spinner is drawn from. */
  shown: Ref<boolean>
  track: <T>(work: T) => T
} {
  const running = ref(0)
  const shown = useDelayedFlag(() => running.value > 0 && asking.value === 0)
  function track<T>(work: T): T {
    if (!isThenable(work)) return work
    running.value += 1
    const done = () => {
      running.value -= 1
    }
    work.then(done, done)
    return work
  }
  return { busy: computed(() => running.value > 0), shown, track }
}

/** How long a choice the server took is shown before the field trusts its own value again. */
const HELD_AT_MOST_MS = BUSY_DELAY_MS * 10

export interface HeldChoice<T> {
  /** What the control draws: the choice just made while it is being kept, the model otherwise. */
  value: ComputedRef<T>
  /** The choice is still on its way, past the threshold (BUSY_DELAY_MS). */
  shown: Ref<boolean>
  busy: ComputedRef<boolean>
  choose: (value: T) => void
}

/**
 * A choice that takes effect on the server: a select, a toggle or a tick box
 * bound to a stored setting (D537).
 *
 * Bound to the server's value, the control went back to the old one the
 * moment it was used and changed a second or more later, which read as a
 * click that did not take. When the update handler returns a promise, the
 * control shows the choice at once and holds it until the promise settles and
 * the model has caught up; a refusal puts the old value back. A handler that
 * returns nothing — a plain v-model — is left alone.
 */
export function useHeldChoice<T>(
  model: () => T,
  handler: () => ((value: T) => unknown) | ((value: T) => unknown)[] | undefined
): HeldChoice<T> {
  const held = shallowRef<{ value: T } | null>(null)
  const running = ref(0)
  let release: ReturnType<typeof setTimeout> | null = null
  const busy = computed(() => running.value > 0)
  const shown = useDelayedFlag(() => busy.value)

  function letGo(): void {
    if (release !== null) clearTimeout(release)
    release = null
    held.value = null
  }
  // The model arriving at anything new is the server's answer.
  watch(model, () => {
    if (running.value === 0) letGo()
  })
  onBeforeUnmount(letGo)

  function choose(value: T): void {
    if (busy.value) return
    const found = handler()
    const handlers = found === undefined ? [] : Array.isArray(found) ? found : [found]
    const pending = handlers.map((each) => each(value)).filter(isThenable)
    if (pending.length === 0) return
    letGo()
    held.value = { value }
    running.value += 1
    const before = model()
    Promise.all(pending).then(
      () => {
        running.value -= 1
        if (model() !== before) letGo()
        // A server that kept the value as it was says so by not changing it.
        else release = setTimeout(letGo, HELD_AT_MOST_MS)
      },
      () => {
        running.value -= 1
        letGo()
      }
    )
  }

  return { value: computed(() => (held.value === null ? model() : held.value.value)), shown, busy, choose }
}

/**
 * Call a listener a component declared as a prop instead of emitting it, and
 * hand back what it returned (D537).
 *
 * An emit loses the promise of the work it starts, so the control that was
 * pressed cannot wait for it. A component between that control and the work
 * declares `onSomething` as a prop and passes its answer on through this.
 */
export function forward<A extends unknown[]>(
  listener: ((...args: A) => unknown) | ((...args: A) => unknown)[] | undefined,
  ...args: A
): unknown {
  if (listener === undefined) return undefined
  if (!Array.isArray(listener)) return listener(...args)
  const pending = listener.map((each) => each(...args)).filter(isThenable)
  return pending.length === 0 ? undefined : Promise.all(pending)
}
