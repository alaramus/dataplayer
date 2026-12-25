<script setup lang="ts">
import { jsonParseLinter } from "@codemirror/lang-json"
import { syntaxHighlighting } from "@codemirror/language"
import { autocompletion } from "@codemirror/autocomplete"
import type {
  CompletionContext,
  CompletionResult,
  CompletionSource,
} from "@codemirror/autocomplete"
import { type Diagnostic, linter } from "@codemirror/lint"
import { Compartment, EditorState, type Extension, Prec, Transaction } from "@codemirror/state"
import { EditorView, keymap, placeholder as editorPlaceholder } from "@codemirror/view"
import { isolateHistory } from "@codemirror/commands"
import { basicSetup } from "codemirror"
import { onBeforeUnmount, onMounted, ref, watch } from "vue"

import { editorLineHeight } from "@/features/content/editorFontSize"
import { syntaxColours } from "@/features/content/highlight"
import { languageFor } from "@/features/content/language"
import { lineBreakOf } from "@/features/content/lineBreaks"
import { SpeechWriter } from "@/features/speech/dictation"
import { t } from "@/shared/i18n"

const props = withDefaults(
  defineProps<{
    modelValue: string
    filename: string
    languageHint?: string | null
    validation?: "json" | "jsonl" | null
    readonly?: boolean
    /** Text shown while the document is empty. */
    placeholder?: string
    /** An accessible name for editors that do not represent a file. */
    ariaLabel?: string
    /** Whether a line too long for the width continues on the next one. */
    wrap?: boolean
    /**
     * What this editor may offer to write, and what is worth marking.
     *
     * Both are the caller's knowledge: an editor of a file has neither, and a
     * console has both from the source its document is bound to (D65).
     */
    suggestions?: { label: string; detail: string }[]
    marks?: { from: number; to: number; severity: "warning" | "error"; message: string }[]
    /** No frame of its own: the editor is the whole of a tab, not a field in it. */
    bare?: boolean
    /**
     * Text size in pixels, when the caller offers buttons to change it
     * (D48). Absent, the mono role's token is spent, as every other editor
     * here does.
     */
    fontSize?: number
  }>(),
  {
    languageHint: null,
    validation: null,
    readonly: false,
    placeholder: "",
    ariaLabel: undefined,
    wrap: false,
    suggestions: () => [],
    marks: () => [],
    bare: false,
    fontSize: undefined,
  }
)

const emit = defineEmits<{
  "update:modelValue": [value: string]
  /**
   * Where the caret is, or what is selected.
   *
   * A caller that has to know which statement somebody is standing in cannot
   * ask the DOM: the editor owns its own selection.
   */
  "update:selection": [selection: { from: number; to: number }]
  /**
   * The two commands a keyboard reaches inside the editor.
   *
   * Bound here rather than on a container: CodeMirror's own keymap answers
   * Mod-Enter first, so a listener outside would never hear it. What they
   * mean is the caller's business.
   */
  run: []
  "run-script": []
}>()

const host = ref<HTMLElement | null>(null)
const languageSlot = new Compartment()
const permissionSlot = new Compartment()
const validationSlot = new Compartment()
const wrapSlot = new Compartment()
const completionSlot = new Compartment()
const marksSlot = new Compartment()
const lineBreakSlot = new Compartment()
const fontSlot = new Compartment()
const placeholderSlot = new Compartment()

function lineBreakExtension(text: string): Extension {
  const lineBreak = lineBreakOf(text)
  return lineBreak === undefined ? [] : EditorState.lineSeparator.of(lineBreak)
}
let view: EditorView | null = null
let languageRequest = 0

/**
 * Where the words spoken into this editor stand (D138). The caret of the
 * moment listening began, revised in place, until something else is typed.
 */
const speech = new SpeechWriter()
/** Whether the change going through is this editor's own dictation. */
let speechWriting = false

function permissionExtensions(): Extension {
  return [
    EditorState.readOnly.of(props.readonly),
    // Editable even where nothing may be typed: with it off the content is
    // not focusable, so the keyboard — Ctrl+A among it — never reaches the
    // editor and selects the whole page instead. Read-only mode above is
    // what blocks changes.
    EditorView.editable.of(true),
  ]
}

function jsonLinesDiagnostics(editor: EditorView): Diagnostic[] {
  const diagnostics: Diagnostic[] = []
  for (let number = 1; number <= editor.state.doc.lines; number += 1) {
    const line = editor.state.doc.line(number)
    if (!line.text.trim()) continue
    try {
      JSON.parse(line.text)
    } catch (cause) {
      diagnostics.push({
        from: line.from,
        to: line.to,
        severity: "error",
        source: "JSONL",
        message: cause instanceof SyntaxError ? cause.message : t("content.editor.invalid_json"),
      })
    }
  }
  return diagnostics
}

