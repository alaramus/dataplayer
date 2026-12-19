<script setup lang="ts">
import { appIcons } from "@/shared/ui"
import { computed, nextTick, ref, watch } from "vue"

import { isFolderKind, levelPath } from "@/features/catalog/nodes"
import type { ListNode } from "@/features/catalog/nodes"
import { copyText } from "@/shared/clipboard"
import { t } from "@/shared/i18n"
import { AppCheckbox, AppEmptyState, AppIconButton, AppSpinner, toneFill, useToast } from "@/shared/ui"

/**
 * One level of a catalog, as a list.
 *
 * The row says what it is and what it holds; the tick box says what an action
 * will be done to. Two gestures, because a directory has to be picked without
 * being walked into — see the spec, S5.
 */
const props = defineProps<{
  items: ListNode[]
  checked: string[]
  /** The kinds a tick box is drawn for; null draws one everywhere. */
  tickable?: Set<string> | null
  /**
   * The list has no tick column at all: no head to tick everything from and
   * no stand-in where a box would have been. Named in the negative because an
   * absent boolean prop is false.
   */
  noTicks?: boolean
  loading: boolean
  /**
   * Whether to name the grouping a row came from. It says nothing while only
   * one grouping is on, and in a column this narrow it costs the name of the
   * row it stands beside.
   */
  showGroup?: boolean
  /** What the current node is, so an empty level can say so. */
  emptyText?: string
  /**
   * Whether there is a level above this one.
   *
   * The way back is the first row of the list, as it is in every other
   * explorer, rather than a button in the head: it is a place among the
   * places, and the hand is already in the list. See the spec, S5.
   */
  hasParent?: boolean
  /**
   * Which rows to point at: the one arrived at from the tab of a table that
   * lives in it, or what an action has just made here (D536).
   *
   * Apart from `checked`, and marked differently: a tick means an action will
   * be done to the row, this means "here it is". Null, or ids this level does
   * not hold, mark nothing.
   */
  revealed?: ReadonlySet<string> | null
  /**
   * The mark of the connection this level belongs to, drawn in the tick column
   * of a row that has no box to tick: a report, a section of reports or a level
   * the catalog draws.
   */
  sourceIcon?: string
}>()

const root = ref<HTMLElement | null>(null)
const toast = useToast()

/**
 * What a row's copy button puts in the clipboard: a file's or a folder's path
 * from the root of its connection, in the form the head's path copy writes,
 * and anything else's name. A file name alone is rarely what is pasted.
 */
function copiesPath(node: ListNode): boolean {
  // A list with no tick column is a source nothing can be done to, and every
  // source of files renames and deletes: its folders are a market's or a
  // quote asset's, named rather than placed (D323).
  return !props.noTicks && (node.kind === "file" || isFolderKind(node.kind))
}

function copiedText(node: ListNode): string {
  return copiesPath(node) ? levelPath(node.id) : node.label
}

function copyTooltip(node: ListNode): string {
  return copiesPath(node)
    ? t("catalog.list.copy_path", { name: node.label })
    : t("catalog.list.copy_name", { name: node.label })
}

/**
 * The name or path of a row, in the clipboard.
 *
 * The gesture lives on the icon rather than in a column of its own: a control
 * wanted only on the row under the pointer must not cost every row the width,
 * and the icon is already the one place on a row that says nothing a reader
 * needs while they are reaching for it.
 */
async function copyName(node: ListNode) {
  const text = copiedText(node)
  try {
    await copyText(text, { from: "catalog" })
    toast.success(t("catalog.list.copied", { name: text }))
  } catch {
    toast.error(t("catalog.list.copy_refused"))
  }
}

/**
 * Bring the first pointed-at row into view: of several, the one the eye
 * reaches first reading down.
 *
 * After the next render: the row may have arrived in the same change that
 * named it, when the level was read because the catalog had just been opened.
 * "nearest" and not "center" — a row already on screen must not make the list
 * jump.
 */
watch(
  () => props.revealed,
  async (ids) => {
    if (ids === null || ids === undefined || ids.size === 0) return
    await nextTick()
    root.value?.querySelector('[data-revealed="true"]')?.scrollIntoView({ block: "nearest" })
  },
  { immediate: true }
)

