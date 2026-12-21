<script setup lang="ts">
import { computed, inject, nextTick, onBeforeUnmount, ref, watch } from "vue"
import type { CSSProperties } from "vue"

import { t } from "@/shared/i18n"
import AppIconButton from "@/shared/ui/AppIconButton.vue"
import AppTooltip from "@/shared/ui/AppTooltip.vue"
import { appIcons } from "@/shared/ui/icons"
import { panelColorStyle } from "@/shared/ui/panelColor"

import { workspaceKey } from "./context"
import type { WorkspaceContext } from "./context"
import { dropShape, dropZoneFor, insertionAt } from "./dropZone"
import type { SectionRects } from "./dropZone"
import type { DropZone, LeafNode, PanelId } from "./model"
import { iconOnlyHover, namesComingBack, namesGiveWay } from "./tabFit"
import { tabNamesKey } from "./tabNames"
import WorkspacePanelTarget from "./WorkspacePanelTarget.vue"

const props = defineProps<{ leaf: LeafNode; collapsible: boolean }>()

const injected = inject(workspaceKey)
if (injected === undefined) throw new Error("WorkspaceLeaf used outside a WorkspaceRoot")
// Narrowing a const across `if (x === undefined) throw` does not survive into
// a later function declaration or into the template's own render function -
// restating the type here, once, means every use below is never undefined
// rather than every use needing its own guard.
const workspace: WorkspaceContext = injected

/**
 * Whether every tab keeps its name. The feature may provide it (the Data
 * workspace's expand-all button); absent, names give way as they always have.
 */
const tabNames = inject(tabNamesKey, undefined)
const namesExpanded = computed(() => tabNames?.expanded.value ?? false)

const element = ref<HTMLElement | null>(null)
const stripElement = ref<HTMLElement | null>(null)
const zone = ref<DropZone | null>(null)
/**
 * Where in this strip the tab would land, while it is being held over it.
 *
 * Null while nothing is over the strip. An index otherwise, including one past
 * the last tab, and the mark is drawn there: a tab dropped anywhere in the
 * strip used to go to the end however carefully it was aimed, which made half
 * the gesture pointless.
 */
const insertion = ref<number | null>(null)
const tabElements = ref<HTMLElement[]>([])
/** Measured while the pointer is over the section, and only used to draw. */
const stripHeight = ref(0)

/**
 * What this section is showing, which is nothing while it is on the bar.
 *
 * A section put aside keeps its panels and its active tab — that is what
 * bringing it back restores — so the whole of "it is not on the screen" lives
 * here: no tabs, no body, and whatever the feature stands in an empty column
 * takes its place (the column of work says what can be opened in it; a column
 * with nothing to say is not drawn at all, see `visibility.ts`).
 */
const active = computed(() => (props.leaf.minimized === true ? null : props.leaf.activePanel))

/**
 * The tabs that are drawn. The one being dragged is in the user's hand, and
 * leaving a copy of it in the strip is what made the gesture unreadable.
 * See G2.
 */
const shownTabs = computed(() =>
  props.leaf.minimized === true
    ? []
    : props.leaf.panels.filter((panelId) => panelId !== workspace.dragging.value)
)

/**
 * The arrow keys walk the strip, as they do in any tab strip (U09).
 *
 * Walking is not choosing: Enter and Space open the tab that was walked to,
 * because a panel reads a relation when it is shown and arrowing past four of
 * them would ask the server for all four.
 */
function walkTabs(event: KeyboardEvent) {
  const step: Record<string, (at: number, count: number) => number> = {
    ArrowRight: (at, count) => (at + 1) % count,
    ArrowLeft: (at, count) => (at - 1 + count) % count,
    Home: () => 0,
    End: (_at, count) => count - 1,
  }
  const move = step[event.key]
  if (move === undefined) return
  const tabs = tabElements.value
  const at = tabs.indexOf(document.activeElement as HTMLElement)
  if (at === -1) return
  event.preventDefault()
  tabs[move(at, tabs.length)]?.focus()
}

