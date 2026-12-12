<script setup lang="ts">
import { appIcons } from "@/shared/ui"
import { computed, ref, watch } from "vue"

import type { RowsView } from "@/client"
import { useConnectors } from "@/features/connectors/api"
import { GRANT_OPTIONS } from "@/features/connectors/access"
import type { Grant } from "@/features/connectors/access"
import {
  offerable,
  useDirectory,
  useGrants,
  useWriteGrant,
} from "@/features/connectors/grants"
import GrantList from "@/features/shares/GrantList.vue"
import {
  useCreateShare,
  useCreateSnapshotShare,
  useDeleteShare,
  useShares,
} from "@/features/shares/api"
import AccessRequests from "@/features/shares/AccessRequests.vue"
import { linkFor } from "@/features/shares/sharedView"
import { emptyRecipientsMessage } from "./recipients"
import { serverContext } from "@/shared/servers/context"
import { costQuestionOf, messageOf } from "@/shared/api/errors"
import { t } from "@/shared/i18n"
import { copyText } from "@/shared/clipboard"
import {
  AppButton,
  AppBanner,
  AppCopyButton,
  AppIconButton,
  AppInput,
  AppForm,
  AppRadioGroup,
  AppSelect,
  AppSpinner,
  useConfirm,
  useToast,
} from "@/shared/ui"
import type { RadioOption } from "@/shared/ui"
import { WindowDialog } from "@/shared/windows"

/**
 * One dialog for both halves of sharing: the address, and who may follow it.
 *
 * A live link carries no rights (D58), so everybody who can reach the connection
 * sees it; grants are the owner's business (D33), so the rest appears for them
 * alone, and only in live mode — a snapshot (D552) carries its rows itself, so
 * its mode shows only the capture and its link. Opened from a tab with a view
 * to share and from the connection's own window without one — the link section
 * is what differs.
 */
const props = defineProps<{
  modelValue: boolean
  connectorId: string
  /** The node this tab is showing. Absent when the dialog is about the connection. */
  nodeId?: string
  nodeLabel?: string
  view?: RowsView
  /** The grid's page now, for a snapshot of the page on screen (D552). */
  currentPage?: number
  /** The columns drawn now, in drawn order. */
  visibleColumns?: string[]
  /** What this read may bill that the sender already accepted, if anything. */
  spendBytes?: number | null
}>()

const emit = defineEmits<{ "update:modelValue": [value: boolean] }>()

const toast = useToast()
const open = computed(() => props.modelValue)
const connectorId = computed(() => (props.modelValue ? props.connectorId : null))

const connectors = useConnectors()
const connector = computed(() =>
  (connectors.data.value?.data ?? []).find((row) => row.id === props.connectorId)
)
const connectorName = computed(() => connector.value?.name ?? null)
const named = (name: string) => t("shares.named", { name })
const title = computed(() => {
  const name = props.nodeLabel ?? connectorName.value
  return t("shares.dialog.title", { name: name === null ? t("shares.this_connection") : named(name) })
})
const wholeConnection = computed(() => {
  const node = props.nodeLabel === undefined ? t("shares.to_this_node") : named(props.nodeLabel)
  return connectorName.value === null
    ? t("shares.dialog.whole_connection_unnamed", { node })
    : t("shares.dialog.whole_connection", { connector: named(connectorName.value), node })
})
const isOwner = computed(() => connector.value?.access === "own")

type ShareMode = "live" | "snapshot"
/**
 * Which link this dialog is making. The halves are kept apart on screen:
 * a live link shows the link with the users and rights that decide who may
 * follow it; a snapshot shows only its capture and the link to the copy,
 * so nobody has to work out which fields belong to which link.
 */
const mode = ref<ShareMode>("live")

const grants = useGrants(
  computed(() => (isOwner.value && mode.value === "live" ? connectorId.value : null)),
)
const directory = useDirectory(
  computed(() => open.value && isOwner.value && mode.value === "live"),
)
const writeGrant = useWriteGrant(connectorId)

const shares = useShares(connectorId)
const createShare = useCreateShare(connectorId)
const createSnapshot = useCreateSnapshotShare(connectorId)
const deleteShare = useDeleteShare(connectorId)
const confirm = useConfirm()

const pickedUser = ref<string | null>(null)
const pickedLevel = ref<Grant>("read")
const token = ref<string | null>(null)
const snapshotToken = ref<string | null>(null)
const snapshotError = ref("")
const linkError = ref("")