const emit = defineEmits<{
  open: [node: ListNode]
  /**
   * One row, ticked or unticked. The new set is not computed here: `checked`
   * is a prop, and a prop only catches up on the next render — two ticks
   * inside one frame would both be computed from the same stale list and the
   * first would be lost.
   */
  toggle: [id: string, on: boolean]
  "toggle-all": [on: boolean]
  up: []
}>()

function tickableNode(node: ListNode): boolean {
  return props.tickable === null || props.tickable === undefined || props.tickable.has(node.kind)
}

/**
 * The rows that are the source's own: what can be ticked, counted and copied.
 * A section of reports, a report and a level the source draws only to sort its
 * nodes — Kafka's Topics — are none of the three: they are the catalog's way
 * around the source, not names in it.
 */
const ownItems = computed(() => props.items.filter(tickableNode))

/**
 * Whether a row's name is offered for copying: the source's own rows. Without
 * a tick column nothing says which those are but the kind, and a report or a
 * section of them is the catalog's way around the source.
 */
function copyable(node: ListNode): boolean {
  return props.noTicks ? node.kind !== "report" : tickableNode(node)
}

const allChecked = computed(() => {
  const ticking = ownItems.value
  return ticking.length > 0 && ticking.every((node) => props.checked.includes(node.id))
})

const someChecked = computed(() => props.checked.length > 0 && !allChecked.value)

/**
 * What the level holds, and how much of it an action would be done to.
 *
 * The tally of ticks is of the whole level rather than of what the filter
 * leaves showing: a filter hides rows, it does not untick them, and the number
 * in brackets has to be the number the menu above would act on.
 */
const countLabel = computed(() => {
  // Before the level is read there is nothing to count, and "0 items" beside
  // the spinner said the level was empty.
  if (props.loading) return t("catalog.list.reading")
  const count = ownItems.value.length
  const total = t("catalog.count.item", { n: count }, count)
  if (props.checked.length === 0) return total
  return t("catalog.list.selected", { total, n: props.checked.length })
})

</script>