function wrapExtension(): Extension {
  return props.wrap ? EditorView.lineWrapping : []
}

function placeholderExtension(): Extension {
  return props.placeholder ? editorPlaceholder(props.placeholder) : []
}

/** The size of the text, and the line it stands on with it. */
function fontExtension(): Extension {
  const size = props.fontSize
  return EditorView.theme({
    "&": { fontSize: size === undefined ? "var(--dp-font-size-mono)" : `${size}px` },
    ".cm-scroller": {
      lineHeight: size === undefined ? "var(--dp-line-height-mono)" : `${editorLineHeight(size)}px`,
    },
  })
}

/**
 * What the caller offers, beside whatever the language itself completes.
 *
 * Nothing is invented here: the words come from the source, and a word already
 * being typed narrows them the way CodeMirror does everywhere.
 */
function completionExtension(): Extension {
  /**
   * The words this editor offers, from two places at once.
   *
   * The caller's — schemas, relations, columns, parameters — and whatever the
   * language itself completes, which for SQL is its keywords. Asked for here
   * rather than left to the default source because the two have to appear in
   * one list, and a qualified name and a keyword do not start at the same
   * place in the text.
   */
  async function offer(context: CompletionContext): Promise<CompletionResult | null> {
    const dotted = context.matchBefore(/[\w.:]+/)
    const plain = context.matchBefore(/[\w:]+/)
    const qualifying = dotted !== null && dotted.text.includes(".")

    if (qualifying) {
      // Inside `schema.rel`: a keyword would be nonsense here, so only the
      // caller's qualified names are offered.
      const options = props.suggestions
        .filter((suggestion) => suggestion.label.startsWith(dotted.text.split(".")[0] + "."))
        .map((suggestion) => ({ label: suggestion.label, detail: suggestion.detail }))
      return options.length === 0
        ? null
        : { from: dotted.from, options, validFor: /^[\w.:]*$/ }
    }

    const from = plain?.from ?? context.pos
    if (plain === null && !context.explicit) return null
    const options = props.suggestions
      .filter((suggestion) => !suggestion.label.includes("."))
      .map((suggestion) => ({ label: suggestion.label, detail: suggestion.detail }))

    // Whatever the language would have offered, at the same word.
    const language = context.state.languageDataAt<CompletionSource>(
      "autocomplete",
      context.pos
    )
    for (const source of language) {
      if (typeof source !== "function") continue
      const answered = await source(context)
      if (answered === null || answered.from !== from) continue
      options.push(
        ...answered.options.map((option) => ({
          label: option.label,
          detail: option.detail ?? t("content.editor.keyword"),
        }))
      )
    }
    // Without the dot: typing one means another question — which relations
    // does that schema hold — and a wider `validFor` would keep answering the
    // old one out of the list already on screen.
    return options.length === 0 ? null : { from, options, validFor: /^[\w:]*$/ }
  }

  // At the highest precedence, so this is the source the one autocompletion
  // basicSetup installed actually asks.
  return Prec.highest(autocompletion({ override: [offer] }))
}

/** The caller's marks, which never block anything: they are only marks. */
function marksExtension(): Extension {
  return linter(() =>
    props.marks.map((mark) => ({
      from: mark.from,
      to: mark.to,
      severity: mark.severity,
      message: mark.message,
    }))
  )
}

function validationExtension(): Extension {
  if (props.validation === "json") return linter(jsonParseLinter())
  if (props.validation === "jsonl") return linter(jsonLinesDiagnostics)
  return []
}

/** Words go where the caret is, and a selection gives way to them. */
function startSpeech() {
  const editor = view
  if (!editor || props.readonly) return
  editor.focus()
  const range = editor.state.selection.main
  speech.begin({ from: range.from, to: range.to })
}

/**
 * Everything heard since listening began — settled words and the ones still
 * being revised together — written where the caret stood.
 */
function writeSpeech(heard: string) {
  const editor = view
  if (!editor || props.readonly) return
  const edit = speech.write(editor.state.doc.length, editor.state.selection.main.to, heard)
  if (edit.from === edit.to && edit.text === "") return
  const caret = edit.from + edit.text.length
  speechWriting = true
  try {
    editor.dispatch({
      changes: { from: edit.from, to: edit.to, insert: edit.text },
      selection: { anchor: caret },
      // A word put down by voice is a word typed: one undo takes it back, and
      // the view follows the words as they are said.
      annotations: Transaction.userEvent.of("input.type"),
      effects: EditorView.scrollIntoView(caret, { y: "nearest" }),
    })
  } finally {
    speechWriting = false
  }
}

/**
 * What is selected, through the editor's own state: the selection the
 * browser reports is the editor's rendering of it, while the document is
 * the text a translation is made from (D556).
 */