// A closed dialog keeps nothing: reopening it on another connection with a
// name still in the box would offer to share the wrong thing.
watch(open, (isOpen) => {
  if (!isOpen) {
    pickedUser.value = null
    pickedLevel.value = "read"
    mode.value = "live"
    token.value = null
    snapshotToken.value = null
    snapshotError.value = ""
    linkError.value = ""
  }
})

const snapshotAvailable = computed(
  () =>
    props.currentPage !== undefined &&
    props.visibleColumns !== undefined &&
    props.visibleColumns.length > 0,
)
const modeOptions = computed<RadioOption[]>(() => [
  {
    label: t("shares.dialog.mode_live"),
    value: "live",
    description: `${t("shares.dialog.mode_live_description")} ${wholeConnection.value}`,
  },
  {
    label: t("shares.dialog.mode_snapshot"),
    value: "snapshot",
    description: snapshotAvailable.value
      ? t("shares.dialog.mode_snapshot_description")
      : t("shares.dialog.mode_snapshot_unavailable"),
    disable: !snapshotAvailable.value,
  },
])

function chooseMode(value: string) {
  if (value === "live" || value === "snapshot") mode.value = value
}

/**
 * The address for this view, made when the dialog opens.
 *
 * Pressing Share is the request; making a link hands nothing over and the same
 * view always answers with the same record (D59), so there is nothing to
 * confirm and nothing to press twice.
 */
watch(
  [open, () => props.nodeId, () => props.view, mode],
  async ([isOpen, nodeId, view, chosen]) => {
    if (!isOpen || chosen !== "live" || nodeId === undefined || view === undefined) return
    if (token.value !== null || createShare.isPending.value) return
    try {
      const made = await createShare.mutateAsync({
        connector_id: props.connectorId,
        node_id: nodeId,
        node_label: props.nodeLabel ?? nodeId,
        view,
      })
      token.value = made.token
    } catch (error) {
      linkError.value = messageOf(error, t("shares.dialog.link_failed"))
    }
  },
  { immediate: true }
)

const link = computed(() =>
  token.value === null ? "" : linkFor(token.value, window.location.origin, serverContext().active.url)
)
const snapshotLink = computed(() =>
  snapshotToken.value === null
    ? ""
    : linkFor(snapshotToken.value, window.location.origin, serverContext().active.url)
)

const held = computed(() => grants.data.value?.data ?? [])

const candidates = computed(() =>
  offerable(directory.data.value?.data ?? [], held.value).map((user) => ({
    label: user.full_name ? `${user.full_name} (${user.email})` : user.email,
    value: user.id,
  }))
)

const recipientsFailed = computed(() => directory.isError.value || grants.isError.value)
const recipientsReady = computed(() => directory.isSuccess.value && grants.isSuccess.value)
const recipientsMessage = computed(() => recipientsReady.value && !recipientsFailed.value
  ? emptyRecipientsMessage(directory.data.value?.data.length ?? 0, candidates.value.length)
  : ""
)

async function retryRecipients() {
  await Promise.all([directory.refetch(), grants.refetch()])
}

/** Every other link to this connection: the ones just made have their own place. */
const otherLinks = computed(() =>
  (shares.data.value?.data ?? []).filter(
    (share) => share.token !== token.value && share.token !== snapshotToken.value,
  )
)

/** A snapshot waits for nothing here: the rights it does not show are not loaded for it. */
const loading = computed(
  () =>
    mode.value === "live" &&
    (grants.isLoading.value || directory.isLoading.value || shares.isLoading.value),
)

function openersOf(openers: { email: string; opens: number }[]): string {
  if (openers.length === 0) return t("shares.dialog.not_opened")
  return t("shares.dialog.opened_by", { people: openers.map((opener) => opener.email).join(", ") })
}

/**
 * Capture the page on screen now. Explicit, unlike the live link above:
 * this reads the source, and a source may charge for the read, so when it
 * asks about money first the sender confirms and it is sent again (D490).
 */