/**
 * A column keeps its tabs on one line. When they do not fit, names give way
 * one tab at a time, the tab opened longest ago first, and the name moves into
 * the hover text; the active tab keeps its name. Only when every other tab is
 * an icon and the line still does not fit do the tabs wrap, and then names
 * come back while doing so adds no line the icons did not already need. The
 * connections column has a single tab and is left as it was.
 */
const fits = computed(() => props.leaf.accepts !== "sources")
const tabsElement = ref<HTMLElement | null>(null)
const iconOnly = ref<ReadonlySet<PanelId>>(new Set())
const wraps = ref(false)

let fitting = false
let fitAgain = false
let fittedWidth = -1

const overflows = (strip: HTMLElement) => strip.scrollWidth > strip.clientWidth + 1

/** The lines the tabs stand on, counted from where the browser put them. */
const lineCount = () => new Set(tabElements.value.map((tab) => tab.offsetTop)).size

/**
 * Names are taken away one at a time and the strip measured after each, since
 * how wide a name is depends on the font and only the browser knows it. Each
 * step lands before the frame is painted, so the steps are never seen.
 */
async function fitTabs() {
  const strip = tabsElement.value
  if (!fits.value || strip === null) return
  if (fitting) {
    fitAgain = true
    return
  }
  fitting = true
  try {
    iconOnly.value = new Set()
    wraps.value = false
    await nextTick()
    if (namesExpanded.value) {
      // Every name stays: the strip wraps onto new lines from the start,
      // the wrap the fit below only reaches once every other tab is an icon.
      wraps.value = true
    } else {
      for (const panelId of namesGiveWay(shownTabs.value, props.leaf.recent ?? [], active.value)) {
        if (!overflows(strip)) break
        iconOnly.value = new Set([...iconOnly.value, panelId])
        await nextTick()
      }
      wraps.value = overflows(strip)
      await nextTick()
      if (wraps.value) {
        // The lines are paid for either way, so spend them on names again: the
        // tab spared longest first, while no name adds a line beyond the count
        // the icons needed. A line left short by a wide tab wrapping off it
        // then stands full of names rather than empty.
        const lines = lineCount()
        for (const panelId of namesComingBack(
          shownTabs.value,
          props.leaf.recent ?? [],
          active.value
        )) {
          const restored = new Set(iconOnly.value)
          restored.delete(panelId)
          iconOnly.value = restored
          await nextTick()
          if (lineCount() > lines) {
            iconOnly.value = new Set([...iconOnly.value, panelId])
            await nextTick()
          }
        }
      }
    }
    fittedWidth = strip.clientWidth
  } finally {
    fitting = false
  }
  if (fitAgain) {
    fitAgain = false
    await fitTabs()
  }
}

// Only a change of width refits: wrapping changes the height, and refitting on
// that would undo the wrap and start again. Absent where nothing lays out.
const tabsObserver = typeof ResizeObserver === "undefined"
  ? null
  : new ResizeObserver(() => {
      if (tabsElement.value !== null && tabsElement.value.clientWidth !== fittedWidth) void fitTabs()
    })
watch(tabsElement, (strip, previous) => {
  if (previous) tabsObserver?.unobserve(previous)
  if (strip) tabsObserver?.observe(strip)
})
watch(
  () => [active.value, ...shownTabs.value.map((panelId) => workspace.lookOf(panelId).title)].join("\n"),
  () => void fitTabs()
)
// Toggling the names refits at once: the observer below only watches width,
// and expanding changes the height (more lines), not the width.
watch(
  () => tabNames?.expanded.value,
  () => void fitTabs()
)
watch(iconOnly, (tabs) => tabNames?.reportIconTabs(props.leaf.id, tabs.size > 0))
onBeforeUnmount(() => {
  tabsObserver?.disconnect()
  tabNames?.reportIconTabs(props.leaf.id, false)
})

