<script setup lang="ts">
import { appIcons } from "@/shared/ui"
import { computed, ref } from "vue"

import type { InvitationLink, UserPublic } from "@/client"
import {
  useCreateUser,
  useDeleteUser,
  useHandOverAdministrator,
  useInviteUser,
  useUpdateUser,
  useUsers,
} from "@/features/admin/api"
import {
  emptyForm,
  formOf,
  handOverBlocker,
  storageLimitText,
  toCreate,
  toUpdate,
  undeletableReason,
  untouchableReason,
  validate,
} from "@/features/admin/users"
import type { UserForm } from "@/features/admin/users"
import { messageOf } from "@/shared/api/errors"
import { useCurrentUser } from "@/shared/auth/currentUser"
import { copyText } from "@/shared/clipboard"
import { t } from "@/shared/i18n"
import { formatDateTime } from "@/shared/i18n/format"
import {
  AppBadge,
  AppButton,
  AppCheckbox,
  AppEmptyState,
  AppForm,
  AppIconButton,
  AppInput,
  AppNumberInput,
  AppTable,
  useConfirm,
  useToast,
} from "@/shared/ui"
import { WindowDialog } from "@/shared/windows"
import type { TableColumns } from "@/shared/ui"

/**
 * The accounts of this installation: creating people, switching them off and
 * removing them. What any of them may reach is decided on the connection
 * itself, by whoever owns it (D33, D34).
 */
const toast = useToast()
const confirm = useConfirm()

const me = useCurrentUser()
const users = useUsers()
const createUser = useCreateUser()
const updateUser = useUpdateUser()
const removeUser = useDeleteUser()
const inviteUser = useInviteUser()
const handOver = useHandOverAdministrator()

/** The link just issued, and for whom: shown once, to be handed on. */
const invitation = ref<{ email: string; link: InvitationLink } | null>(null)

// Accounts are every superuser's; the administrator is one of them (D549).
const isAdmin = computed(() => me.data.value?.is_superuser === true)
const iAmAdministrator = computed(() => me.data.value?.is_admin === true)
const myId = computed(() => me.data.value?.id ?? null)

const editing = ref<UserPublic | null>(null)
/** The administrator stays an active superuser, so their own form cannot say otherwise. */
const editingAdministrator = computed(() => editing.value?.is_admin === true)
const dialogOpen = ref(false)
const form = ref<UserForm>(emptyForm())
const errors = ref<Record<string, string>>({})

const isNew = computed(() => editing.value === null)
const saving = computed(() => createUser.isPending.value || updateUser.isPending.value)

const columns = computed<TableColumns>(() => [
  { name: "email", label: t("admin.users.columns.email"), field: "email", align: "left", sortable: true },
  { name: "full_name", label: t("admin.users.columns.name"), field: "full_name", align: "left", sortable: true },
  { name: "role", label: t("admin.users.columns.role"), field: "id", align: "left" },
  { name: "state", label: t("admin.users.columns.state"), field: "id", align: "left" },
  { name: "storage", label: t("admin.users.columns.storage"), field: (user: UserPublic) => storageLimitText(user), align: "left" },
  { name: "actions", label: "", field: "id", align: "right" },
])

const rows = computed(() => users.data.value?.data ?? [])

function openNew() {
  editing.value = null
  form.value = emptyForm()
  errors.value = {}
  dialogOpen.value = true
}

function openEdit(user: UserPublic) {
  editing.value = user
  form.value = formOf(user)
  errors.value = {}
  dialogOpen.value = true
}

async function save() {
  errors.value = validate(form.value)
  if (Object.keys(errors.value).length > 0) return

  try {
    if (editing.value === null) {
      const created = await createUser.mutateAsync(toCreate(form.value))
      toast.success(t("admin.users.created"))
      invitation.value = { email: created.user.email, link: created.invitation }
    } else {
      await updateUser.mutateAsync({
        userId: editing.value.id,
        body: toUpdate(form.value),
      })
      toast.success(t("admin.users.updated"))
    }
    dialogOpen.value = false
  } catch (error) {
    toast.error(messageOf(error, t("admin.users.save_failed")))
  }
}

