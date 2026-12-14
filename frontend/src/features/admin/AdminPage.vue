<script setup lang="ts">
import { computed } from "vue"
import { useRoute, useRouter } from "vue-router"

import SettingsSection from "@/features/admin/SettingsSection.vue"
import UpdateSection from "@/features/admin/UpdateSection.vue"
import UsersSection from "@/features/admin/UsersSection.vue"
import { ADMIN_SECTIONS } from "@/features/admin/sections"
import type { AdminSectionId } from "@/features/admin/sections"
import { useCurrentUser } from "@/shared/auth/currentUser"
import { t } from "@/shared/i18n"
import { AppButton, AppEmptyState, AppLayout, AppPageHeader, AppSectionsLayout, partOf, sectionOf } from "@/shared/ui"

/**
 * Administering this installation: a list of sections beside what one of them
 * shows. A new section arrives as an entry in `sections.ts` and a line below,
 * not as a rearrangement of this screen.
 *
 * The address names the section, so a link into one is a link and the back
 * button walks between them.
 */
const route = useRoute()
const router = useRouter()
const me = useCurrentUser()

// The server's settings and its update are the administrator's alone
// (D549, D553): a superuser does not see the sections at all rather than
// screens of disabled fields.
type AdminSection = (typeof ADMIN_SECTIONS)[number]
const sections = computed<readonly [AdminSection, ...AdminSection[]]>(() => {
  if (me.data.value?.is_admin === true) return ADMIN_SECTIONS
  const [first, ...rest] = ADMIN_SECTIONS
  return [
    first,
    ...rest.filter((section) => section.id !== "settings" && section.id !== "update"),
  ]
})

const current = computed(() =>
  sectionOf(sections.value, typeof route.params.section === "string" ? route.params.section : undefined)
)

/** Which component draws the section. A table, for the reason every other
    table in this repository is one: a second section is a line. */
const BODIES: Record<
  AdminSectionId,
  typeof UsersSection | typeof SettingsSection | typeof UpdateSection
> = {
  users: UsersSection,
  settings: SettingsSection,
  update: UpdateSection,
}

const body = computed(() => BODIES[current.value.id])

/** The screen of a section split into several (D548's settings). */
const part = computed(() =>
  partOf(current.value, typeof route.params.part === "string" ? route.params.part : undefined)
)
const bodyProps = computed(() => (current.value.id === "settings" ? { part: part.value } : {}))

const isAdmin = computed(() => me.data.value?.is_superuser === true)

function show(id: string, part?: string) {
  void router.replace({ name: "admin", params: { section: id, part } })
}
</script>

<template>
  <AppLayout fill>
    <div
      class="app-layout__surface"
      data-testid="admin-page-surface"
    >
      <!-- The heading names the page and the list names the section: a header
           that repeated the section would be saying it twice, and AppPageHeader
           takes a title and nothing else. -->
      <AppPageHeader :title="t('admin.title')">
        <template #actions>
          <AppButton
            variant="quiet"
            :label="t('common.back_to_workspace')"
            data-testid="back-to-workspace"
            @click="router.push({ name: 'workspace' })"
          />
        </template>
      </AppPageHeader>

      <!-- The routes behind every section answer 403 to everybody else; this
           says so once, here, rather than in each section separately. -->
      <AppEmptyState
        v-if="me.isFetched.value && !isAdmin"
        :text="t('admin.only_admin')"
      />

      <AppSectionsLayout
        v-else
        :sections="sections"
        :current="current.id"
        :current-part="part"
        testid="admin"
        @select="show"
      >
        <component
          :is="body"
          v-bind="bodyProps"
        />
      </AppSectionsLayout>
    </div>
  </AppLayout>
</template>