/** A pinned section with nothing in it: the feature says what stands there. */
const empty = computed(() => (active.value === null ? workspace.emptyOf(props.leaf.accepts ?? null) : null))

/**
 * What a collapsed section keeps on screen, if the feature offers anything.
 *
 * Asked of the panel that would be showing: a column pushed aside can still be
 * worth reaching - a strip of connections is a way back into one of them - and
 * what deserves that width is not the engine's to decide.
 */
const collapsedBody = computed(() =>
  active.value === null ? null : workspace.collapsedOf(active.value)
)

/**
 * What stands in the head instead of the tabs, where the feature offers it.
 *
 * Only while the section holds that one panel: a second one would need a tab
 * to be chosen by, and the head would then be one panel's row sitting over
 * another's body.
 */
const head = computed(() =>
  props.leaf.collapsed || props.leaf.panels.length !== 1 || active.value === null
    ? null
    : workspace.headOf(active.value)
)

/** A cross closes one tab; this closes the rest. */
const closableOthers = computed(
  () =>
    shownTabs.value.filter(
      (panelId) => panelId !== active.value && workspace.lookOf(panelId).closable !== false
    ).length
)

/**
 * The section as a drop target: the strip and the body, measured now.
 *
 * Not a computed, for the reason WorkspaceNode gives about its own length:
 * a rectangle is not reactive, so a memoised one would answer with where the
 * section used to be.
 */
function rects(): SectionRects | null {
  if (element.value === null) return null
  const leaf = element.value.getBoundingClientRect()
  const height = stripElement.value?.getBoundingClientRect().height ?? 0
  stripHeight.value = height
  return {
    strip: { left: leaf.left, top: leaf.top, width: leaf.width, height },
    body: {
      left: leaf.left,
      top: leaf.top + height,
      width: leaf.width,
      height: leaf.height - height,
    },
  }
}

function onPointerMove(event: PointerEvent) {
  if (workspace.dragging.value === null) {
    zone.value = null
    insertion.value = null
    return
  }
  const measured = rects()
  if (measured === null) return
  // Null for a section that refuses what is being dragged, and the overlay
  // draws nothing for null: the only thing this screen says about a refusal
  // is that it does not offer. See P1.
  zone.value = dropZoneFor(
    measured,
    event.clientX,
    event.clientY,
    workspace.admissionOf(props.leaf.id)
  )
  // Measured now rather than kept: the tabs move as one of them is taken out
  // of the strip, and a remembered rectangle would mark where a tab used to be.
  insertion.value =
    zone.value === "center"
      ? insertionAt(
          tabElements.value.map((tab) => tab.getBoundingClientRect()),
          event.clientX
        )
      : null
}

function onPointerUp() {
  // Unconditional: a press that never became a drag is forgotten here too,
  // or the next movement of the pointer would begin one with no button held.
  workspace.endDrag(props.leaf.id, zone.value, insertion.value ?? undefined)
  zone.value = null
  insertion.value = null
}

/**
 * Pressing a tab begins a possible drag, and nothing else. It becomes one only
 * once the pointer has moved far enough to mean it - see G1. Activating is
 * left to the click that follows a press which did not become a drag, which is
 * also what lets the keyboard reach a tab, since Enter on a button raises
 * click and never pointerdown.
 */
function onTabPointerDown(event: PointerEvent, panelId: string) {
  if (event.button !== 0) return
  workspace.focus(props.leaf.id)
  workspace.press(panelId, event.clientX, event.clientY)
}

/** What a collapsed handle says it will bring back. */
const collapsedTitle = computed(() => {
  if (!props.leaf.collapsed) return t("layout.leaf.hide")
  const first = props.leaf.activePanel ?? props.leaf.panels[0] ?? null
  const title = first === null ? null : workspace.lookOf(first).title
  return title === null ? t("layout.leaf.show_this_section") : t("layout.leaf.show", { title })
})