async function captureSnapshot() {
  if (
    props.nodeId === undefined ||
    props.view === undefined ||
    props.currentPage === undefined ||
    props.visibleColumns === undefined ||
    props.visibleColumns.length === 0
  ) {
    return
  }
  snapshotError.value = ""
  const base = {
    connector_id: props.connectorId,
    node_id: props.nodeId,
    node_label: props.nodeLabel ?? props.nodeId,
    view: props.view,
    page: props.currentPage,
    columns: [...props.visibleColumns],
  }
  try {
    const made = await createSnapshot.mutateAsync({
      ...base,
      ...(props.spendBytes == null ? {} : { spend_bytes: props.spendBytes }),
    })
    snapshotToken.value = made.token
  } catch (error) {
    const asked = costQuestionOf(error)
    if (asked === null) {
      snapshotError.value = messageOf(error, t("shares.dialog.snapshot_failed"))
      return
    }
    const accepted = await confirm({
      title: t("grid.download.cost_title"),
      message: asked.message,
      confirmLabel: t("grid.download.run"),
    })
    if (!accepted) return
    try {
      const made = await createSnapshot.mutateAsync({
        ...base,
        spend_bytes: asked.bytes,
      })
      snapshotToken.value = made.token
    } catch (retryError) {
      snapshotError.value = messageOf(retryError, t("shares.dialog.snapshot_failed"))
    }
  }
}

async function copyLink(value: string = link.value) {
  try {
    await copyText(value, { from: "link" })
    toast.success(t("shares.dialog.link_copied"))
  } catch {
    toast.error(t("shares.dialog.copy_refused"))
  }
}

async function share() {
  const userId = pickedUser.value
  if (userId === null) return
  try {
    await writeGrant.mutateAsync({ user_id: userId, access: pickedLevel.value })
    pickedUser.value = null
    pickedLevel.value = "read"
  } catch (error) {
    toast.error(messageOf(error, t("shares.dialog.give_failed")))
  }
}

async function forget(shareId: string) {
  try {
    await deleteShare.mutateAsync(shareId)
    if (shares.data.value?.data.find((one) => one.id === shareId)?.token === token.value) {
      token.value = null
    }
    if (
      shares.data.value?.data.find((one) => one.id === shareId)?.token ===
      snapshotToken.value
    ) {
      snapshotToken.value = null
    }
  } catch (error) {
    toast.error(messageOf(error, t("shares.dialog.delete_failed")))
  }
}
</script>

