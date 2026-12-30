<script setup lang="ts">
import { computed, inject, ref, useAttrs } from "vue"
import type { QInput } from "quasar"

import { formLayoutKey } from "./formLayout"
import { fieldLook } from "./tokens"

const formLayout = inject(formLayoutKey, false)

defineOptions({ inheritAttrs: false })

const attrs = useAttrs()

const props = withDefaults(
  defineProps<{
    modelValue: string
    label?: string
    /** Keep the label clear of values supplied by browser autofill. */
    persistentLabel?: boolean
    /**
     * `textarea` is a box of several lines rather than a longer line; `time`
     * is a time of day, "09:30", picked with the browser's own control.
     */
    type?: "text" | "password" | "email" | "textarea" | "time"
    /**
     * The message, not a boolean: an empty string means no error.
     *
     * A field carrying one also says so to a screen reader. Quasar colours it
     * and prints the message and stops there — `aria-invalid` appears nowhere
     * in the library — so the kit binds it, once, for every field.
     */
    error?: string
    /**
     * The line under the field, in the source's own words: what to write, or
     * what leaving it empty means. Not an error and not a placeholder — it is
     * there whether or not the field is filled.
     */
    hint?: string
    /**
     * An example inside the empty box, gone the moment anything is typed.
     *
     * A field carrying one keeps its label above the box whether or not it was
     * asked to: Quasar hides a placeholder until the label floats, and a
     * floating label sits exactly where the example would be.
     */
    placeholder?: string
    disable?: boolean
    /**
     * A field in a toolbar rather than in a form: tighter, no underline, and
     * no room kept below for a message. Quasar reserves that room whether or
     * not there is anything to put in it, which made a one-line bar 20px
     * taller than the line it holds. An error keeps only its red frame here:
     * the message lives outside the box as a screen-reader alert and the
     * error icon stays off, so the box does not change.
     */
    compact?: boolean
    /** Draw a compact input in the same box as a form field. */
    framed?: boolean
    /** Offer a cross that empties the field. A search is the reason it exists:
        a query with no way back is a query the user has to erase by hand. */
    clearable?: boolean
    prependIcon?: string
    /**
     * A `textarea` that follows what is typed instead of standing at a fixed
     * number of rows, and without the corner grip a plain one carries.
     *
     * It grows without end, so a caller puts it somewhere with a ceiling: a
     * `max-height` on the field's own textarea, or a box that bounds it.
     */
    grow?: boolean
    /** A value read character by character: an address, a generated password. */
    monospace?: boolean
    /**
     * A secret in a `textarea`, drawn as dots: a box has no `password` type,
     * and a kubeconfig cannot lose its line breaks to a one-line field.
     */
    masked?: boolean
  }>(),
  {
    label: undefined,
    persistentLabel: false,
    type: "text",
    error: "",
    hint: undefined,
    placeholder: undefined,
    disable: false,
    compact: false,
    framed: false,
    clearable: false,
    prependIcon: undefined,
    grow: false,
    monospace: false,
    masked: false,
  }
)

const emit = defineEmits<{
  "update:modelValue": [value: string]
  /** The field was entered. A caller that shows a stand-in for a value it
      does not have needs to know the moment the user means to type. */
  focus: []
  /** And left, which is when a stand-in nobody replaced comes back. */
  blur: []
}>()

/**
 * A field in a toolbar rather than a form: its name is the placeholder, not a
 * label floated over the value, so it stands at the toolbar's height.
 */
const toolbar = computed(() => props.compact && !formLayout)

const field = ref<QInput | null>(null)

/**
 * The browser's own field inside, for a caller that has to reach the caret:
 * dictation writes where the caret stands rather than at the end (D138).
 */
function nativeElement(): HTMLInputElement | HTMLTextAreaElement | null {
  const root = field.value?.$el as HTMLElement | undefined
  return root?.querySelector("input, textarea") ?? null
}

defineExpose({ nativeElement })

// QInput reports string | number | null whatever its type is. A text field
// deals in strings, so the caller is not made to widen its own state to match
// a detail of the library. Numbers have their own component.
function report(value: string | number | null) {
  emit("update:modelValue", value === null ? "" : String(value))
}
</script>