<template>
  <div
    ref="root"
    class="catalog-list"
  >
    <!-- Nothing to tick, nothing to count: a level of reports or of the
         catalog's own sections has neither, and "4 items" beside a box that
         ticks nothing was a promise the level could not keep. -->
    <div
      v-if="!noTicks && (loading || ownItems.length > 0)"
      class="catalog-list__head"
    >
      <AppCheckbox
        :model-value="allChecked"
        :indeterminate="someChecked"
        dense
        :aria-label="t('catalog.list.select_all')"
        data-testid="catalog-check-all"
        @update:model-value="emit('toggle-all', $event)"
      />
      <span
        class="catalog-list__count"
        data-testid="catalog-count"
      >{{ countLabel }}</span>
    </div>

    <AppSpinner v-if="loading" />

    <div
      v-else
      class="catalog-list__rows"
      :class="{ 'catalog-list__rows--no-ticks': noTicks }"
      data-testid="catalog-list"
    >
      <!-- Above everything, and above the empty state too: a folder with
           nothing in it is exactly where the way back matters most. -->
      <div
        v-if="hasParent"
        role="button"
        tabindex="0"
        class="catalog-list__row catalog-list__row--up"
        data-testid="catalog-up"
        @click="emit('up')"
        @keydown.enter="emit('up')"
        @keydown.space.prevent="emit('up')"
      >
        <!-- A tick box that is there and cannot be seen, rather than a spacer
             of a guessed width: this row has nothing to tick but has to line
             up with the rows that do, and only the control itself knows how
             wide it is. Hidden by visibility, so it is out of the tab order
             as well as out of sight. -->
        <span
          v-if="!noTicks"
          class="catalog-list__tick-space"
          aria-hidden="true"
        >
          <AppCheckbox
            :model-value="false"
            dense
          />
        </span>
        <q-icon
          name="drive_folder_upload"
          size="var(--dp-icon-sm)"
        />
        <span class="catalog-list__name">..</span>
      </div>

      <AppEmptyState
        v-if="items.length === 0"
        class="catalog-list__empty"
        :text="emptyText ?? t('catalog.list.empty')"
      />

      <!-- A div and not a button: the row carries a tick box of its own, and a
           button inside a button is markup no browser agrees about. -->
      <div
        v-for="node in items"
        :key="node.id"
        role="button"
        tabindex="0"
        :aria-label="t('catalog.list.open', { name: node.label })"
        class="catalog-list__row"
        :class="{
          'catalog-list__row--checked': checked.includes(node.id),
          'catalog-list__row--revealed': revealed?.has(node.id) === true,
          'catalog-list__row--sentence': node.kind === 'report',
          'catalog-list__row--container': node.kind === 'container',
        }"
        :data-testid="`catalog-node-${node.label}`"
        :data-revealed="revealed?.has(node.id) === true ? 'true' : undefined"
        @click="emit('open', node)"
        @keydown.enter="emit('open', node)"
        @keydown.space.prevent="emit('open', node)"
      >
        <span
          v-if="!noTicks && !tickableNode(node)"
          class="catalog-list__tick-space catalog-list__tick-space--source"
          aria-hidden="true"
        >
          <AppCheckbox
            :model-value="false"
            dense
          />
          <q-icon
            v-if="sourceIcon"
            class="catalog-list__tick-icon"
            :name="sourceIcon"
            size="var(--dp-icon-sm)"
          />
        </span>
        <span
          v-else-if="!noTicks"
          @click.stop
        >
          <AppCheckbox
            :model-value="checked.includes(node.id)"
            dense
            :aria-label="t('catalog.list.select', { name: node.label })"
            :data-testid="`catalog-check-${node.label}`"
            @update:model-value="emit('toggle', node.id, $event)"
          />
        </span>

        <!-- The picture and the button that replaces it, one over the other
             and both 18px: swapping them must not move the name beside them. -->
        <span class="catalog-list__mark">
          <!-- A container is a dot: up or not. What it is doing is its view's
               to say, since an exit code alone cannot tell a stop from a crash. -->
          <span
            v-if="node.up !== undefined"
            class="catalog-list__icon catalog-list__state"
            role="img"
            :aria-label="t(node.up ? 'catalog.nodes.container_running' : 'catalog.nodes.container_stopped')"
            :data-testid="`catalog-state-${node.label}`"
            :data-up="node.up"
          >
            <span
              class="catalog-list__dot"
              :class="toneFill(node.up ? 'success' : 'error')"
            />
          </span>
          <q-icon
            v-else
            class="catalog-list__icon"
            :name="node.icon"
            size="var(--dp-icon-sm)"
          />
          <AppIconButton
            v-if="copyable(node)"
            class="catalog-list__copy"
            :icon="appIcons.copy"
            :tooltip="copyTooltip(node)"
            :data-testid="`catalog-copy-${node.label}`"
            @click.stop="copyName(node)"
            @keydown.enter.stop
            @keydown.space.stop
          />
        </span>
        <span class="catalog-list__name">{{ node.label }}</span>

        <span
          v-if="showGroup && node.group"
          class="catalog-list__group"
        >
          {{ node.group }}
        </span>
        <!-- Where a search found it, which only a search result carries. The
             name keeps the room it needs and this takes what is left (D76). -->
        <span
          v-if="node.location"
          class="catalog-list__location"
          :title="node.location"
        >
          {{ node.location }}
        </span>
        <!-- The hint is only on a caption that says nothing was counted: one
             word stands for a table nobody has analysed and for a view with
             no rows to count, and the column has room for neither reason. -->
        <span
          v-if="node.caption"
          class="catalog-list__caption"
          :title="node.captionHint"
          :data-testid="`catalog-caption-${node.label}`"
        >
          {{ node.caption }}
        </span>
      </div>
    </div>
  </div>
</template>