/** A new link; for an account that has a password, after saying it stops working. */
async function invite(user: UserPublic) {
  if (user.password_set !== false) {
    const ok = await confirm({
      title: t("admin.users.reset_title"),
      message: t("admin.users.reset_message", { email: user.email }),
      confirmLabel: t("admin.users.reset_confirm"),
      danger: true,
    })
    if (!ok) return
  }
  try {
    invitation.value = { email: user.email, link: await inviteUser.mutateAsync(user.id) }
  } catch (error) {
    toast.error(messageOf(error, t("admin.users.invite_failed")))
  }
}

async function copyInvitation() {
  if (invitation.value === null) return
  await copyText(invitation.value.link.url, { secret: true })
  toast.success(t("admin.users.link_copied"))
}

async function makeAdministrator(user: UserPublic) {
  const ok = await confirm({
    title: t("admin.users.make_admin_title"),
    message: t("admin.users.make_admin_message", { email: user.email }),
    confirmLabel: t("admin.users.make_admin_confirm"),
  })
  if (!ok) return
  try {
    await handOver.mutateAsync(user.id)
    toast.success(t("admin.users.made_admin", { email: user.email }))
  } catch (error) {
    toast.error(messageOf(error, t("admin.users.make_admin_failed")))
  }
}

async function remove(user: UserPublic) {
  const ok = await confirm({
    title: t("admin.users.delete_title"),
    message: t("admin.users.delete_message", { email: user.email }),
    confirmLabel: t("admin.users.delete_confirm"),
    danger: true,
  })
  if (!ok) return
  try {
    await removeUser.mutateAsync(user.id)
    toast.success(t("admin.users.deleted"))
  } catch (error) {
    toast.error(messageOf(error, t("admin.users.delete_failed")))
  }
}
</script>

