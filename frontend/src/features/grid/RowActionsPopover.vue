<script setup lang="ts">
import { onBeforeUnmount, onMounted, provide, useTemplateRef } from "vue"

import { topLayerTooltips } from "@/shared/ui"

import { rowActionsPosition } from "./rowActionsPosition"

provide(topLayerTooltips, true)
const popup = useTemplateRef<HTMLElement>("popup")
let anchor: HTMLElement | null = null
let scrollBox: HTMLElement | null = null
let opened = false
let resizeObserver: ResizeObserver | undefined

function positionPopup() {
  const element = popup.value
  if (element === null || anchor === null || scrollBox === null || !opened) return

  const number = anchor.getBoundingClientRect()
  const cell = anchor.closest(".data-grid__selector")?.getBoundingClientRect()
  if (cell === undefined) return
  const viewport = scrollBox.getBoundingClientRect()
  const box = element.getBoundingClientRect()
  const y = number.top + number.height / 2
  const headings = scrollBox.querySelectorAll("thead .data-grid__selector")
  const heading = headings[headings.length - 1]?.getBoundingClientRect()
  const covered = anchor.closest("tbody") !== null && heading !== undefined && y < heading.bottom
  element.style.visibility =
    covered || y < viewport.top || y > viewport.bottom ? "hidden" : "visible"

  // A manual popover stays in the row's DOM while painting above neighbouring
  // panels and outside the grid's scroll clipping.
  const { side, left, top, pointerY } = rowActionsPosition({
    cellLeft: cell.left,
    cellWidth: cell.width,
    numberLeft: number.left,
    numberWidth: number.width,
    y,
    width: box.width,
    height: box.height,
    viewportHeight: window.innerHeight,
  })
  element.dataset.side = side
  element.style.left = `${left}px`
  element.style.top = `${top}px`
  element.style.setProperty("--row-pointer-y", `${pointerY}px`)
}

onMounted(() => {
  const element = popup.value
  anchor = element?.parentElement?.querySelector<HTMLElement>(".data-grid__row-number") ?? null
  scrollBox = element?.closest<HTMLElement>(".data-grid__scroll") ?? null
  if (
    element === null ||
    !element.isConnected ||
    anchor === null ||
    scrollBox === null ||
    typeof element.showPopover !== "function"
  ) return

  element.showPopover()
  opened = true
  positionPopup()
  window.addEventListener("scroll", positionPopup, true)
  window.addEventListener("resize", positionPopup)
  if (typeof ResizeObserver !== "undefined") {
    resizeObserver = new ResizeObserver(positionPopup)
    resizeObserver.observe(element)
  }
})

onBeforeUnmount(() => {
  window.removeEventListener("scroll", positionPopup, true)
  window.removeEventListener("resize", positionPopup)
  resizeObserver?.disconnect()
  if (opened) popup.value?.hidePopover()
})
</script>

<template>
  <span
    ref="popup"
    class="data-grid__row-extra"
    popover="manual"
  ><slot /></span>
</template>

<style scoped>
.data-grid__row-extra {
  position: absolute;
  inset: auto;
  inset-inline-start: var(--grid-row-action-center, 50%);
  inset-block-end: calc(100% - var(--dp-space-1));
  transform: translateX(-50%);
  margin: 0;
  display: inline-flex;
  align-items: center;
  gap: var(--dp-space-half);
  padding: var(--dp-space-half);
  border: 1px solid var(--dp-border-faint);
  border-radius: var(--dp-radius-panel);
  background: var(--dp-surface-raised);
  color: inherit;
  box-shadow: 0 2px 8px var(--dp-shadow-soft);
  white-space: nowrap;
  overflow: visible;
}

.data-grid__row-extra:empty {
  display: none;
}

.data-grid__row-extra:popover-open {
  position: fixed;
  inset: auto;
  transform: none;
}

.data-grid__row-extra::after {
  content: "";
  position: absolute;
  inset-inline-start: 50%;
  inset-block-end: calc(-1 * var(--dp-space-1));
  width: var(--dp-space-2);
  height: var(--dp-space-2);
  background: var(--dp-surface-raised);
  border-inline-end: 1px solid var(--dp-border-faint);
  border-block-end: 1px solid var(--dp-border-faint);
  transform: translateX(-50%) rotate(45deg);
  pointer-events: none;
}

.data-grid__row-extra[data-side]::after {
  inset-block-start: var(--row-pointer-y);
  inset-block-end: auto;
}

.data-grid__row-extra[data-side="left"]::after {
  inset-inline-start: auto;
  inset-inline-end: calc(-1 * var(--dp-space-1));
  transform: translateY(-50%) rotate(-45deg);
}

.data-grid__row-extra[data-side="right"]::after {
  inset-inline-start: calc(-1 * var(--dp-space-1));
  transform: translateY(-50%) rotate(135deg);
}
</style>