/**
 * What the head of this section offers: to narrow it, to put it aside, or
 * nothing at all.
 *
 * Read off what is already known rather than off the role, which the engine
 * does not read (D12). A section holding nothing is a column that exists to
 * say what could be opened in it — pushing that aside leaves the screen
 * saying less and nothing gained, so it offers neither gesture. A section
 * whose panel has something worth forty pixels narrows to those forty; one
 * that has not is put on the bar whole, because forty pixels of empty strip
 * is room spent on a handle.
 */
const handle = computed<"collapse" | "aside" | "none">(() => {
  if (!props.collapsible) return "none"
  const panel = active.value
  if (panel === null) return "none"
  if (workspace.collapsedOf(panel) !== null) {
    // The feature's chrome owns the first section's chevron (the application
    // header): a second button for the same gesture would only double it.
    if (workspace.hideFirstCollapse && workspace.firstLeafId.value === props.leaf.id) return "none"
    return "collapse"
  }
  return workspace.sectionLookOf(props.leaf.accepts ?? null) === null ? "collapse" : "aside"
})

/**
 * The handle an empty section will offer, drawn off.
 *
 * Read off its role the way `handle` reads a panel without one (above): a
 * section the feature can name is put aside, one it cannot is narrowed. It
 * is drawn rather than omitted so an empty head carries the same pair as a
 * head with tabs — close-others, already off, and its handle — instead of
 * the handle appearing only once a first tab opens and everything beside
 * close-others moves. Pressing it does nothing: there is nothing to put
 * aside yet.
 */
const emptyHandle = computed<"collapse" | "aside" | "none">(() => {
  if (
    !props.collapsible ||
    props.leaf.panels.length > 0 ||
    props.leaf.collapsed ||
    props.leaf.minimized === true
  ) {
    return "none"
  }
  if (workspace.hideFirstCollapse && workspace.firstLeafId.value === props.leaf.id) return "none"
  return workspace.sectionLookOf(props.leaf.accepts ?? null) === null ? "collapse" : "aside"
})

/**
 * Whether the head has any command at all. An empty box still takes the
 * strip's gap, and a head of the feature's own then stood two pixels narrower
 * than the same head drawn in another space.
 */
const hasCommands = computed(
  () => (!props.leaf.collapsed && head.value === null) || handle.value !== "none"
)

/** What the bar will call this section once it is on it. */
const asideTooltip = computed(() => {
  const title = workspace.sectionLookOf(props.leaf.accepts ?? null)?.title
  return title === undefined ? t("layout.leaf.put_this_section_aside") : t("layout.leaf.put_aside", { title })
})

/** What will be lit: where the panel ends up, not which zone the pointer is in. */
const shape = computed(() => dropShape(zone.value, props.leaf.panels.length === 0))

const overlayStyle = computed((): CSSProperties => {
  if (shape.value === "none") return { display: "none" }
  if (shape.value === "strip") {
    // The head of the section, exactly as tall as it is drawn: the panel joins
    // the tabs, so the tabs are what lights up.
    return {
      position: "absolute",
      left: "0",
      top: "0",
      width: "100%",
      height: `${String(stripHeight.value)}px`,
    }
  }
  const box: Record<DropZone, Record<string, string>> = {
    left: { left: "0", top: "0", width: "50%", height: "100%" },
    right: { left: "50%", top: "0", width: "50%", height: "100%" },
    top: { left: "0", top: "0", width: "100%", height: "50%" },
    bottom: { left: "0", top: "50%", width: "100%", height: "50%" },
    center: { left: "0", top: "0", width: "100%", height: "100%" },
  }
  return { position: "absolute", ...box[zone.value ?? "center"] }
})
</script>