<template>
  <div class="users-section">
    <div class="users-section__head">
      <AppButton
        v-if="isAdmin"
        :label="t('admin.users.new_user')"
        data-testid="new-user"
        @click="openNew"
      />
    </div>

    <!-- The server answers 403 to everybody else; this says so before the
         screen shows an empty table and leaves the reason to be guessed. -->
    <AppEmptyState
      v-if="me.isFetched.value && !isAdmin"
      :text="t('admin.users.only_admin')"
    />

    <AppTable
      v-else
      :rows="rows"
      :columns="columns"
      row-key="id"
      :loading="users.isLoading.value"
      :empty-text="t('admin.users.empty')"
      data-testid="users-table"
    >
      <template #body-cell-role="cellProps">
        <q-td :props="cellProps">
          <AppBadge
            v-if="cellProps.row.is_admin"
            :label="t('admin.users.administrator')"
            tone="success"
            :data-testid="`administrator-${cellProps.row.email}`"
          />
          <AppBadge
            v-else-if="cellProps.row.is_superuser"
            :label="t('admin.users.superuser_role')"
            tone="info"
          />
          <span v-else>{{ t('admin.users.user') }}</span>
        </q-td>
      </template>

      <template #body-cell-state="cellProps">
        <q-td :props="cellProps">
          <AppBadge
            v-if="cellProps.row.is_active && cellProps.row.password_set === false"
            :label="t('admin.users.awaiting')"
            tone="info"
            :data-testid="`awaiting-${cellProps.row.email}`"
          />
          <AppBadge
            v-else
            :label="cellProps.row.is_active ? t('admin.users.active') : t('admin.users.switched_off')"
            :tone="cellProps.row.is_active ? 'success' : 'warning'"
          />
        </q-td>
      </template>

      <template #body-cell-actions="cellProps">
        <q-td :props="cellProps">
          <AppIconButton
            v-if="iAmAdministrator && cellProps.row.id !== myId"
            :icon="appIcons.administration"
            :tooltip="handOverBlocker(cellProps.row) || t('admin.users.make_admin')"
            :disable="handOverBlocker(cellProps.row) !== ''"
            :data-testid="`make-admin-${cellProps.row.email}`"
            @click="makeAdministrator(cellProps.row)"
          />
          <AppIconButton
            :icon="appIcons.key"
            :tooltip="untouchableReason(cellProps.row, myId) || t('admin.users.invite')"
            :disable="untouchableReason(cellProps.row, myId) !== ''"
            :data-testid="`invite-user-${cellProps.row.email}`"
            @click="invite(cellProps.row)"
          />
          <AppIconButton
            :icon="appIcons.edit"
            :tooltip="untouchableReason(cellProps.row, myId) || t('admin.users.edit')"
            :disable="untouchableReason(cellProps.row, myId) !== ''"
            :data-testid="`edit-user-${cellProps.row.email}`"
            @click="openEdit(cellProps.row)"
          />
          <AppIconButton
            :icon="appIcons.delete"
            variant="danger-quiet"
            :tooltip="
              undeletableReason(cellProps.row, myId) || t('admin.users.delete')
            "
            :disable="undeletableReason(cellProps.row, myId) !== ''"
            :data-testid="`delete-user-${cellProps.row.email}`"
            @click="remove(cellProps.row)"
          />
        </q-td>
      </template>
    </AppTable>

    <WindowDialog
      v-model="dialogOpen"
      :title="isNew ? t('admin.users.new_user') : t('admin.users.edit_title', { email: editing?.email ?? '' })"
      size="medium-form"
      sizing="stable"
      data-testid="user-dialog"
    >
      <AppForm layout="section">
        <AppInput
          v-model="form.email"
          :label="t('admin.users.email')"
          type="email"
          autocomplete="off"
          persistent-label
          data-testid="user-email"
          :error="errors.email"
        />
        <AppInput
          v-model="form.fullName"
          :label="t('admin.users.name')"
          autocomplete="off"
          persistent-label
          data-testid="user-name"
        />
        <AppCheckbox
          v-model="form.isActive"
          :label="t('admin.users.can_sign_in')"
          :disable="editingAdministrator"
          data-testid="user-active"
        />
        <AppCheckbox
          v-model="form.isSuperuser"
          :label="t('admin.users.superuser')"
          :disable="editingAdministrator"
          data-testid="user-superuser"
        />
        <p
          v-if="editingAdministrator"
          class="dp-helper users-section__note"
        >
          {{ t('admin.users.admin_stays') }}
        </p>
        <AppNumberInput
          v-model="form.storageQuotaMb"
          :label="t('admin.users.storage_limit')"
          :hint="t('admin.users.storage_limit_hint')"
          :error="errors.storageQuotaMb"
          data-testid="user-storage-limit"
        />
      </AppForm>

      <template #actions>
        <AppButton
          variant="quiet"
          :label="t('catalog.common.cancel')"
          data-testid="user-cancel"
          @click="dialogOpen = false"
        />
        <AppButton
          :label="t('catalog.common.save')"
          data-testid="user-save"
          :loading="saving"
          @click="save"
        />
      </template>
    </WindowDialog>

    <WindowDialog
      :model-value="invitation !== null"
      :title="t('admin.users.invitation_title', { email: invitation?.email ?? '' })"
      size="medium-form"
      data-testid="invitation-dialog"
      @update:model-value="invitation = null"
    >
      <AppForm
        v-if="invitation"
        layout="section"
      >
        <p class="users-section__note">
          {{ t('admin.users.invitation_text', { email: invitation.email, until: formatDateTime(invitation.link.expires_at) }) }}
        </p>
        <AppInput
          :model-value="invitation.link.url"
          readonly
          data-testid="invitation-url"
        />
      </AppForm>

      <template #actions>
        <AppButton
          variant="quiet"
          :label="t('admin.users.done')"
          data-testid="invitation-done"
          @click="invitation = null"
        />
        <AppButton
          :label="t('admin.users.copy_link')"
          data-testid="invitation-copy"
          @click="copyInvitation"
        />
      </template>
    </WindowDialog>
  </div>
</template>

<style scoped>
.users-section {
  display: flex;
  flex-direction: column;
  gap: var(--dp-space-3);
  min-width: 0;
}

.users-section__note {
  margin: 0;
}

/* The one action this section has, kept off the table it acts on. */
.users-section__head {
  display: flex;
  justify-content: flex-end;
}

</style>