<style scoped>
.catalog-list {
  display: flex;
  flex-direction: column;
  min-height: 0;
  height: 100%;
  container: catalog-list / inline-size;
}
.catalog-list__head {
  display: flex;
  align-items: center;
  gap: var(--dp-space-2);
  padding: 0 var(--dp-space-2) var(--dp-space-half);
  border-bottom: 1px solid var(--dp-border-faint);
  flex: none;
}
.catalog-list__count {
  font-size: var(--dp-font-size-xs);
  color: var(--dp-text-muted);
}
.catalog-list__location {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: var(--dp-font-size-xs);
  color: var(--dp-text-muted);
}
/* One level, one set of columns. The list is a grid so that what a row says
   stands under what the row above it says; a row is still a box of its own,
   carrying the hover and the tick, so it takes the columns with `subgrid`
   rather than dissolving into the list.

   Every column but the name may shrink to nothing: a long path found by a
   search must not leave the name 5ch wide. */
.catalog-list__rows {
  flex: 1;
  min-height: 0;
  overflow: auto;
  scrollbar-gutter: stable;
  /* Reserve space for classic scrollbars before rows arrive, and a small
     inset between the last column and the bar. Small on purpose: a wider one
     was empty space in a narrow column; an overlay scrollbar may then sit
     over the edge of the counts. */
  padding-inline-end: var(--dp-space-1);
  display: grid;
  grid-template-columns:
    auto auto minmax(5ch, 1fr) minmax(0, auto) minmax(0, auto) minmax(0, auto);
  align-content: start;
  column-gap: var(--dp-space-2);
}
/* The same columns without the first: a row's first child is its mark. */
.catalog-list__rows--no-ticks {
  grid-template-columns:
    auto minmax(5ch, 1fr) minmax(0, auto) minmax(0, auto) minmax(0, auto);
}
.catalog-list__empty {
  grid-column: 1 / -1;
  padding: var(--dp-space-1) var(--dp-space-2);
}
.catalog-list__row {
  grid-column: 1 / -1;
  display: grid;
  grid-template-columns: subgrid;
  align-items: center;
  gap: var(--dp-space-2);
  /* A dense row (D185): the 20px line and 2px round it. */
  min-height: var(--dp-row-height-dense);
  box-sizing: border-box;
  padding: var(--dp-space-half) var(--dp-space-2);
  cursor: pointer;
  /* Every row carries the outline, transparent, so that taking the mark off
     fades rather than blinks: a colour cannot be transitioned out of a rule
     that is no longer applied. An outline takes no space, so this costs
     nothing on the rows that never carry a mark. */
  outline: 2px solid transparent;
  outline-offset: -2px;
  transition: outline-color 400ms ease;
}
@media (prefers-reduced-motion: reduce) {
  .catalog-list__row {
    transition: none;
  }
}
.catalog-list__row:hover {
  background: var(--dp-hover);
}
/* Where the keyboard is. The row already carries an outline for the reveal
   mark, so focus colours that one, in the one focus colour (D185) - at once
   rather than fading in, because a place is not an announcement (U06). */
.catalog-list__row:focus-visible {
  outline-color: var(--dp-focus-border);
  border-radius: var(--dp-radius-control);
  transition: none;
}
.catalog-list__row--checked {
  background: var(--dp-selected);
  box-shadow: var(--dp-selected-edge);
}
/* An outline and not a fill: a fill is what a tick already means here, and
   "an action will be done to this" and "here it is" are not the same thing.
   It comes off after a few seconds — held longer it stops saying "here it is"
   and starts reading as a state the row is in.

   In the colour of the tab the press came from: the connection's own where it
   has one, and the plain fill every tab carries where it has not. The two ends
   of one gesture, drawn the same. */
.catalog-list__row--revealed {
  outline-color: var(--dp-panel-background, var(--dp-panel-plain));
  border-radius: var(--dp-radius-control);
}
.catalog-list__tick-space {
  visibility: hidden;
}
/* A row the source does not own has no box to tick, but leaving the column
   blank read as a gap somebody forgot to fill. The hidden box still keeps the
   rows aligned - only the control knows the width the rows with one hold - and
   the connection's mark stands in its place, so the column says which source
   the row belongs to rather than looking like something missing. */
.catalog-list__tick-space--source {
  position: relative;
  display: inline-flex;
  align-items: center;
  visibility: visible;
}
.catalog-list__tick-space--source > .q-checkbox {
  visibility: hidden;
}
.catalog-list__tick-icon {
  position: absolute;
  inset: 0;
  width: var(--dp-icon-sm);
  height: var(--dp-icon-sm);
  margin: auto;
}
/* The icon of a row is also where its name is copied from. The button lies
   exactly over the picture, so the row under the pointer gains a gesture and
   loses no width, and nothing on the line moves when the pointer arrives. */