<template>
  <div
    ref="element"
    class="workspace-leaf"
    :data-testid="`workspace-leaf-${leaf.id}`"
    @pointerdown="workspace.focus(leaf.id)"
    @pointermove="onPointerMove"
    @pointerup="onPointerUp"
    @pointerleave="zone = null; insertion = null"
  >
    <div
      v-if="!leaf.collapsed || handle !== 'none'"
      ref="stripElement"
      class="workspace-leaf__strip"
      :class="{ 'workspace-leaf__strip--head': head !== null, 'workspace-leaf__strip--collapsed': leaf.collapsed }"
    >
      <component
        :is="head"
        v-if="head !== null"
        class="workspace-leaf__head"
      />
      <!-- A collapsed section is twenty-eight pixels wide, and a tab strip
           with `overflow: hidden` would push the handle that brings it back
           off the end of it. So a collapsed section shows the handle and
           nothing else. See the spec, S11. Where the feature owns that
           handle itself, the strip stands down wholly and only the rail
           below remains. -->
      <!-- A tab strip, and said to be one: the tabs were a row of buttons
           that named no relation between them, so nothing announced which was
           showing and Tab walked through every one and every close button on
           the way past (U09). -->
      <div
        v-else-if="!leaf.collapsed"
        ref="tabsElement"
        class="workspace-leaf__tabs"
        :class="{
          'workspace-leaf__tabs--fit': fits,
          'workspace-leaf__tabs--wrap': fits && wraps,
        }"
        role="tablist"
        :aria-label="t('layout.leaf.open_tabs')"
        @keydown="walkTabs"
      >
        <template
          v-for="(panelId, index) in shownTabs"
          :key="panelId"
        >
          <!-- Where the tab in the hand would land. Drawn before the tab it
               would come before, and after the last one when it goes at the
               end, so the strip says what the release will do. -->
          <span
            v-if="insertion === index"
            class="workspace-leaf__insertion"
            data-testid="workspace-tab-insertion"
          />
          <div
            ref="tabElements"
            role="tab"
            :aria-selected="panelId === active"
            :tabindex="panelId === active ? 0 : -1"
            :aria-label="workspace.lookOf(panelId).title"
            class="workspace-leaf__tab"
            :class="{
              'workspace-leaf__tab--active': panelId === active,
              'workspace-leaf__tab--icon': fits && iconOnly.has(panelId),
            }"
            :style="panelColorStyle(workspace.lookOf(panelId).color)"
            :data-testid="`workspace-tab-${panelId}`"
            @pointerdown="onTabPointerDown($event, panelId)"
            @click="workspace.activate(panelId)"
            @keydown.enter.self.prevent="workspace.activate(panelId)"
            @keydown.space.self.prevent="workspace.activate(panelId)"
          >
            <!-- Never a button: what a panel does is in its own row of
                 commands (D112). -->
            <span
              class="workspace-leaf__icon"
              :data-testid="`workspace-tab-icon-${panelId}`"
            >
              <q-icon
                :name="workspace.lookOf(panelId).icon"
                size="var(--dp-icon-sm)"
              />
              <AppTooltip v-if="fits && iconOnly.has(panelId)">
                {{ iconOnlyHover(workspace.lookOf(panelId)) }}
              </AppTooltip>
              <AppTooltip v-else-if="workspace.lookOf(panelId).iconTooltip">
                {{ workspace.lookOf(panelId).iconTooltip }}
              </AppTooltip>
            </span>
            <span class="workspace-leaf__title">{{ workspace.lookOf(panelId).title }}</span>
            <span
              v-if="workspace.lookOf(panelId).subtitle"
              class="workspace-leaf__subtitle"
            >{{ workspace.lookOf(panelId).subtitle }}</span>
            <span
              v-if="workspace.lookOf(panelId).closable !== false"
              class="workspace-leaf__close"
              :data-testid="`workspace-close-${panelId}`"
              role="button"
              :tabindex="panelId === active ? 0 : -1"
              :aria-label="t('layout.leaf.close', { title: workspace.lookOf(panelId).title })"
              @click.stop="workspace.requestClose(panelId)"
              @keydown.enter.stop.prevent="workspace.requestClose(panelId)"
              @keydown.space.stop.prevent="workspace.requestClose(panelId)"
              @pointerdown.stop
            >
              <q-icon
                name="close"
                size="var(--dp-icon-sm)"
              />
            </span>
          </div>
        </template>
        <!-- And the last place of all, which no tab comes before. -->
        <span
          v-if="insertion === shownTabs.length && shownTabs.length > 0"
          class="workspace-leaf__insertion"
          data-testid="workspace-tab-insertion"
        />
      </div>

      <!-- The head's commands are the kit's, in the size and look of the panel
           at the foot of the screen, whose Hide is the gesture of putting a
           column aside. Close the other tabs is always there over tabs, and
           off while no other tab could close: a command that came with the
           second tab moved what stood beside it. A head of the feature's own
           has no tabs, and no such command. -->
      <span
        v-if="hasCommands"
        class="workspace-leaf__commands"
      >
        <AppIconButton
          v-if="!leaf.collapsed && head === null"
          :icon="appIcons.clearAll"
          :tooltip="t('layout.leaf.close_others')"
          :disable="closableOthers === 0"
          :data-testid="`workspace-close-others-${leaf.id}`"
          @click="workspace.closeOthers(leaf.id)"
        />

        <AppIconButton
          v-if="handle === 'collapse'"
          :icon="leaf.collapsed ? appIcons.chevronRight : appIcons.chevronLeft"
          :tooltip="collapsedTitle"
          :data-testid="`workspace-collapse-${leaf.id}`"
          @click="workspace.toggleCollapse(leaf.id)"
        />

        <!-- Off the screen and onto the bar, the gesture a window has. -->
        <AppIconButton
          v-else-if="handle === 'aside'"
          :icon="appIcons.remove"
          :tooltip="asideTooltip"
          :data-testid="`workspace-aside-${leaf.id}`"
          @click="workspace.putAside(leaf.id)"
        />

        <!-- The handle an empty section will offer, drawn off: see
             `emptyHandle`. -->
        <AppIconButton
          v-else-if="emptyHandle === 'collapse'"
          :icon="appIcons.chevronLeft"
          :tooltip="collapsedTitle"
          disable
          :data-testid="`workspace-collapse-${leaf.id}`"
        />
        <AppIconButton
          v-else-if="emptyHandle === 'aside'"
          :icon="appIcons.remove"
          :tooltip="asideTooltip"
          disable
          :data-testid="`workspace-aside-${leaf.id}`"
        />
      </span>
    </div>

    <!-- Collapsed, and the feature had something for that width. -->
    <div
      v-if="leaf.collapsed"
      class="workspace-leaf__rail"
    >
      <component
        :is="collapsedBody"
        v-if="collapsedBody"
      />
    </div>

    <WorkspacePanelTarget
      v-else
      class="workspace-leaf__body"
      :target-id="leaf.id"
      :panel-id="active"
    >
      <component
        :is="empty"
        v-if="empty"
      />
    </WorkspacePanelTarget>

    <div
      v-if="workspace.dragging.value !== null"
      class="workspace-leaf__overlay"
      data-testid="workspace-dropzone"
    >
      <div
        class="workspace-leaf__zone"
        :class="`workspace-leaf__zone--${shape}`"
        :style="overlayStyle"
      />
    </div>
  </div>
