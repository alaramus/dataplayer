<script setup lang="ts">
import {
  getCurrentInstance,
  inject,
  onBeforeUnmount,
  onDeactivated,
  onMounted,
  ref,
  useTemplateRef,
} from "vue"

import { topLayerTooltips } from "./tooltipLayer"

// One delay for every tooltip in the application. Instant tooltips flicker as
// the pointer crosses a row of icon buttons.
const DELAY_MS = 250

/**
 * Structural, like the other template refs in this application: the one method
 * used is stated here rather than the whole Quasar component type imported.
 */
const tip = useTemplateRef<{ show: () => void; hide: () => void }>("tip")
const nativeTip = useTemplateRef<HTMLElement>("nativeTip")
const inTopLayer = inject(topLayerTooltips, false)
let nativeAnchor: Element | null = null

function hideNative() {
  clearTimeout(pending)
  if (nativeTip.value?.matches(":popover-open")) nativeTip.value.hidePopover()
}

function showNative() {
  clearTimeout(pending)
  pending = setTimeout(() => {
    const element = nativeTip.value
    if (element === null || nativeAnchor === null || typeof element.showPopover !== "function") return
    if (!element.matches(":popover-open")) element.showPopover()
    const anchor = nativeAnchor.getBoundingClientRect()
    const box = element.getBoundingClientRect()
    const left = Math.max(4, Math.min(anchor.left + (anchor.width - box.width) / 2, window.innerWidth - box.width - 4))
    const top = anchor.bottom + box.height + 8 <= window.innerHeight
      ? anchor.bottom + 4
      : Math.max(4, anchor.top - box.height - 4)
    element.style.left = `${left}px`
    element.style.top = `${top}px`
  }, DELAY_MS)
}

function nativeKey(event: Event) {
  if (event instanceof KeyboardEvent && event.key === "Escape") hideNative()
}

withDefaults(
  defineProps<{
    /**
     * Beside its anchor rather than below it: a menu's line says why it is
     * off to the right of the menu, where it covers none of the other lines
     * — below, the reason for Paste lay over New schema (D187).
     */
    beside?: boolean
  }>(),
  { beside: false }
)

/**
 * A tab that is switched away from takes its tooltips with it.
 *
 * A tooltip hides when the pointer leaves the button under it, and pressing a
 * button that opens another tab is the one case where that never happens: the
 * pointer does not leave, the button does. The tab is kept rather than
 * destroyed, so no `mouseleave` is raised, and the tooltip — teleported to the
 * body — stayed drawn over whichever tab came next. Being put away is a reason
 * to hide, exactly as leaving is.
 */
onDeactivated(() => {
  tip.value?.hide()
  if (inTopLayer) hideNative()
})

/**
 * A tooltip drawn only where the pointer is — one row of a grid rather than
 * every cell of it — is mounted after the pointer entered its anchor, and
 * Quasar shows one only on an entry it saw. So it is shown as if entered.
 */
const instance = getCurrentInstance()
let pending: ReturnType<typeof setTimeout> | undefined
onMounted(() => {
  if (inTopLayer) {
    nativeAnchor = nativeTip.value?.parentElement?.closest("button, [role=button]") ??
      nativeTip.value?.parentElement ?? null
    nativeAnchor?.addEventListener("mouseenter", showNative)
    nativeAnchor?.addEventListener("mouseleave", hideNative)
    nativeAnchor?.addEventListener("focusin", showNative)
    nativeAnchor?.addEventListener("focusout", hideNative)
    nativeAnchor?.addEventListener("keydown", nativeKey)
    window.addEventListener("scroll", hideNative, true)
    window.addEventListener("resize", hideNative)
    if (nativeAnchor?.matches(":hover")) showNative()
    return
  }
  const anchor = (instance?.proxy?.$el as Node | null | undefined)?.parentElement
  if (!anchor?.matches(":hover")) return
  pending = setTimeout(() => {
    if (anchor.matches(":hover")) tip.value?.show()
  }, DELAY_MS)
})
onBeforeUnmount(() => {
  clearTimeout(pending)
  if (inTopLayer) {
    hideNative()
    nativeAnchor?.removeEventListener("mouseenter", showNative)
    nativeAnchor?.removeEventListener("mouseleave", hideNative)
    nativeAnchor?.removeEventListener("focusin", showNative)
    nativeAnchor?.removeEventListener("focusout", hideNative)
    nativeAnchor?.removeEventListener("keydown", nativeKey)
    window.removeEventListener("scroll", hideNative, true)
    window.removeEventListener("resize", hideNative)
  }
})