.catalog-list__mark {
  position: relative;
  flex: none;
  width: 18px;
  height: 18px;
}
.catalog-list__state {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 100%;
  height: 100%;
}
.catalog-list__dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
}
.catalog-list__copy {
  position: absolute;
  inset: 0;
  min-width: 0;
  min-height: 0;
  padding: 0;
  opacity: 0;
  /* Out of reach rather than merely invisible, or a click meant for the row
     would land on a button nobody can see. Keyboard focus brings both back,
     so the gesture is there for a keyboard as well as for a pointer; not
     focus as such, which a click leaves on the button after the pointer has
     gone. */
  pointer-events: none;
}
.catalog-list__copy :deep(.q-icon) {
  font-size: var(--dp-icon-sm);
}
.catalog-list__row:hover .catalog-list__copy,
.catalog-list__copy:has(:focus-visible),
.catalog-list__copy:focus-visible {
  opacity: 1;
  pointer-events: auto;
}
.catalog-list__row:hover .catalog-list__mark:has(.catalog-list__copy) .catalog-list__icon,
.catalog-list__mark:has(.catalog-list__copy:focus-visible) .catalog-list__icon,
.catalog-list__mark:has(.catalog-list__copy :focus-visible) .catalog-list__icon {
  opacity: 0;
}
/* The name comes first when there is not enough room: it is what the row is
   about, and the caption beside it is an aside. */
.catalog-list__name {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
/* Trap: an item aligned to one end of its grid track is as wide as its text,
   not as its track, and "~0 rows" spilled left over "public" in a narrow
   catalog. The cap keeps each inside its own column, where the ellipsis can
   work. */
.catalog-list__group,
.catalog-list__caption {
  min-width: 0;
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: var(--dp-font-size-xs);
  color: var(--dp-text-muted);
  white-space: nowrap;
}
/* Names of things, so their left edges line up; measurements, so their right
   edges do. */
/* Each aside keeps its own column whether or not the row before it has the
   other ones: a search result with a folder put its size a column to the
   right of the size of a row without one. */
.catalog-list__group {
  grid-column: 4;
  justify-self: start;
  border: 1px solid var(--dp-border);
  border-radius: var(--dp-radius-control);
  padding: 0 var(--dp-space-1);
}
.catalog-list__caption {
  grid-column: 6;
  justify-self: end;
}
.catalog-list__location {
  grid-column: 5;
}
/* A narrow catalog gives up the asides before the names: the schema first,
   which the head of the catalog already says, then the count. */
@container catalog-list (max-width: 300px) {
  .catalog-list__group,
  .catalog-list__row--sentence .catalog-list__caption {
    display: none;
  }
}
@container catalog-list (max-width: 220px) {
  .catalog-list__caption {
    display: none;
  }
}
/* A row whose caption is a line about the thing rather than a measurement
   in the shared column: a report's sentence — the line the source wrote
   about what its statement answers — and a container's image and ports,
   which run from "redis:8" to a name that fills the panel. Either in a
   column shared with "~8 rows" would set that column's width for every row
   in the list, truncating names whose own caption is still far away. So
   these rows lay themselves out and take the width they need, leaving the
   columns to the rows that have something to line up — a schema badge above
   all. Their names still start where the others do: the two things before
   it are a tick box and an 18px icon, on every row. */
.catalog-list__row--sentence,
.catalog-list__row--container {
  display: flex;
}
/* At the end of the row, where every other row's measurement is. Drawn right
   after the name it read as a second half of the name, which a line about
   what a report answers — or a container's image — is not; the auto margin
   puts it where the counts are without giving it a column they would have
   to share. */
.catalog-list__row--sentence .catalog-list__caption,
.catalog-list__row--container .catalog-list__caption {
  /* Shrinks far faster than the name beside it: the name is what the row is
     about, and a narrow panel should cut the aside rather than the subject. */
  flex: 0 100 auto;
  margin-inline-start: auto;
  padding-inline-start: var(--dp-space-3);
}
</style>