</template>

<style scoped>
/* A card: its own ground, its own edge, its own corners. What separates two
   of them is the space between, which is also what is dragged to resize
   them — see WorkspaceSeparator. The same frame as AppCardFrame, written out
   here because this root carries the drag handlers and is measured. */
.workspace-leaf {
  position: relative;
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
  overflow: hidden;
  box-sizing: border-box;
  /* Changing this changes --dp-workspace-card-edges, which counts it. */
  border: 1px solid var(--dp-border);
  border-radius: var(--dp-radius-panel);
  background: var(--dp-surface);
}
.workspace-leaf__strip {
  display: flex;
  align-items: flex-start;
  gap: var(--dp-space-half);
  padding: var(--dp-space-half) var(--dp-space-1) var(--dp-space-half) var(--dp-space-2);
  /* The head every card has (AppCardHead). */
  border-bottom: 1px solid var(--dp-border);
  background: var(--dp-card-head);
  /* The head of a column is one height whatever stands in it: a column with a
     tab beside one with only its handles put the line under them at two
     different heights, which reads as a broken layout rather than as an empty
     one. A floor and not a fixed height, because tabs still wrap onto a
     second line. */
  min-height: var(--dp-tab-strip-height);
}
/* A height and not a floor, as in AppCardHead: a dense button is 32px, and
   grown around one with the padding a tab has, this head stood lower than the
   one in the column beside it. */