function selectedText(): string {
  const editor = view
  if (!editor) return ""
  const range = editor.state.selection.main
  return editor.state.sliceDoc(range.from, range.to)
}

defineExpose({ startSpeech, writeSpeech, selectedText })

async function loadLanguage() {
  const editor = view
  if (!editor) return
  const request = ++languageRequest
  const description = languageFor(props.filename, props.languageHint)
  const support = description ? await description.load() : []
  if (view !== editor || request !== languageRequest) return
  editor.dispatch({ effects: languageSlot.reconfigure(support) })
}

onMounted(() => {
  if (!host.value) return
  view = new EditorView({
    parent: host.value,
    state: EditorState.create({
      doc: props.modelValue,
      extensions: [
        // Before basicSetup: an earlier extension wins the facet, and what
        // basicSetup carries is a light-theme palette.
        syntaxHighlighting(syntaxColours),
        basicSetup,
        languageSlot.of([]),
        permissionSlot.of(permissionExtensions()),
        validationSlot.of(validationExtension()),
        wrapSlot.of(wrapExtension()),
        completionSlot.of(completionExtension()),
        marksSlot.of(marksExtension()),
        lineBreakSlot.of(lineBreakExtension(props.modelValue)),
        fontSlot.of(fontExtension()),
        placeholderSlot.of(placeholderExtension()),
        EditorView.contentAttributes.of({
          "aria-label": props.ariaLabel ?? t("content.editor.source_aria", { name: props.filename }),
          spellcheck: "false",
          // Code is read left to right in every language (D281).
          dir: "ltr",
        }),
        // Above basicSetup: Mod-Enter is `insertBlankLine` in the default
        // keymap, and a command bound below it would never be reached.
        Prec.highest(
          keymap.of([
            {
              key: "Mod-Enter",
              run: () => {
                emit("run")
                return true
              },
            },
            {
              key: "Mod-Shift-Enter",
              run: () => {
                emit("run-script")
                return true
              },
            },
          ])
        ),
        EditorView.updateListener.of((update) => {
          // Somebody typed or pasted: the place dictation had is gone, and the
          // next words go where they left the caret rather than over their work.
          if (update.docChanged && !speechWriting) speech.interrupt()
          if (update.docChanged) emit("update:modelValue", update.state.sliceDoc())
          if (update.selectionSet || update.docChanged) {
            const range = update.state.selection.main
            emit("update:selection", { from: range.from, to: range.to })
          }
        }),
        EditorView.theme({
          "&": {
            height: "100%",
            color: "var(--dp-text)",
            backgroundColor: "var(--dp-surface)",
          },
          ".cm-scroller": {
            fontFamily: "var(--dp-font-mono)",
          },
          ".cm-gutters": {
            color: "var(--dp-text-muted)",
            backgroundColor: "var(--dp-chrome-raised)",
            borderRight: "1px solid var(--dp-border-faint)",
          },
          ".cm-activeLine, .cm-activeLineGutter": {
            backgroundColor: "var(--dp-hover)",
          },
          // Written out in full, and with `.cm-editor` in it, because
          // CodeMirror's own rule for this is five selectors deep and a
          // shorter one loses to it however late it is added. Focused and
          // unfocused both: the editor draws the selection itself while it
          // has focus and hands it to the browser when it does not, and a
          // dark theme was falling back to a pale lilac wash that took the
          // letters with it.
          "&.cm-editor.cm-focused > .cm-scroller > .cm-selectionLayer .cm-selectionBackground":
            {
              background: "var(--dp-text-selection)",
            },
          "&.cm-editor > .cm-scroller > .cm-selectionLayer .cm-selectionBackground":
            {
              background: "var(--dp-text-selection)",
            },
          "&.cm-editor .cm-content ::selection": {
            background: "var(--dp-text-selection)",
          },
          // Every other occurrence of whatever is selected, uncoloured: the
          // basic setup marks them, and selecting half a word lit the whole
          // document with false copies of the selection. The extension that
          // does it is not exported by @codemirror/view in this version, so
          // it cannot be filtered out of basicSetup; its marks are drawn
          // transparent instead. The selection itself still stands on its
          // own background above.
          ".cm-selectionMatch": {
            backgroundColor: "transparent",
          },
          // What a search found, in the colour a match has in a rendered
          // document: the same word looks the same in the source and in the
          // page, and the one the caret is on is the same colour said louder.
          "&.cm-editor .cm-searchMatch": {
            backgroundColor: "color-mix(in srgb, var(--dp-find) 45%, transparent)",
          },
          "&.cm-editor .cm-searchMatch-selected": {
            backgroundColor: "color-mix(in srgb, var(--dp-find) 70%, transparent)",
          },
          // The search bar is CodeMirror's own panel, painted by the same
          // light palette: a near-white bar, a white field and a button with
          // a grey gradient, all inside a dark editor. It is chrome attached
          // to the editor, so it stands on the ground the gutters do.
          "&.cm-editor .cm-panels": {
            backgroundColor: "var(--dp-chrome-raised)",
            color: "var(--dp-text)",
          },
          "&.cm-editor .cm-panels-top": {
            borderBottom: "1px solid var(--dp-border)",
          },
          "&.cm-editor .cm-panels-bottom": {
            borderTop: "1px solid var(--dp-border)",
          },
          "&.cm-editor .cm-textfield": {
            backgroundColor: "var(--dp-surface)",
            border: "1px solid var(--dp-border-strong)",
            color: "var(--dp-text)",
          },
          // A gradient, so a background colour alone would leave it showing.
          "&.cm-editor .cm-button": {
            backgroundImage: "none",
            backgroundColor: "var(--dp-surface)",
            border: "1px solid var(--dp-border-strong)",
            borderRadius: "3px",
            color: "var(--dp-text)",
          },
          "&.cm-editor .cm-button:hover, &.cm-editor .cm-button:active": {
            backgroundImage: "none",
            backgroundColor: "var(--dp-chrome)",
          },
          // What is offered while typing floats in a tooltip, and a tooltip
          // is CodeMirror's: its base theme paints a near-white panel, while
          // the colour set for the editor's own text is inherited into it. In
          // the dark theme that was white on white — the words were there and
          // could not be read. Written with `.cm-editor` in it for the reason
          // the selection above is: the base rules carry the editor root too,
          // and a shorter selector loses to them whenever it is added.
          "&.cm-editor .cm-tooltip": {
            border: "1px solid var(--dp-border-strong)",
            backgroundColor: "var(--dp-surface-raised)",
            color: "var(--dp-text)",
          },
          // The row under the caret. The base theme puts white text on a
          // strong blue; the tint this application marks a selection with is
          // pale in the light theme, so the colour has to be taken back too
          // or the highlighted word is the one that disappears.
          "&.cm-editor .cm-tooltip.cm-tooltip-autocomplete > ul > li[aria-selected]": {
            backgroundColor: "var(--dp-selected)",
            color: "var(--dp-text)",
          },
          "&.cm-editor .cm-completionDetail": {
            color: "var(--dp-text-muted)",
          },
        }),
      ],
    }),
  })
  void loadLanguage()
})

