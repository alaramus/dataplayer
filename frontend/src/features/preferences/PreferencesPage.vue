<script setup lang="ts">
import { computed } from "vue"
import { useRoute, useRouter } from "vue-router"

import AiSettings from "@/features/ai/AiSettings.vue"
import CloudAccountsSection from "@/features/cloudAccounts/CloudAccountsSection.vue"
import SshKeysSection from "@/features/sshKeys/SshKeysSection.vue"
import { t } from "@/shared/i18n"
import { AppButton, AppLayout, AppPageHeader, AppSectionsLayout, partOf, sectionOf } from "@/shared/ui"

import ConnectionsSection from "./ConnectionsSection.vue"
import GeneralSection from "./GeneralSection.vue"
import TranslationSection from "./TranslationSection.vue"
import ToursSection from "./ToursSection.vue"
import { PREFERENCE_SECTIONS } from "./sections"
import type { PreferenceSectionId } from "./sections"

/**
 * What this account chose for itself: a list of sections beside what one of
 * them shows, the way Administration reads. What comes next arrives as an
 * entry in `sections.ts` rather than as a
 * rearrangement of this screen.
 *
 * The address names the section, so a link into one is a link and the back
 * button walks between them. A section split into parts (the AI agent's,
 * D141) carries its part after its own name, as Administration's settings do.
 */
const route = useRoute()
const router = useRouter()

const current = computed(() =>
  sectionOf(PREFERENCE_SECTIONS, typeof route.params.section === "string" ? route.params.section : undefined)
)

/** The part of the current section shown, when it has parts. */
const part = computed(() =>
  partOf(current.value, typeof route.params.part === "string" ? route.params.part : undefined)
)
const bodyProps = computed(() => (current.value.id === "ai" ? { part: part.value } : {}))

/** Which component draws the section. A table, for the reason every other
    table in this repository is one: a second section is a line. */
const BODIES: Record<PreferenceSectionId, typeof GeneralSection | typeof AiSettings> = {
  general: GeneralSection,
  translation: TranslationSection,
  connections: ConnectionsSection,
  "ssh-keys": SshKeysSection,
  "cloud-accounts": CloudAccountsSection,
  ai: AiSettings,
  tours: ToursSection,
}

const body = computed(() => BODIES[current.value.id])

function show(id: string, part?: string) {
  void router.replace({ name: "preferences", params: { section: id, part } })
}
</script>

<template>
  <AppLayout fill>
    <div
      class="app-layout__surface"
      data-testid="preferences-page-surface"
    >
      <!-- The heading names the page; the body under it names the section
           it shows and what it is for. -->
      <AppPageHeader :title="t('preferences.title')">
        <template #actions>
          <AppButton
            variant="quiet"
            :label="t('common.back_to_workspace')"
            data-testid="back-to-workspace"
            @click="router.push({ name: 'workspace' })"
          />
        </template>
      </AppPageHeader>

      <AppSectionsLayout
        :sections="PREFERENCE_SECTIONS"
        :current="current.id"
        :current-part="part"
        testid="preferences"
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