<template>
  <!--
    A floating window rather than a modal: everything else opened from a tab is
    one, and the point of it here is the same as everywhere — the link and the
    grid it was made from can be looked at together. See D14.
  -->
  <WindowDialog
    :model-value="modelValue"
    :title="title"
    size="form"
    sizing="stable"
    data-testid="share-dialog"
    @update:model-value="emit('update:modelValue', $event)"
  >
    <div class="share">
      <AppSpinner v-if="loading" />

      <template v-else>
        <AppForm
          v-if="nodeId !== undefined"
          class="share__link"
        >
          <AppRadioGroup
            :model-value="mode"
            :aria-label="t('shares.dialog.mode_label')"
            :options="modeOptions"
            data-testid="share-mode"
            @update:model-value="chooseMode"
          />

          <q-separator />

          <template v-if="mode === 'live'">
            <AppSpinner v-if="createShare.isPending.value" />
            <p
              v-else-if="linkError"
              class="share__error"
              data-testid="share-link-error"
            >
              {{ linkError }}
            </p>
            <template v-else>
              <AppInput
                :model-value="link"
                :label="t('shares.dialog.link_label')"
                readonly
                data-testid="share-link"
              >
                <template #after>
                  <AppCopyButton
                    :tooltip="t('shares.dialog.copy_link')"
                    data-testid="share-copy"
                    @click="copyLink(link)"
                  />
                </template>
              </AppInput>
            </template>
          </template>

          <template v-else>
            <p
              v-if="snapshotError"
              class="share__error"
              data-testid="share-snapshot-error"
            >
              {{ snapshotError }}
            </p>
            <AppInput
              :model-value="snapshotLink"
              :label="t('shares.dialog.snapshot_link_label')"
              :placeholder="
                snapshotToken === null
                  ? t('shares.dialog.snapshot_link_placeholder')
                  : undefined
              "
              readonly
              data-testid="share-snapshot-link"
            >
              <template #after>
                <AppCopyButton
                  :tooltip="t('shares.dialog.copy_link')"
                  :disable="snapshotToken === null"
                  data-testid="share-snapshot-copy"
                  @click="copyLink(snapshotLink)"
                />
              </template>
            </AppInput>
            <AppButton
              :label="
                snapshotToken === null
                  ? t('shares.dialog.capture_snapshot')
                  : t('shares.dialog.capture_again')
              "
              :loading="createSnapshot.isPending.value"
              :disable="!snapshotAvailable"
              data-testid="share-snapshot-create"
              @click="captureSnapshot"
            />
          </template>
        </AppForm>

        <!-- Users and rights decide who may follow a live link; a snapshot
             carries its rows itself, so this half is shown only there. -->
        <template v-if="isOwner && mode === 'live'">
          <AppForm class="share__add">
            <AppBanner
              v-if="recipientsFailed"
              tone="error"
              data-testid="share-recipients-error"
            >
              {{ t('shares.dialog.recipients_failed') }}
              <AppButton
                :label="t('shares.dialog.retry')"
                variant="quiet"
                :loading="directory.isFetching.value || grants.isFetching.value"
                @click="retryRecipients"
              />
            </AppBanner>
            <p
              v-else-if="recipientsMessage"
              class="share__note"
              role="status"
              data-testid="share-recipients-empty"
            >
              {{ recipientsMessage }}
            </p>
            <AppSelect
              v-model="pickedUser"
              :label="t('shares.dialog.person')"
              data-testid="share-user"
              :options="candidates"
              :disable="!recipientsReady || recipientsFailed || candidates.length === 0"
            />
            <AppSelect
              v-model="pickedLevel"
              :label="t('shares.dialog.may')"
              data-testid="share-level"
              :options="GRANT_OPTIONS"
            >
              <template #after>
                <AppButton
                  :label="t('shares.dialog.give_access')"
                  data-testid="share-submit"
                  :disable="!recipientsReady || recipientsFailed || !candidates.some((candidate) => candidate.value === pickedUser)"
                  :loading="writeGrant.isPending.value"
                  @click="share"
                />
              </template>
            </AppSelect>
          </AppForm>

          <!-- Only where there is no page already showing it: opened from
               the connection's own window, the list is behind this dialog and
               a second copy of it would be a second answer (D33). -->
          <GrantList
            v-if="nodeId !== undefined"
            :connector-id="connectorId"
          />
        </template>

        <!-- Where there is no page showing them: from a tab this dialog is
             the only place the owner has, and from the connection's own
             window they are on the page behind it (D61). -->
        <AccessRequests
          v-if="isOwner && nodeId !== undefined && mode === 'live'"
          :connector-id="connectorId"
        />

        <section
          v-if="mode === 'live' && otherLinks.length > 0"
          class="share__links"
        >
          <h3 class="share__heading dp-overline">
            {{ t('shares.dialog.other_links') }}
          </h3>
          <ul
            class="share__list"
            data-testid="share-links"
          >
            <li
              v-for="other in otherLinks"
              :key="other.id"
              class="share__row"
              :data-testid="`share-link-${other.id}`"
            >
              <span class="share__who">
                <span class="share__name">
                  {{ other.node_label }}
                  <template v-if="other.snapshot">
                    — {{ t("shares.dialog.mode_snapshot") }}
                  </template>
                </span>
                <span class="share__email">
                  {{ other.shared_by }} — {{ openersOf(other.openers ?? []) }}
                </span>
              </span>
              <AppIconButton
                v-if="other.can_delete"
                :icon="appIcons.close"
                variant="danger-quiet"
                :tooltip="
                  other.snapshot
                    ? t('shares.dialog.delete_snapshot_link')
                    : t('shares.dialog.delete_link')
                "
                :data-testid="`share-forget-${other.id}`"
                @click="forget(other.id)"
              />
            </li>
          </ul>
        </section>
      </template>
    </div>

    <template #actions>
      <AppButton
        variant="quiet"
        :label="t('catalog.common.close')"
        data-testid="share-close"
        @click="emit('update:modelValue', false)"
      />
    </template>
  </WindowDialog>
</template>

<style scoped>
.share {
  display: flex;
  flex-direction: column;
  gap: var(--dp-space-4);
  padding: var(--dp-space-4);
}
.share__link,
.share__links {
  display: flex;
  flex-direction: column;
  gap: var(--dp-space-2);
}
.share__heading {
  margin: 0;
}
.share__note {
  margin: 0;
  font-size: var(--dp-font-size-sm);
  color: var(--dp-text-muted);
}
.share__error {
  margin: 0;
  font-size: var(--dp-font-size-sm);
  color: var(--dp-content-error);
}
.share__add {
  display: flex;
  flex-direction: column;
  gap: var(--dp-space-4);
}
.share__links {
  border-top: 1px solid var(--dp-border);
  padding-top: var(--dp-space-3);
}
.share__list {
  display: flex;
  flex-direction: column;
  gap: var(--dp-space-half);
  margin: 0;
  padding: 0;
  list-style: none;
}
.share__row {
  display: flex;
  align-items: center;
  gap: var(--dp-space-2);
}
.share__who {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}
.share__name,
.share__email {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.share__email {
  font-size: var(--dp-font-size-sm);
  color: var(--dp-text-muted);
}
</style>