const dismissed = ref(false)

/**
 * Gone at once, without the fade: the button under it was pressed.
 *
 * A press that changes the button's own label (Maximize becoming Restore
 * size) or moves it from under the pointer otherwise left the tooltip on
 * screen for its fade, already saying the new label — a second flash after
 * the click. Made invisible before the press is drawn, so the new label is
 * never seen; Quasar still runs its hide underneath, and the next show
 * brings the tooltip back as usual.
 */
function dismiss(): void {
  dismissed.value = true
  tip.value?.hide()
  if (inTopLayer) hideNative()
}

defineExpose({ dismiss })
</script>

<template>
  <span
    v-if="inTopLayer"
    ref="nativeTip"
    class="q-tooltip app-tooltip app-tooltip--top-layer"
    popover="manual"
    role="tooltip"
  ><slot /></span>
  <q-tooltip
    v-else
    ref="tip"
    :delay="DELAY_MS"
    class="app-tooltip"
    :anchor="beside ? 'center right' : undefined"
    :self="beside ? 'center left' : undefined"
    :offset="beside ? [20, 0] : undefined"
    :class="{ 'app-tooltip--dismissed': dismissed }"
    @before-show="dismissed = false"
  >
    <slot />
  </q-tooltip>
</template>

<style>
/* Quasar's production stylesheet is linked after component CSS. Matching its
   tooltip class gives the kit's values enough specificity to survive that
   order, as they already do when Vite injects component CSS in development. */
.q-tooltip.app-tooltip {
  background: var(--dp-surface-raised);
  color: var(--dp-text);
  border: 1px solid var(--dp-border);
  border-radius: var(--dp-radius-control);
  font-size: var(--dp-font-size-sm);
  font-family: var(--dp-font-ui);
  font-weight: var(--dp-font-weight-regular);
  letter-spacing: normal;
  text-transform: none;
  text-align: start;
  line-height: var(--dp-line-height-sm);
  padding: var(--dp-space-1) var(--dp-space-2);
  box-shadow: 0 2px 8px var(--dp-shadow-soft);
  max-width: var(--dp-width-note);
  white-space: normal;
  word-break: break-word;
}

/* Two classes, to outweigh Quasar's transition classes on the same element. */
.q-tooltip.app-tooltip--dismissed {
  visibility: hidden;
}

/* Quasar's tooltip portal sits below native popovers. Put these tooltips in
   the browser's top layer as well, above the popover that owns the button. */
.q-tooltip.app-tooltip--top-layer {
  position: fixed;
  inset: auto;
  margin: 0;
  transform: none;
  pointer-events: none;
}

.q-tooltip.app-tooltip--top-layer:not(:popover-open) {
  display: none;
}

/* Trap: a tooltip that does not fit below its anchor — every one over the bar
   at the foot of the screen — is flipped above it by Quasar, whose
   position-engine caps it at the height it measured. That measurement is an
   integer (`offsetHeight`), so at a browser zoom that is not a whole number
   the text is a fraction of a pixel taller than the cap: Quasar's own
   `overflow-y: auto` drew a scrollbar beside it, and hiding the overflow
   instead cut the descenders off ("http://", "The server's log"). A tooltip
   is never scrolled — the pointer cannot reach it (`no-pointer-events`) — so
   the pixel cap is traded for the viewport one the engine started from:
   small text always fits, and a tall tooltip still stays on screen. Two
   classes, to outweigh Quasar's one; `!important`, to outweigh the engine's
   inline pixel value. The same engine also narrows `max-width` to the rounded
   measured width when it nudges the tooltip to stay on screen (a rail icon
   at the very edge of the window): a fraction short of the true one-line
   width, it wrapped the text instead — "The server's" / "log",
   "http://localhost:800" / "0". The kit's own cap (--dp-width-note) is restored, so a
   short tooltip is one line again; long text still wraps by design. */
.q-tooltip.app-tooltip {
  overflow: hidden;
  max-width: var(--dp-width-note) !important;
  max-height: 65vh !important;
}
</style>