.workspace-leaf__strip--head {
  align-items: center;
  box-sizing: border-box;
  height: var(--dp-tab-strip-height);
  padding-top: 0;
  padding-bottom: 0;
}
.workspace-leaf__head {
  flex: 1;
  min-width: 0;
}
/* The room above the line and no more, as in AppCardHead: a dense button is
   32px, and grown around one with the padding a tab has, this head stood
   lower than the one in the column beside it. So the commands give the
   strip's padding back and overhang it instead. */
.workspace-leaf__commands {
  flex: none;
  display: flex;
  align-items: center;
  gap: var(--dp-space-1);
  height: calc(var(--dp-tab-strip-height) - 1px);
  margin: calc(-1 * var(--dp-space-half)) 0;
}
.workspace-leaf__strip--head .workspace-leaf__commands {
  margin: 0;
}
/* A collapsed column is forty pixels, and its handle is a whole button: the
   strip's side padding would push it past the edge. */
.workspace-leaf__strip--collapsed {
  justify-content: center;
  padding-inline-end: 0;
  padding-inline-start: 0;
}
/* Tabs wrap onto a second line rather than running off the end of the strip:
   a tab that cannot be seen cannot be reached, and a section is only ever as
   wide as the column it is in. The handles keep their place at the end
   because they are laid out beside the whole block of tabs, not inside it. */
.workspace-leaf__tabs {
  display: flex;
  align-items: center;
  gap: var(--dp-space-half);
  flex: 1;
  min-width: 0;
  flex-wrap: wrap;
}
/* The catalog column: one line, the tabs at their full width so that running
   out of room shows as overflow, which is what switches to icons. */
.workspace-leaf__tabs--fit {
  flex-wrap: nowrap;
  overflow: hidden;
}
.workspace-leaf__tabs--fit .workspace-leaf__tab {
  flex: none;
}
/* Icons that still do not fit wrap onto the next line, as the tabs elsewhere. */
.workspace-leaf__tabs--wrap {
  flex-wrap: wrap;
  overflow: visible;
}
.workspace-leaf__tabs--wrap .workspace-leaf__tab--active {
  flex: 0 1 auto;
}
.workspace-leaf__tab--icon .workspace-leaf__title,
.workspace-leaf__tab--icon .workspace-leaf__subtitle,
.workspace-leaf__tab--icon .workspace-leaf__close {
  display: none;
}
/* Where the tab would land: a line between two tabs, the same colour the drop
   zone of a whole section is outlined with. */
.workspace-leaf__insertion {
  flex: none;
  align-self: stretch;
  width: 2px;
  margin: var(--dp-space-half) 0;
  border-radius: 1px;
  background: var(--dp-dropzone-border);
}

/* One shape for every tab. A connection with no colour of its own is drawn
   in the plain one rather than in no colour at all: whether somebody has
   chosen a colour is not something the size and form of a tab should say, and
   a strip of half-filled and half-transparent tabs read as two kinds of
   thing. The colour is the only difference the choice makes, and the plain
   fill is the same one a row of the connections carries. */
