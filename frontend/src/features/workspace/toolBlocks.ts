import type { Component } from "vue"

import QuickChatCommand from "@/features/ai/QuickChatCommand.vue"
import CopiesCommand from "@/features/copies/CopiesCommand.vue"
import SpaceSwitch from "@/features/dashboards/SpaceSwitch.vue"
import LogsCommand from "@/features/logs/LogsCommand.vue"
import NotesCommand from "@/features/notes/NotesCommand.vue"
import QueriesCommand from "@/features/queries/QueriesCommand.vue"
import SearchIndexCommand from "@/features/searchIndex/SearchIndexCommand.vue"
import ServicesCommand from "@/features/services/ServicesCommand.vue"
import TerminalCommand from "@/features/terminals/TerminalCommand.vue"
import TranslatorCommand from "@/features/translate/TranslatorCommand.vue"

import TabGroupList from "./TabGroupList.vue"
import TabGroupSave from "./TabGroupSave.vue"
import type { BlockSeat } from "./toolRails"
import type { TabGroupLibrary } from "./useTabGroups"

/** What a rail knows that a block may need. */
export interface RailContext {
  groups: TabGroupLibrary
  /**
   * The side of the screen the rail stands on. Not `onLeft`: a prop named
   * on + a capital is taken for a listener when it is bound from an object,
   * and never arrives.
   */
  side: "left" | "right"
}

export interface ToolBlock extends BlockSeat {
  component: Component
  /** The block's props, from what the rail it stands on knows. */
  props: (rail: RailContext) => Record<string, unknown>
  /** Several buttons, framed as one group under the pointer. */
  framed?: boolean
  /**
   * Drawn for a superuser alone. Left out by the rail rather than rendering
   * nothing, because an empty block still takes its padding (D184).
   */
  superuserOnly?: boolean
}

/**
 * Everything the side rails can hold (workspace.md, Tool rails).
 *
 * A new block is an entry here and nothing else: the rails draw it, the drag
 * and drop moves it, and a stored arrangement that predates it seats it at
 * its home. The save button and the list of tab groups are two blocks, so
 * each can be carried on its own.
 */
export const TOOL_BLOCKS: readonly ToolBlock[] = [
  { id: "spaces", home: "left-top", framed: true, component: SpaceSwitch, props: () => ({ iconOnly: true }) },
  { id: "quick-chat", home: "left-top", beside: "spaces", component: QuickChatCommand, props: () => ({}) },
  { id: "services", home: "left-bottom", component: ServicesCommand, props: () => ({ iconOnly: true }) },
  {
    id: "terminals",
    home: "left-bottom",
    beside: "services",
    component: TerminalCommand,
    props: () => ({ iconOnly: true }),
  },
  // Not "queries": that id stood on the top rail, and an arrangement stored
  // then would keep it there. The library moved beside the tools it now
  // shares the panel at the foot with (D143).
  {
    id: "queries-library",
    home: "left-bottom",
    beside: "terminals",
    component: QueriesCommand,
    props: () => ({ iconOnly: true }),
  },
  {
    id: "logs",
    home: "left-bottom",
    beside: "queries-library",
    component: LogsCommand,
    props: () => ({ iconOnly: true }),
    superuserOnly: true,
  },
  {
    id: "search-index",
    home: "left-bottom",
    beside: "logs",
    component: SearchIndexCommand,
    props: () => ({ iconOnly: true }),
  },
  { id: "groups-save", home: "right-top", component: TabGroupSave, props: (rail) => ({ groups: rail.groups }) },
  {
    id: "groups-list",
    home: "right-top",
    beside: "groups-save",
    component: TabGroupList,
    props: (rail) => ({ groups: rail.groups, side: rail.side }),
  },
  {
    id: "copies",
    home: "right-top",
    beside: "groups-list",
    component: CopiesCommand,
    props: () => ({ iconOnly: true }),
  },
  {
    id: "translator",
    home: "right-top",
    beside: "copies",
    component: TranslatorCommand,
    props: () => ({ iconOnly: true }),
  },
  { id: "notes", home: "right-bottom", component: NotesCommand, props: () => ({}) },
]