onBeforeUnmount(() => {
  languageRequest += 1
  view?.destroy()
  view = null
})

watch(
  () => props.modelValue,
  (value) => {
    if (!view || view.state.sliceDoc() === value) return
    // Before the text, which is split by the break of the state it arrives in.
    if (lineBreakOf(value) !== (view.state.facet(EditorState.lineSeparator) ?? undefined)) {
      view.dispatch({ effects: lineBreakSlot.reconfigure(lineBreakExtension(value)) })
    }
    view.dispatch({
      changes: { from: 0, to: view.state.doc.length, insert: value },
      // Text that arrived from outside is its own step in the history:
      // formatting, or taking somebody else's version, is not a continuation
      // of what was being typed, and one undo must take exactly it back (D65).
      annotations: isolateHistory.of("full"),
    })
  }
)

watch(
  () => props.readonly,
  () => view?.dispatch({ effects: permissionSlot.reconfigure(permissionExtensions()) })
)

watch(
  () => props.validation,
  () => view?.dispatch({ effects: validationSlot.reconfigure(validationExtension()) })
)

watch(
  () => props.wrap,
  () => view?.dispatch({ effects: wrapSlot.reconfigure(wrapExtension()) })
)

watch(
  () => props.placeholder,
  () => view?.dispatch({ effects: placeholderSlot.reconfigure(placeholderExtension()) })
)

watch(
  () => props.suggestions,
  () => view?.dispatch({ effects: completionSlot.reconfigure(completionExtension()) })
)

watch(
  () => props.marks,
  () => view?.dispatch({ effects: marksSlot.reconfigure(marksExtension()) })
)

watch(
  () => props.fontSize,
  () => view?.dispatch({ effects: fontSlot.reconfigure(fontExtension()) })
)

watch([() => props.filename, () => props.languageHint], () => void loadLanguage())
</script>

<template>
  <div
    class="code-editor"
    :class="{ 'code-editor--bare': bare }"
  >
    <div
      ref="host"
      class="code-editor__surface"
    />
  </div>
</template>

<style scoped>
.code-editor {
  position: relative;
  height: 100%;
  min-height: 0;
  overflow: hidden;
  border: 1px solid var(--dp-border-faint);
  border-radius: var(--dp-radius-control);
}
.code-editor--bare {
  border: 0;
  border-radius: 0;
}
.code-editor__surface {
  height: 100%;
}
</style>