.workspace-leaf__tab {
  display: flex;
  align-items: center;
  gap: var(--dp-space-1);
  box-sizing: border-box;
  height: var(--dp-tab-height);
  padding: 0 var(--dp-space-2);
  border: none;
  border-radius: var(--dp-radius-control);
  /* The tab being read is filled with the connection's colour and the others
     carry the same colour said quietly (D186). Filled alike, the two tabs of
     one connection differed by a 3px line in the colour of the panel under
     them, and nobody could tell which one was showing. */
  background: var(--dp-panel-quiet, var(--dp-panel-plain-quiet));
  /* A native button takes its colour from the browser, which is black, and
     `font: inherit` does not carry colour with it. Black on a dark panel is
     an invisible tab. */
  color: var(--dp-text);
  font: inherit;
  /* The same weight whether or not this is the tab being read: bold text is
     wider, so a weight that changed with the state moved every tab beside it
     at the moment one was pressed. What marks the active one is its fill and
     the line under it, which cost no room. */
  font-weight: 500;
  cursor: pointer;
  white-space: nowrap;
  /* In a column narrower than the tab, the name gives way before the tab
     spills over the handles at the end of the strip. */
  min-width: 0;
  max-width: 100%;
  /* A tab drag must not select text and turn the next drag into a native one. */
  user-select: none;
}
.workspace-leaf__tab--active {
  background: var(--dp-panel-background, var(--dp-panel-plain));
  color: var(--dp-panel-foreground, var(--dp-text));
  box-shadow: inset 0 -3px currentColor;
}
.workspace-leaf__tab:focus-visible,
.workspace-leaf__close:focus-visible {
  outline: 2px solid var(--dp-focus-border);
  outline-offset: 2px;
}
.workspace-leaf__icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex: none;
}
.workspace-leaf__title {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  max-width: var(--dp-width-name);
}
/* Whose tab this is. It goes first when the room runs out: the name of the
   node is what is being looked for, and this only tells two alike apart. */
.workspace-leaf__subtitle {
  overflow: hidden;
  text-overflow: ellipsis;
  min-width: 0;
  max-width: 96px;
  color: var(--dp-text-muted);
}
.workspace-leaf__tab--active .workspace-leaf__subtitle {
  color: var(--dp-panel-foreground, var(--dp-text-muted));
}
/* The tabs take the room, so the handles sit at the end without a margin of
   their own - which two of them beside each other would fight over. */
.workspace-leaf__rail {
  flex: 1;
  min-height: 0;
  overflow-x: hidden;
  overflow-y: auto;
}
/* A box of fixed height, not a scroller: what stands and what moves inside a
   panel is the panel's own business — the engine has no notion of a panel
   header to keep still. See the spec, S10. */
.workspace-leaf__body {
  flex: 1;
  min-height: 0;
  overflow: hidden;
}
.workspace-leaf__overlay {
  /* Purely a visual drop-target hint: the leaf's own pointerup/pointermove
     handlers do the real work, and this sits on top of the whole leaf
     (tab strip included). Without pointer-events: none it swallows the
     pointerup/click of whatever it happens to cover the instant a tab
     press starts a drag - which included the close button on its own tab. */
  position: absolute;
  inset: 0;
  pointer-events: none;
  /* Over everything the panel draws, a sticky table heading included: a
     heading declares a layer of its own, so an overlay that declared none was
     painted over by it and the column names stood outside the drop zone.
     What each layer is worth is in `shared/ui/layers.css`. */
  z-index: var(--dp-layer-overlay);
}
.workspace-leaf__zone {
  background: var(--dp-dropzone);
  border: 2px solid var(--dp-dropzone-border);
  border-radius: var(--dp-radius-control);
}
</style>