<template>
  <q-input
    ref="field"
    :class="{
      'app-form-field': formLayout,
      'app-input--monospace': monospace,
      'app-input--masked': masked,
      'app-input--compact': toolbar,
      'app-input--framed': toolbar && framed,
      'dp-toolbar-field': toolbar && !framed,
    }"
    v-bind="{ ...attrs, ...fieldLook(formLayout, compact, framed) }"
    :model-value="modelValue"
    :label="formLayout || toolbar ? undefined : label"
    :aria-label="attrs['aria-label'] ?? (formLayout || toolbar ? label : undefined)"
    :type="type"
    :hint="hint"
    :placeholder="placeholder ?? (toolbar ? label : undefined)"
    :stack-label="persistentLabel || Boolean(placeholder)"
    :autogrow="grow"
    :disable="disable"
    :clearable="clearable"
    :error="Boolean(error)"
    :no-error-icon="toolbar"
    @update:model-value="report"
    @focus="emit('focus')"
    @blur="emit('blur')"
  >
    <template
      v-if="formLayout && label"
      #before
    >
      <span>{{ label }}</span>
    </template>
    <!-- Inside the box, before its clear cross: a field's own action, such as
         a search's inside-files picker, not a button beside the field. -->
    <template
      v-if="$slots.append"
      #append
    >
      <slot name="append" />
    </template>
    <!-- Quasar marks the input invalid and names the message as what
         describes it; the alert is what announces a new one. -->
    <template #error>
      <span role="alert">{{ error }}</span>
    </template>
    <!-- Popups belong to the whole field, not to its trailing action area. -->
    <slot />
    <!-- Forwarded rather than left to fall through: a slot does not fall
         through at all, so a search field had no way to carry its magnifier
         except by going around the kit. -->
    <template
      v-if="$slots.prepend || prependIcon"
      #prepend
    >
      <slot name="prepend">
        <q-icon :name="prependIcon" />
      </slot>
    </template>
    <!-- A button that belongs beside a field must live in QField's marginal
         area. It is centred against the 56px control there, while the 20px
         message area stays underneath; a flex row around the whole field
         otherwise puts the button one message line too low. -->
    <template
      v-if="$slots.after"
      #after
    >
      <slot name="after" />
    </template>
  </q-input>
</template>

<style scoped>
.app-input--monospace :deep(.q-field__native) {
  font-family: var(--dp-font-mono);
}
.app-input--masked :deep(textarea.q-field__native) {
  -webkit-text-security: disc;
}
/* The same field box used by framed selects and forms. */
.app-input--framed :deep(.q-field__control) {
  border-radius: var(--dp-radius-control);
  background: var(--dp-field-surface);
}
.app-input--framed :deep(.q-field__control::before) {
  border-color: var(--dp-field-border);
}
/* A toolbar field is a control of the toolbar's height, whatever holds it
   says that height is (--dp-field-height: a card head's strip). Trap: Quasar
   sets a dense field's control at 40px three classes deep, and the :where()
   this used to sit under counted none of them — every compact field in the
   application stood 40px beside its 32px buttons. A textarea keeps the floor
   and not the height: held at one line, a pasted paragraph ran out of the
   field and over whatever stood below it. */
.app-input--compact.q-field--dense :deep(.q-field__control),
.app-input--compact.q-field--dense :deep(.q-field__marginal) {
  height: var(--dp-field-height);
  min-height: var(--dp-field-height);
}
.app-input--compact.q-field--dense.q-textarea :deep(.q-field__control) {
  height: auto;
}
.app-input--compact.q-field--dense :deep(.q-field__native) {
  min-height: var(--dp-field-height);
  padding-top: 0;
  padding-bottom: 0;
}
/* A line under a text field in a toolbar, as under the catalog's filter. A
   select there shows its arrow; an empty text field showed only its
   placeholder and read as a label — the grid's filter «Meaning». */
.app-input--compact.dp-toolbar-field:not(.q-textarea) :deep(.q-field__control) {
  box-shadow: inset 0 -1px 0 var(--dp-border);
}
.app-input--compact.dp-toolbar-field.q-field--focused :deep(.q-field__control) {
  box-shadow: inset 0 -1px 0 var(--dp-focus-border);
}
</style>
