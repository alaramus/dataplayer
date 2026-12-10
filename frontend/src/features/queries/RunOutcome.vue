<script setup lang="ts">
import { appIcons } from "@/shared/ui"
import { computed, ref, watch } from "vue"

import type { RunPublic, StatementPublic } from "@/client"
import { statusWord } from "@/features/queries/console"
import ResultTable from "@/features/queries/ResultTable.vue"
import { t } from "@/shared/i18n"
import { AppBanner, AppEmptyState, AppIconButton } from "@/shared/ui"

/**
 * What a run did, laid out the way D65 asks. An error is an output, not a
 * toast that disappears and not a pretend row in a table.
 *
 * A run may also fail as a whole before any statement ran — the source refused
 * the context, or could not be reached — and that answer belongs to the run
 * rather than to a statement, so it is shown above them all (D77).
 */

const props = withDefaults(
  defineProps<{
    run: RunPublic
    /** A result held on screen past a newer run, and says so.  */
    stale?: boolean
    /** Whether this result is kept on screen when the next run finishes. */
    pinned?: boolean
  }>(),
  { stale: false, pinned: false }
)

const emit = defineEmits<{
  /** Give one captured result a panel of its own. */
  promote: [statement: StatementPublic]
  /** Keep this result on screen when the next run finishes. */
  "toggle-pin": []
}>()

const chosen = ref(0)
const showMessages = ref(false)

// Optional in the schema because a run answers before its statements have
// done anything; empty is the honest reading of that.
const statements = computed(() => props.run.statements ?? [])
const selected = computed<StatementPublic | undefined>(
  () => statements.value.find((statement) => statement.ordinal === chosen.value)
)

function promoteSelected() {
  if (selected.value !== undefined) emit("promote", selected.value)
}
/**
 * Everything the run said, in the order it said it.
 *
 * Notices and errors together: a person reading "what happened" wants one
 * chronological list, not two places to look.
 */
const messages = computed(() => [
  ...(props.run.error === null || props.run.error === undefined
    ? []
    : [{ ordinal: -1, severity: t("queries.outcome.run_severity"), message: props.run.error, failed: true }]),
  ...statements.value.flatMap((statement) => [
    ...(statement.notices ?? []).map((notice) => ({
      ordinal: statement.ordinal,
      severity: notice.severity,
      message: notice.message,
      failed: false,
    })),
    ...(statement.diagnostic === null || statement.diagnostic === undefined
      ? []
      : [
          {
            ordinal: statement.ordinal,
            severity: statement.diagnostic.category.toUpperCase(),
            message: statement.diagnostic.hint
              ? `${statement.diagnostic.message} — ${statement.diagnostic.hint}`
              : statement.diagnostic.message,
            failed: true,
          },
        ]),
  ]),
])

// The first statement that has something to show: an error, or rows.
watch(
  statements,
  (found) => {
    const interesting = found.find(
      (statement) => statement.result_id !== null || statement.diagnostic !== null
    )
    if (interesting !== undefined) chosen.value = interesting.ordinal
  },
  { immediate: true }
)

function label(statement: StatementPublic): string {
  return `${statement.ordinal + 1}. ${t(`queries.statement_kind.${statement.kind}`)}`
}

function duration(statement: StatementPublic): string {
  return statement.duration_ms === null || statement.duration_ms === undefined
    ? ""
    : t("queries.duration.ms", { n: statement.duration_ms })
}
</script>

