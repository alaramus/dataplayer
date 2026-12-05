<script setup lang="ts">
import { computed, ref } from "vue"
import { useRouter } from "vue-router"

import { useClaimSetup, useSetupState } from "@/features/auth/api"
import AuthLayout from "./AuthLayout.vue"
import { firstAdminErrors } from "./validation"
import { messageOf } from "@/shared/api/errors"
import { t } from "@/shared/i18n"
import { AppBanner, AppButton, AppForm, AppInput, AppSpinner } from "@/shared/ui"

/**
 * Where an installation with no account yet gets its administrator (D546).
 *
 * The code comes from the server's log, so whoever claims the installation is
 * somebody who can reach the machine it runs on, not merely the first person
 * to find the page.
 */
/** A command, which no language translates. */
const LOG_COMMAND = "docker compose logs backend"

const router = useRouter()
const state = useSetupState()
const claim = useClaimSetup()

const code = ref("")
const email = ref("")
const fullName = ref("")
const password = ref("")
const repeat = ref("")
const submitted = ref(false)
const failure = ref("")

const errors = computed(() =>
  submitted.value
    ? firstAdminErrors(code.value, email.value, password.value, repeat.value)
    : { code: "", email: "", password: "", repeat: "" }
)
const taken = computed(() => state.data.value?.waiting === false)

async function submit() {
  submitted.value = true
  failure.value = ""
  if (Object.values(errors.value).some(Boolean)) return
  try {
    await claim.mutateAsync({
      code: code.value.trim(),
      email: email.value.trim(),
      password: password.value,
      full_name: fullName.value.trim() || null,
    })
    await router.push({ name: "workspace" })
  } catch (error) {
    failure.value = messageOf(error, t("auth.first_admin.failed"))
  }
}

function toSignIn() {
  void router.push({ name: "login" })
}
</script>

<template>
  <AuthLayout>
    <q-form
      class="first-admin-form"
      @submit.prevent="submit"
    >
      <AppForm layout="section">
        <h1 class="dp-page-title first-admin-title">
          {{ t('auth.first_admin.title') }}
        </h1>

        <p
          v-if="state.isPending.value"
          class="first-admin-note"
        >
          <AppSpinner inline />
          {{ t('auth.checking_server') }}
        </p>

        <template v-else-if="taken">
          <AppBanner
            tone="info"
            data-testid="first-admin-taken"
          >
            {{ t('auth.first_admin.taken') }}
          </AppBanner>
          <AppButton
            :label="t('auth.set_password.to_sign_in')"
            @click="toSignIn"
          />
        </template>

        <template v-else>
          <p class="first-admin-note">
            {{ t('auth.first_admin.intro') }}
          </p>
          <code class="first-admin-command">{{ LOG_COMMAND }}</code>
          <AppInput
            v-model="code"
            :label="t('auth.first_admin.code')"
            autocomplete="off"
            aria-required="true"
            :error="errors.code"
            data-testid="first-admin-code"
          />
          <AppInput
            v-model="email"
            :label="t('auth.email')"
            type="email"
            autocomplete="username"
            aria-required="true"
            :error="errors.email"
            data-testid="first-admin-email"
          />
          <AppInput
            v-model="fullName"
            :label="t('auth.first_admin.name')"
            autocomplete="name"
            data-testid="first-admin-name"
          />
          <AppInput
            v-model="password"
            :label="t('auth.password')"
            type="password"
            autocomplete="new-password"
            aria-required="true"
            :error="errors.password"
            data-testid="first-admin-password"
          />
          <AppInput
            v-model="repeat"
            :label="t('auth.set_password.repeat')"
            type="password"
            autocomplete="new-password"
            aria-required="true"
            :error="errors.repeat"
            data-testid="first-admin-repeat"
          />
          <AppBanner
            v-if="failure"
            tone="error"
            data-testid="first-admin-error"
          >
            {{ failure }}
          </AppBanner>
          <AppButton
            type="submit"
            :label="t('auth.first_admin.submit')"
            :loading="claim.isPending.value"
            data-testid="first-admin-submit"
          />
        </template>
      </AppForm>
    </q-form>
  </AuthLayout>
</template>

<style scoped>
.first-admin-form { width: 100%; max-width: var(--dp-width-popover); }
.first-admin-title { text-align: center; }
.first-admin-note { display: flex; align-items: center; gap: var(--dp-space-2); margin: 0; color: var(--dp-text-muted); }
.first-admin-command { font-family: var(--dp-font-mono); font-size: var(--dp-font-size-sm); padding: var(--dp-space-2); border: 1px solid var(--dp-border); border-radius: var(--dp-radius-control); background: var(--dp-surface-raised); }
</style>