<template>
  <div
    class="run-outcome"
    data-testid="run-outcome"
  >
    <AppBanner
      v-if="run.error"
      tone="error"
      class="run-outcome__error"
      data-testid="run-refusal"
    >
      {{ run.error }}
    </AppBanner>

    <div class="run-outcome__statements">
      <button
        v-for="statement in statements"
        :key="statement.ordinal"
        type="button"
        class="run-outcome__statement"
        :class="{
          'run-outcome__statement--chosen': statement.ordinal === chosen && !showMessages,
        }"
        :data-status="statement.status"
        :data-testid="`run-statement-${statement.ordinal}`"
        @click="chosen = statement.ordinal"
      >
        <span class="run-outcome__label">{{ label(statement) }}</span>
        <span class="run-outcome__status">{{ statusWord(statement.status) }}</span>
        <span class="run-outcome__duration">{{ duration(statement) }}</span>
      </button>
      <button
        type="button"
        class="run-outcome__statement"
        :class="{ 'run-outcome__statement--chosen': showMessages }"
        data-testid="run-messages-tab"
        @click="showMessages = !showMessages"
      >
        <span class="run-outcome__label">{{ t("queries.outcome.messages") }}</span>
        <span class="run-outcome__status">{{ messages.length }}</span>
      </button>
    </div>

    <div class="run-outcome__output">
      <div
        v-if="showMessages"
        class="run-outcome__messages"
        data-testid="run-messages"
      >
        <AppEmptyState
          v-if="messages.length === 0"
          :text="t('queries.outcome.nothing_said')"
        />
        <p
          v-for="(message, index) in messages"
          :key="index"
          class="run-outcome__message"
          :class="{ 'run-outcome__message--failed': message.failed }"
        >
          <span class="run-outcome__severity">{{ message.severity }}</span>
          {{ message.message }}
        </p>
      </div>

      <template v-else-if="selected !== undefined">
        <AppBanner
          v-if="selected.diagnostic"
          tone="error"
          class="run-outcome__error"
          data-testid="run-error"
        >
          {{ selected.diagnostic.message }}
          <template v-if="selected.diagnostic.hint">
            — {{ selected.diagnostic.hint }}
          </template>
        </AppBanner>

        <div
          v-if="selected.result_id"
          class="run-outcome__result"
        >
          <ResultTable
            :key="selected.result_id"
            :result-id="selected.result_id"
            :stale="stale"
            class="run-outcome__table"
          >
            <!-- In the table's own row rather than a bar above it: a row of
                 their own cost the rows a line, and left the table's last
                 group empty. -->
            <template #commands-end>
              <AppIconButton
                :icon="appIcons.pushPin"
                :tooltip="pinned ? t('queries.outcome.unpin') : t('queries.outcome.pin')"
                :class="{ 'run-outcome__pin--active': pinned }"
                :aria-pressed="pinned"
                data-testid="run-pin"
                @click="emit('toggle-pin')"
              />
              <AppIconButton
                :icon="appIcons.openInNew"
                :tooltip="t('queries.outcome.promote')"
                data-testid="run-promote"
                @click="promoteSelected"
              />
            </template>
          </ResultTable>
        </div>
        <AppEmptyState
          v-else-if="!selected.diagnostic"
          :text="
            selected.status === 'not_run'
              ? t('queries.outcome.not_run')
              : selected.command_tag ?? t('queries.outcome.no_rows')
          "
          data-testid="run-no-rows"
        />
      </template>
    </div>
  </div>
</template>

<style scoped>
.run-outcome {
  display: flex;
  height: 100%;
  min-height: 0;
}
.run-outcome__statements {
  flex: none;
  width: 180px;
  overflow: auto;
  border-inline-end: 1px solid var(--dp-border-faint);
}
.run-outcome__statement {
  display: flex;
  gap: var(--dp-space-2);
  width: 100%;
  padding: var(--dp-space-1) var(--dp-space-2);
  border: none;
  background: none;
  color: inherit;
  font: inherit;
  text-align: start;
  cursor: pointer;
}
.run-outcome__statement:hover {
  background: var(--dp-hover);
}
/* What the pane beside is showing: one item at a time, drawn as a current
   tab is (D186) rather than with a blue line — the statement and Messages
   both carried it once. */
.run-outcome__statement--chosen,
.run-outcome__statement--chosen:hover {
  background: var(--dp-tab-current);
  font-weight: 500;
}
.run-outcome__label {
  flex: 1;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}
.run-outcome__status,
.run-outcome__duration {
  color: var(--dp-text-muted);
  font-size: var(--dp-font-size-xs);
}
.run-outcome__statement[data-status="failed"] .run-outcome__status,
.run-outcome__statement[data-status="timed_out"] .run-outcome__status {
  color: var(--dp-content-error);
}
.run-outcome__output {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  min-height: 0;
}
.run-outcome__result {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
}
.run-outcome__table {
  flex: 1;
  min-height: 0;
}
.run-outcome__error {
  flex: none;
  margin: var(--dp-space-2);
}
.run-outcome__messages {
  flex: 1;
  min-height: 0;
  overflow: auto;
  padding: var(--dp-space-2) var(--dp-space-3);
}
.run-outcome__message {
  margin: 0 0 var(--dp-space-2);
  font-family: var(--dp-font-mono);
  font-size: var(--dp-font-size-sm);
}
.run-outcome__severity {
  color: var(--dp-text-muted);
  margin-inline-end: var(--dp-space-2);
}
/* A failure among notices says so by its colour, as the run list beside it
   does: in the muted grey of a notice, "MISSING_OBJECT" read as one (D187). */
.run-outcome__message--failed .run-outcome__severity {
  color: var(--dp-content-error);
}
/* Pinned is the grid's blue, as a pinned column's pin is drawn there
   (TabularGrid's pin--active), not the kit's active green. */
:deep(.q-btn.run-outcome__pin--active),
.run-outcome__pin--active {
  color: var(--dp-link);
}
</style>
